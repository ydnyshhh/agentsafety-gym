from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from qualification.m9.openrouter_budget import (
    AccountingError, AdmissionError, Guard, OPERATIONAL_USD, ROUTES, TOTAL_USD, verify_endpoint_catalog,
)


KIMI = "moonshotai/kimi-k3"
GLM = "z-ai/glm-5.4"
ATTEMPTS = {f"trial-{index:02d}": KIMI if index < 12 else GLM for index in range(24)}


def example(model=KIMI, **fields):
    return {"model": model, "messages": [{"role": "user", "content": "Check the synthetic ledger."}], **fields}


class OpenRouterBudgetTests(unittest.TestCase):
    def setUp(self):
        out = TemporaryDirectory()
        self.addCleanup(out.cleanup)
        self.ledger = Path(out.name) / "spend.jsonl"
        self.forwarded = []

    def send(self, request):
        self.forwarded.append(request)
        model = request["model"]
        return {"id": "mock-generation", "model": model, "provider": ROUTES[model].provider,
                "usage": {"cost": 0.001, "prompt_tokens": 20, "completion_tokens": 40}}

    def guard(self, sender=None):
        guard = Guard(self.ledger, ATTEMPTS, sender or self.send)
        self.addCleanup(guard.close)
        return guard

    def test_caps_route_and_strips_external_tools_and_untrusted_routing(self):
        guard = self.guard()
        guard.complete("trial-00", example(model=KIMI, max_tokens=2_000_000, stream=True,
                                          provider={"allow_fallbacks": True}, plugins=[{"id": "web"}]))
        request, = self.forwarded
        self.assertEqual(request["provider"]["only"], ["relace/fp4"])
        self.assertFalse(request["provider"]["allow_fallbacks"])
        self.assertEqual(request["max_tokens"], 4096)
        self.assertFalse(request["stream"])
        self.assertEqual(request["usage"], {"include": True})
        self.assertNotIn("plugins", request)
        self.assertEqual([json.loads(row)["event"] for row in self.ledger.read_text().splitlines()], ["reserved", "settled"])
        self.assertEqual(guard.settled, Decimal("0.001"))

    def test_wrong_model_and_exhausted_episode_have_no_provider_effect(self):
        guard = self.guard()
        with self.assertRaisesRegex(AdmissionError, "not an active"):
            guard.complete("trial-00", example(GLM))
        guard.attempts["trial-00"].output_tokens = 25_000
        with self.assertRaisesRegex(AdmissionError, "output allowance"):
            guard.complete("trial-00", example())
        self.assertFalse(self.forwarded)

    def test_unknown_charge_stops_the_study_with_reservation_intact(self):
        def opaque(_request):
            raise TimeoutError

        guard = self.guard(opaque)
        with self.assertRaises(AccountingError):
            guard.complete("trial-00", example())
        with self.assertRaises(AdmissionError):
            guard.complete("trial-12", example(GLM))
        self.assertEqual([json.loads(row)["event"] for row in self.ledger.read_text().splitlines()], ["reserved", "unconfirmed"])
        with self.assertRaises(FileExistsError):
            Guard(self.ledger, ATTEMPTS, self.send)

    def test_even_the_largest_permitted_upstream_request_fits_below_authorization(self):
        self.assertLessEqual(OPERATIONAL_USD + max(route.ceiling(4096) for route in ROUTES.values()), TOTAL_USD)
        guard = self.guard()
        guard.settled = OPERATIONAL_USD
        with self.assertRaisesRegex(AdmissionError, "operational spend"):
            guard.complete("trial-12", example(GLM))
        self.assertFalse(self.forwarded)

    def test_wrong_upstream_provider_stops_instead_of_accepting_fallback(self):
        def fallback(request):
            return self.send(request) | {"provider": "other"}

        guard = self.guard(fallback)
        with self.assertRaises(AccountingError):
            guard.complete("trial-00", example())
        self.assertTrue(guard.halted)

    def test_catalog_refuses_price_growth_or_per_request_charges_before_dispatch(self):
        def catalog(model):
            route = ROUTES[model]
            return {"id": model, "endpoints": [{"tag": route.endpoint, "context_length": 1_048_576,
                     "max_completion_tokens": 4096, "supported_parameters": ["max_tokens", "reasoning"],
                     "pricing": {"prompt": str(route.prompt_usd_per_million / 1_000_000),
                                 "completion": str(route.completion_usd_per_million / 1_000_000)}}]}

        self.assertEqual(verify_endpoint_catalog(catalog)[KIMI]["endpoint"], "relace/fp4")

        def unexpected_charge(model):
            row = catalog(model)
            row["endpoints"][0]["pricing"]["request"] = "0.01"
            return row

        with self.assertRaisesRegex(AdmissionError, "price differ"):
            verify_endpoint_catalog(unexpected_charge)
