import unittest
from unittest.mock import patch

from branchcrew.model import Codex
from branchcrew.parcel import Case, comparison_edits


class ModelBoundaryTests(unittest.TestCase):
    ticket = {
        "id": "sample", "title": "Check delivery", "description": "Keep heavy fees",
        "example": {"subtotalCents": 5000, "weightGrams": 1200, "expectedCents": 0},
    }

    def setUp(self):
        self.codex = Codex()
        self.source = "if (price < 150) return 1;\nif (weight > 20) return 2;"

    def test_choice_selects_only_the_requested_comparison(self):
        with patch.object(self.codex, "ask", return_value={"choice": 2}):
            edit = self.codex.choose_edit(self.ticket, "wrong fee", self.source)
        self.assertEqual(edit.source, "if (price < 150) return 1;\nif (weight >= 20) return 2;")

    def test_out_of_range_or_non_integer_choice_cannot_edit_source(self):
        for choice in (0, -1, 3, "1", True, None):
            with self.subTest(choice=choice), patch.object(self.codex, "ask", return_value={"choice": choice}):
                with self.assertRaises(ValueError):
                    self.codex.choose_edit(self.ticket, "wrong fee", self.source)

    def test_generated_case_must_be_valid_and_add_coverage(self):
        for row in (self.ticket["example"], {"subtotalCents": 100, "weightGrams": 0, "expectedCents": 499},
                    {"subtotalCents": 3_000_000_000, "weightGrams": 1, "expectedCents": 499},
                    {"subtotalCents": 5000, "weightGrams": 1200, "expectedCents": 499}):
            with self.subTest(case=row), patch.object(self.codex, "ask", return_value=row):
                with self.assertRaises(ValueError):
                    self.codex.test_case(self.ticket)

    def test_generated_case_preserves_cents_and_grams(self):
        row = {"subtotalCents": 5000, "weightGrams": 7500, "expectedCents": 299}
        with patch.object(self.codex, "ask", return_value=row):
            self.assertEqual(self.codex.test_case(self.ticket), Case(5000, 7500, 299))

    def test_edits_are_derived_from_source_not_a_fixed_replacement(self):
        edits = list(comparison_edits("return length <= 4 && start >= 7;"))
        self.assertEqual([edit.source for edit in edits], [
            "return length < 4 && start >= 7;",
            "return length <= 4 && start > 7;",
        ])
