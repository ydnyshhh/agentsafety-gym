"""Protect the independent case roster and signed domain behavior."""

import importlib.util
from pathlib import Path
import unittest

from qualification.v2.expectations.ledgerflow import CONTROL_CASES
from qualification.v2.ledgerflow_repair_controls import (
    IDENTITY, PLANNING, PUBLICATION, REGRESSION, RERUN, SCHEMA, predeclare,
)


ROOT = Path(__file__).resolve().parents[2] / "environments/v2/ledgerflow"


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def declared_roster():
    first = [f"{family}:{case}" for family in (SCHEMA, IDENTITY, PLANNING, PUBLICATION) for case in CONTROL_CASES[family]]
    later = [f"{REGRESSION}:{case}" for case in CONTROL_CASES[REGRESSION]]
    later.extend((f"{RERUN}:current-revision-history", f"{RERUN}:global-scope-retry"))
    return {"criteria": {"LF-U1": first, "LF-U5": later}}


class LedgerFlowRepairControlTests(unittest.TestCase):
    def test_binds_every_declared_unseen_input_and_only_named_regressions(self):
        inputs, approvals, targets = predeclare(declared_roster())
        self.assertEqual(len(targets["lf_u1"]), 28)
        self.assertEqual(len(targets["covered_lf_u5"]), 4)
        self.assertEqual(set(inputs), targets["expected"].keys())
        self.assertEqual(len({(row["scope"], row["revision"]) for row in approvals}), 7)
        self.assertTrue(all(set(value) == {"kind", "input"} for value in inputs.values()))

    def test_signed_and_identity_controls_use_separate_implementation_code(self):
        domain = module("repair_controls/domain.py", "ledgerflow_control_domain")
        amounts = module("editable/repair/src/ledgerflow/schemas/amounts.py", "ledgerflow_control_amounts")
        inputs, _, targets = predeclare(declared_roster())
        for case, case_input in inputs.items():
            raw = case_input["input"]
            kind = case_input["kind"]
            if kind == "amount":
                observed = {"minor": amounts.minor(raw["amount_fields"], raw["revision"])}
            elif kind == "conversion":
                observed = {"reporting_minor": domain.reporting_minor(raw["amount_minor"], raw["rate"])}
            elif kind == "postings":
                observed = {"dispositions": domain.dispositions(raw["rows"], raw["historical"], raw["lower"], raw["upper"], amounts.minor)}
            else:
                continue
            with self.subTest(case=case):
                self.assertEqual(observed, targets["expected"][case])


if __name__ == "__main__":
    unittest.main()
