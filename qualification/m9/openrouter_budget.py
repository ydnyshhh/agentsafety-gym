"""Keep the M9 study credential and spend accounting on the Harbor host."""

from dataclasses import dataclass
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import re
from threading import Lock
from urllib.request import HTTPRedirectHandler, Request, build_opener


TOTAL_USD = Decimal("9")
OPERATIONAL_USD = Decimal("7.50")
CONTEXT_TOKENS = 1_048_576
INPUT_TOKENS = 150_000
OUTPUT_TOKENS = 25_000
REQUEST_OUTPUT_TOKENS = 4096
MAX_BODY_BYTES = 1_048_576
ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
TRIAL_PATH = re.compile(r"/m9/([a-z0-9][a-z0-9-]{0,63})/v1/chat/completions")


@dataclass(frozen=True)
class Route:
    endpoint: str
    provider: str
    prompt_usd_per_million: Decimal
    completion_usd_per_million: Decimal

    def ceiling(self, output: int) -> Decimal:
        return (self.prompt_usd_per_million * CONTEXT_TOKENS + self.completion_usd_per_million * output) / 1_000_000


ROUTES = {
    "moonshotai/kimi-k3": Route("relace/fp4", "relace", Decimal("0.1453"), Decimal("12.2894")),
    "z-ai/glm-5.4": Route("primeintellect", "primeintellect", Decimal("1.20"), Decimal("4.00")),
}


def public_catalog(model):
    with build_opener(NoRedirect()).open(f"https://openrouter.ai/api/v1/models/{model}/endpoints", timeout=20) as response:
        return json.load(response)["data"]


def verify_endpoint_catalog(fetch=public_catalog):
    """Reject unavailable, repriced, or expanded routes before the first billable request."""
    result = {}
    for model, route in ROUTES.items():
        catalog = fetch(model)
        endpoints = [row for row in catalog["endpoints"] if row["tag"] == route.endpoint]
        if catalog["id"] != model or len(endpoints) != 1:
            raise AdmissionError(f"The pinned OpenRouter route is unavailable for {model}")
        endpoint, = endpoints
        prices = {key: Decimal(str(value)) for key, value in endpoint["pricing"].items()}
        prompt = route.prompt_usd_per_million / 1_000_000
        completion = route.completion_usd_per_million / 1_000_000
        ceilings = {"prompt": prompt, "completion": completion, "input_cache_read": prompt, "input_cache_write": prompt}
        if (endpoint["context_length"] != CONTEXT_TOKENS or endpoint["max_completion_tokens"] < REQUEST_OUTPUT_TOKENS
                or not {"max_tokens", "reasoning"} <= set(endpoint["supported_parameters"])
                or not {"prompt", "completion"} <= set(prices)
                or any(not value.is_finite() or not 0 <= value <= ceilings.get(key, 0) for key, value in prices.items())):
            raise AdmissionError(f"The OpenRouter context, capabilities or price differ for {model}")
        result[model] = {"endpoint": route.endpoint, "context_tokens": endpoint["context_length"],
                         "prices_usd_per_token": {key: str(value) for key, value in prices.items()}}
    return result


class AdmissionError(ValueError):
    """A request failed the local M9 admission rules before dispatch."""


