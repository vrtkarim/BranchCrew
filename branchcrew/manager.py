"""Choose one assignment at a time using ticket intent and specialist results."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Decision:
    role: str | None
    reason: str
    outcome: str | None = None


def intent(ticket):
    kind = ticket.get("kind", "auto")
    if kind != "auto":
        if kind not in ("bug", "verify", "coverage"):
            raise ValueError("Use ticket kind auto, bug, verify or coverage")
        return kind
    text = (ticket["title"] + " " + ticket["description"]).lower()
    if re.search(r"\b(?:verify only|reproduce only|do not (?:fix|edit|change)|"
                 r"no (?:code )?changes)\b", text) or re.match(r"(verify|reproduce|confirm)\b", text):
        return "verify"
    if re.search(r"\b(?:add|write|create|extend|improve) (?:a |the )?(?:regression |unit |test )?"
                 r"(?:tests?|coverage)\b", text) or text.startswith("cover "):
        if re.search(r"\b(?:fix|repair|correct)\b", text):
            return "clarify"
        return "coverage"
    return "bug"


def decide(ticket, mode, kind, result=None):
    if kind == "clarify":
        return Decision(None, "Specify bug or coverage to clarify whether source edits are allowed.",
                        "needs_input")
    if result is None:
        purpose = {"coverage": "Confirm existing behavior before adding coverage.",
                   "verify": "Check the reported behavior without changing the project.",
                   "bug": "Reproduce the bug before assigning a developer."}
        return Decision("testing", purpose[kind])
    outcome = result["outcome"]
    if outcome == "passed":
        if kind == "verify":
            return Decision(None, "The requested check passed.", "verified")
        if kind != "coverage":
            return Decision(None, "The reported failure did not reproduce.", "not_reproduced")
        if mode == "reproduce":
            return Decision(None, "The coverage example passed in reproduction mode.", "verified")
        return Decision("integration", "The coverage check passed. Merge the test alone.")
    if outcome == "reproduced":
        if mode == "reproduce" or kind == "verify":
            return Decision(None, "The failure reproduced. No repair was requested.", "reproduced")
        return Decision("developer", "A regression failed against a passing baseline.")
    if outcome == "repaired":
        if mode == "ai":
            return Decision("reviewer", "Check the scope of the model-assisted change.")
        if result["retries"]:
            return Decision("reviewer", "Review the accepted edit after failed attempts.")
        if re.search(r"\b(?:billing|payments?|security|permissions?|critical)\b",
                     ticket["title"] + " " + ticket["description"], re.I):
            return Decision("reviewer", "The ticket describes a sensitive change.")
        return Decision("integration", "The first edit passed the public and regression tests.")
    if outcome == "approved":
        return Decision("integration", "Review passed. Validate the combined branches.")
    if outcome == "integrated":
        return Decision(None, "The merged revision passed validation.",
                        "covered" if kind == "coverage" else "fixed")
    raise ValueError(f"Unexpected specialist outcome: {outcome}")
