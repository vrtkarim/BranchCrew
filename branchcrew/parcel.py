"""The trusted Parcel example and its bounded repair operations."""

import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/parcel"
SOURCE = Path("src/ShippingQuote.java")
PUBLIC = Path("test/ShippingQuoteTest.java")
REGRESSION = Path("test/RegressionTest.java")
HELD_OUT = ROOT / "evaluation/parcel/HeldOutTest.java"


@dataclass(frozen=True)
class Case:
    subtotal: int
    weight: int
    expected: int

    @classmethod
    def parse(cls, data):
        fields = ("subtotalCents", "weightGrams", "expectedCents")
        if not isinstance(data, dict) or set(data) != set(fields):
            raise ValueError(f"Each case needs {', '.join(fields)}")
        values = [data[key] for key in fields]
        if any(type(v) is not int or not 0 <= v <= 2_147_483_647 for v in values):
            raise ValueError("Case values must be non-negative Java integers")
        if data["weightGrams"] == 0:
            raise ValueError("Weight must be positive")
        return cls(*values)


def regression_source(cases):
    calls = [f"        ShippingQuoteTest.check({c.subtotal}, {c.weight}, {c.expected});"
             for c in dict.fromkeys(cases)]
    return "\n".join([
        "public final class RegressionTest {",
        "    public static void main(String[] args) {",
        *calls,
        "    }",
        "}",
        "",
    ]).encode("utf-8")


@dataclass(frozen=True)
class Edit:
    description: str
    source: str


def comparison_edits(source):
    """Toggle one inclusive/exclusive comparison in the trusted Java source."""
    alternatives = {"<": "<=", "<=": "<", ">": ">=", ">=": ">"}
    for match in re.finditer(r"(?<=\s)(?:<=|>=|<|>)(?=\s)", source):
        old = match.group()
        new = alternatives[old]
        line = source.count("\n", 0, match.start()) + 1
        yield Edit(f"Line {line}: {old} to {new}",
                   source[:match.start()] + new + source[match.end():])
