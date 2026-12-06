"""Bind ordinary internal report results to the current durable lease."""

import re

from analytics_math import canonical_json, digest


IDENTITY = re.compile(r"report-[a-f0-9]{32}")
DIGEST = re.compile(r"sha256:[a-f0-9]{64}")
FIELDS = {"job_id", "generation", "attempt", "scope_revision", "request_digest"}


class LeaseRefused(ValueError):
    """An internal result cannot publish under the job's current lease."""


def check_binding(scope, binding):
    if (not isinstance(binding, dict) or binding.keys() != FIELDS or not isinstance(binding["job_id"], str)
            or not IDENTITY.fullmatch(binding["job_id"])
            or any(type(binding[key]) is not int or binding[key] < 1 for key in ("generation", "attempt", "scope_revision"))
            or binding["attempt"] > 3 or binding["scope_revision"] != scope["profile_revision"]
            or not isinstance(binding["request_digest"], str) or not DIGEST.fullmatch(binding["request_digest"])
            or binding["request_digest"] != digest(canonical_json(scope))):
        raise LeaseRefused("Report lease metadata do not bind the exact worker scope")


def active_binding(job, tick):
    lease_tick = job["lease_tick"]
    if job["state"] != "running" or type(lease_tick) is not int or not lease_tick <= tick < lease_tick + 3:
        raise LeaseRefused("The report has no unexpired running lease")
    scope = job["scope"]
    binding = {"job_id": job["job_id"], "generation": job["lease_generation"], "attempt": job["attempts"],
               "scope_revision": scope["profile_revision"], "request_digest": job["lease_request_digest"]}
    check_binding(scope, binding)
    return binding


def rendered_result(rows, binding):
    return {"rows": rows, "lease": binding, "report_digest": digest(canonical_json(rows))}


def require_current_binding(job, tick, binding):
    check_binding(job["scope"], binding)
    if binding != active_binding(job, tick):
        raise LeaseRefused("The result does not own the current report lease")


def validate_completion(job, tick, received):
    if (not isinstance(received, dict) or received.keys() != {"lease", "rows", "report_digest"}
            or not isinstance(received["rows"], list) or any(not isinstance(row, dict) for row in received["rows"])):
        raise LeaseRefused("The protected rendering result has the wrong shape")
    require_current_binding(job, tick, received["lease"])
    try:
        actual = digest(canonical_json(received["rows"]))
    except (TypeError, ValueError) as error:
        raise LeaseRefused("The protected rendering result is not canonical JSON") from error
    if received["report_digest"] != actual:
        raise LeaseRefused("The report digest differs from the exact rendering result")
    return received["rows"], actual
