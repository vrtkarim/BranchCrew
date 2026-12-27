"""The trusted Parcel example and its bounded repair operations."""

import re
import subprocess
import tempfile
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


def write_regression(path, cases):
    calls = [f"        ShippingQuoteTest.check({c.subtotal}, {c.weight}, {c.expected});"
             for c in dict.fromkeys(cases)]
    path.write_text("\n".join([
        "public final class RegressionTest {",
        "    public static void main(String[] args) {",
        *calls,
        "    }",
        "}",
        "",
    ]), encoding="utf-8", newline="\n")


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


def java_checks(repo, suites, phase, checks):
    """Return an assertion failure. A broken build or JVM is a workflow error."""
    with tempfile.TemporaryDirectory(prefix="parcel-") as classes:
        build = subprocess.run(
            ["javac", "--release", "17", "-encoding", "UTF-8", "-d", classes,
             repo / SOURCE, *suites],
            cwd=repo, capture_output=True, text=True, timeout=30,
        )
        if build.returncode:
            raise RuntimeError("Java compilation failed: " + build.stderr.strip())
        for suite in suites:
            test = subprocess.run(
                ["java", "-cp", classes, suite.stem],
                cwd=repo, capture_output=True, text=True, timeout=15,
            )
            passed = test.returncode == 0
            checks.append({"phase": phase, "suite": suite.stem, "passed": passed})
            print(f"  {phase} / {suite.stem}  {'PASS' if passed else 'FAIL'}", flush=True)
            if not passed:
                detail = test.stderr.strip()
                checks[-1]["detail"] = detail
                if "java.lang.AssertionError:" not in detail:
                    raise RuntimeError(f"{suite.stem} crashed: {detail}")
                return detail
    return None
