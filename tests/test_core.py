"""Tests for the parts that must never silently change: normalisation, dedupe, the waterfall
rule, the anti-hallucination check, label checking, and the demo end to end.

Run: python -m unittest discover tests
"""
from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from waterfall import config  # noqa: E402
from waterfall.common import clean_linkedin, name_key, root_domain  # noqa: E402
from waterfall.db import DB  # noqa: E402
from waterfall.engine import fill  # noqa: E402
from waterfall.llm import parse_json  # noqa: E402
from waterfall.prompts import check_label, verify_extraction  # noqa: E402
from stages.s10_ingest import mapping, parse_row  # noqa: E402


class Normalise(unittest.TestCase):
    def test_root_domain(self):
        self.assertEqual(root_domain("https://www.shop.acme.com/about?x=1"), "acme.com")
        self.assertEqual(root_domain("blog.acme.co.uk"), "acme.co.uk")
        self.assertIsNone(root_domain("https://facebook.com/acme"))  # a social page is not a company domain
        self.assertIsNone(root_domain("not a domain"))

    def test_name_key(self):
        self.assertEqual(name_key("The Acme Co."), name_key("ACME"))

    def test_linkedin(self):
        self.assertEqual(clean_linkedin("linkedin.com/in/Jane-Doe/?trk=x"), "https://www.linkedin.com/in/jane-doe")
        self.assertIsNone(clean_linkedin("https://example.test/in/jane"))


class Ingest(unittest.TestCase):
    def test_header_aliases(self):
        m = mapping(["Company Name", "Website", "First Name", "Last", "Job Title", "Work Email"])
        self.assertEqual(m["company"], "Company Name")
        self.assertEqual(m["domain"], "Website")
        self.assertEqual(m["title"], "Job Title")

    def test_name_column_means_company_when_alone(self):
        self.assertEqual(mapping(["name", "website"])["company"], "name")
        self.assertEqual(mapping(["company", "name"])["full_name"], "name")

    def test_domain_falls_back_to_email(self):
        m = mapping(["first_name", "last_name", "email"])
        company, person = parse_row({"first_name": "A", "last_name": "B", "email": "a@sub.acme.test"}, m)
        self.assertEqual(company["domain"], "acme.test")
        self.assertEqual(person["email"], "a@sub.acme.test")


class P:  # a fake provider
    def __init__(self, name, paid, answer):
        self.NAME, self.PAID, self.answer = name, paid, answer


class Waterfall(unittest.TestCase):
    def setUp(self):
        os.environ.pop("DEMO_MODE", None)
        self.db = DB.__new__(DB)
        import sqlite3
        self.db.conn = sqlite3.connect(":memory:")
        self.db.conn.row_factory = sqlite3.Row
        self.db.conn.executescript((ROOT / "db" / "schema.sql").read_text())

    def test_first_good_answer_wins_and_input_is_kept(self):
        a = P("a", False, {"industry": "", "employees": "lots", "name": "Wrong"})
        b = P("b", True, {"industry": "Machinery", "employees": 120})
        c = P("c", True, {"industry": "Other", "employees": 5})
        data, src = {"name": "Acme"}, {"name": "input"}
        out = fill(self.db, "C1", data, src, ["name", "industry", "employees"], [a, b, c],
                   lambda p: p.answer, "company", spend=True)
        self.assertEqual(data, {"name": "Acme", "industry": "Machinery", "employees": 120})
        self.assertEqual(src, {"name": "input", "industry": "b", "employees": "b"})
        self.assertEqual(out["called"], {"a": 1, "b": 1})  # c never asked: nothing left to fill

    def test_paid_providers_wait_for_spend_and_answers_are_cached(self):
        b = P("b", True, {"industry": "Machinery"})
        calls = []
        ask = lambda p: calls.append(p.NAME) or p.answer  # noqa: E731
        out = fill(self.db, "C1", {}, {}, ["industry"], [b], ask, "company", spend=False)
        self.assertEqual((out["pending"], calls), (["b"], []))
        fill(self.db, "C1", {}, {}, ["industry"], [b], ask, "company", spend=True)
        data = {}
        fill(self.db, "C1", data, {}, ["industry"], [b], ask, "company", spend=True)
        self.assertEqual(calls, ["b"])  # second run read the cache
        self.assertEqual(data["industry"], "Machinery")

    def test_rejected_value_falls_through(self):
        a = P("a", True, {"email": "x@other.test"})
        b = P("b", True, {"email": "x@acme.test"})
        data, src = {}, {}
        fill(self.db, "P1", data, src, ["email"], [a, b], lambda p: p.answer, "person", spend=True,
             valid=lambda f, v: bool(v) and v.endswith("@acme.test"))
        self.assertEqual((data["email"], src["email"]), ("x@acme.test", "b"))


class LLMChecks(unittest.TestCase):
    def test_verify_extraction_drops_invented_people(self):
        page = "Our team\nJane Doe - President\nTom Ray - Plant Manager (tom@widgets.test)"
        kept, dropped = verify_extraction([
            {"name": "Jane Doe", "title": "President", "email": "jane@widgets.test"},
            {"name": "Tom Ray", "title": "Plant Manager", "email": "tom@widgets.test"},
            {"name": "Pat Invented", "title": "CEO", "email": None}], page)
        self.assertEqual([p["name"] for p in kept], ["Jane Doe", "Tom Ray"])
        self.assertIsNone(kept[0]["email"])  # not on the page -> blanked
        self.assertEqual(kept[1]["email"], "tom@widgets.test")
        self.assertEqual(dropped, ["Pat Invented"])

    def test_labels_outside_the_list_become_unclear(self):
        self.assertEqual(check_label({"label": "FIT", "confidence": 2}, ["fit", "not"]),
                         {"label": "fit", "confidence": 1.0, "reason": ""})
        self.assertEqual(check_label({"label": "great"}, ["fit", "not"])["label"], "unclear")

    def test_parse_json_tolerates_prose(self):
        self.assertEqual(parse_json('Sure! {"label": "fit"} hope that helps'), {"label": "fit"})


class Config(unittest.TestCase):
    def test_example_is_valid(self):
        config.load(str(ROOT / "config" / "examples" / "default.yaml"))

    def test_catches_unknown_provider(self):
        errs = config.check({"name": "x", "company": {"providers": ["website", "clearbitz"]}})
        self.assertTrue(any("clearbitz" in e for e in errs))


class DemoEndToEnd(unittest.TestCase):
    def test_demo(self):
        out = subprocess.run([sys.executable, str(ROOT / "run.py"), "demo"], capture_output=True, text=True,
                             cwd=ROOT, timeout=120, env={**os.environ, "DEMO_MODE": "1"})
        self.assertEqual(out.returncode, 0, out.stderr)
        for s in ("10 ingest:", "20 company:", "30 website people:", "dropped", "40 people:", "50 verify:",
                  "60 classify:", "DEMO DONE"):
            self.assertIn(s, out.stdout)


if __name__ == "__main__":
    unittest.main()