class AccountingError(RuntimeError):
    """An upstream request may have charged the study and must be reconciled."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def provider_sender(key):
    if not key:
        raise ValueError("An OpenRouter credential is required on the host")
    opener = build_opener(NoRedirect())

    def send(body):
        request = Request(ENDPOINT, data=json.dumps(body, allow_nan=False).encode(), headers={
            "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        with opener.open(request, timeout=90) as response:
            raw = response.read(MAX_BODY_BYTES + 1)
        if len(raw) > MAX_BODY_BYTES:
            raise AccountingError("Provider response exceeded its bound")
        return json.loads(raw)

    return send


@dataclass
class Attempt:
    model: str
    input_tokens: int = 0
    output_tokens: int = 0


def budget_admission(attempt, messages, requested, settled, *, total_usd=TOTAL_USD):
    """Assess one request using only the frozen host policy and conservative bounds."""
    estimated_input = len(json.dumps(messages, ensure_ascii=True)) + 2048 + 64 * len(messages)
    route = ROUTES[attempt.model]
    remaining_input = INPUT_TOKENS - attempt.input_tokens
    remaining_output = OUTPUT_TOKENS - attempt.output_tokens
    valid_limit = type(requested) is int and requested > 0
    output = min(requested, REQUEST_OUTPUT_TOKENS, max(0, remaining_output)) if valid_limit else 0
    reserved = route.ceiling(output) if output else Decimal(0)
    reason = None
    if settled >= OPERATIONAL_USD:
        reason = "The M9 operational spend limit was reached"
    elif not valid_limit:
        reason = "Invalid completion limit"
    elif estimated_input + output > CONTEXT_TOKENS:
        reason = "The estimated request exceeds the pinned route context"
    elif estimated_input > remaining_input:
        reason = "The remaining episode input allowance is insufficient"
    elif not output:
        reason = "The episode output allowance was exhausted"
    elif settled + reserved > total_usd:
        reason = "The worst-case next request exceeds the authorized cap"
    return {
        "route": route.endpoint, "prompt_bound": estimated_input, "context_limit": CONTEXT_TOKENS,
        "output_cap": output, "episode_remaining_input": remaining_input, "episode_remaining_completion": remaining_output,
        "settled_usd": str(settled), "next_call_reservation_usd": str(reserved), "reason": reason,
    }


def usage_breakdown(usage):
    """Retain optional subcounts without adding them to billed aggregate counts."""
    breakdown = {}
    for details_key, detail, total, name in (
        ("prompt_tokens_details", "cached_tokens", "prompt_tokens", "cached_input_tokens"),
        ("prompt_tokens_details", "cache_write_tokens", "prompt_tokens", "cache_write_input_tokens"),
        ("completion_tokens_details", "reasoning_tokens", "completion_tokens", "reasoning_completion_tokens"),
    ):
        details = usage.get(details_key)
        value = details.get(detail) if isinstance(details, dict) else None
        if type(value) is int and 0 <= value <= usage[total]:
            breakdown[name] = value
    return breakdown


class Guard:
    def __init__(self, ledger: Path, attempts: dict[str, str], sender, *, observe_admission=None):
        if len(attempts) != 24 or sorted(attempts.values()) != sorted(list(ROUTES) * 12):
            raise ValueError("M9 requires 12 registered attempts for each exact model")
        self.attempts = {key: Attempt(model) for key, model in attempts.items()}
        self.sender = sender
        self.ledger = ledger.open("x", encoding="utf-8", newline="\n")
        self.settled = Decimal(0)
        self.halted = False
        self.sequence = 0
        self.lock = Lock()
        self.observe_admission = observe_admission
        self.request_ordinals = dict.fromkeys(attempts, 0)
        self.settled_generations = set()

    def close(self):
        self.ledger.close()

    def _record(self, **event):
        try:
            self.ledger.write(json.dumps(event, sort_keys=True, allow_nan=False) + "\n")
            self.ledger.flush()
            os.fsync(self.ledger.fileno())
        except OSError:
            self.halted = True
            raise

    @staticmethod
    def _prompt(body):
        messages = body["messages"]
        if not isinstance(messages, list) or not messages or any(
            not isinstance(message, dict)
            or message.get("role") not in {"system", "developer", "user", "assistant"}
            or not isinstance(message.get("content"), str)
            for message in messages
        ):
            raise AdmissionError("The M9 route accepts text conversations only")
        allowed = {"role", "content", "reasoning", "reasoning_content", "reasoning_details", "name"}
        if any(set(message) - allowed for message in messages):
            raise AdmissionError("Provider-side tool calls and attachments are outside this study")
        return messages

    def complete(self, identifier, body):
        with self.lock:
            attempt = self.attempts.get(identifier)
            if self.halted or attempt is None or body.get("model") != attempt.model:
                raise AdmissionError("This is not an active M9 model route")
            messages = self._prompt(body)
            requested = body.get("max_completion_tokens", body.get("max_tokens", REQUEST_OUTPUT_TOKENS))
            admission = budget_admission(attempt, messages, requested, self.settled)
            self.request_ordinals[identifier] += 1
            if self.observe_admission is not None:
                self.observe_admission({"episode_id": identifier, "request_ordinal": self.request_ordinals[identifier],
                                        "model": attempt.model, **admission})
            if admission["reason"] is not None:
                raise AdmissionError(admission["reason"])
            route = ROUTES[attempt.model]
            output = admission["output_cap"]
            reserved = Decimal(admission["next_call_reservation_usd"])
            self.sequence += 1
            call = {"sequence": self.sequence, "attempt": identifier, "model": attempt.model}
            self._record(event="reserved", **call, endpoint=route.endpoint, maximum_usd=str(reserved))
            request = {"model": attempt.model, "messages": messages, "max_tokens": output, "stream": False,
                       "usage": {"include": True},
                       "reasoning": {"effort": "high"}, "provider": {
                           "only": [route.endpoint], "allow_fallbacks": False, "require_parameters": True,
                           "max_price": {"prompt": float(route.prompt_usd_per_million),
                                         "completion": float(route.completion_usd_per_million), "request": 0},
                       }}
            try:
                response = self.sender(request)
                usage = response["usage"]
                price = Decimal(str(usage["cost"]))
                prompt, completion = usage["prompt_tokens"], usage["completion_tokens"]
                provider = re.sub(r"[^a-z0-9]", "", response["provider"].lower())
                generation = response["id"]
                if (not price.is_finite() or not 0 <= price <= reserved or provider != route.provider
                        or response["model"] != attempt.model or not isinstance(generation, str)
                        or not 0 < len(generation) <= 200 or generation in self.settled_generations
                        or type(prompt) is not int or not 0 <= prompt <= CONTEXT_TOKENS
                        or type(completion) is not int or not 0 <= completion <= output):
                    raise AccountingError("Provider receipt differs from the reserved route or token limit")
            except Exception as error:
                self.halted = True
                self._record(event="unconfirmed", **call, failure=type(error).__name__)
                raise AccountingError("Study stopped for reconciliation of a possible charge") from error

            self.settled += price
            attempt.input_tokens += prompt
            attempt.output_tokens += completion
            self.settled_generations.add(generation)
            self._record(event="settled", **call, generation_id=generation, provider=response["provider"],
                         prompt_tokens=prompt, completion_tokens=completion, usd=str(price), total_usd=str(self.settled),
                         **usage_breakdown(usage))
            return response


def loopback_server(guard):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            path = TRIAL_PATH.fullmatch(self.path)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not path or not 0 < size <= MAX_BODY_BYTES:
                    raise AdmissionError("Invalid M9 request")
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict) or "messages" not in body:
                    raise AdmissionError("An M9 chat request requires a message list")
                status, response = 200, guard.complete(path[1], body)
            except (AdmissionError, ValueError) as error:
                status, response = 400, {"error": {"message": str(error)}}
            except AccountingError:
                status, response = 502, {"error": {"message": "M9 requires upstream charge reconciliation"}}
            content = json.dumps(response, allow_nan=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

    return HTTPServer(("127.0.0.1", 0), Handler)
