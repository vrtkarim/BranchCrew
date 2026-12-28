"""Import small, dependency-free Java snapshots and build regression cases."""

import re
from dataclasses import dataclass
from pathlib import Path

from .manager import intent
from .parcel import EXAMPLE, HELD_OUT, PUBLIC, SOURCE, Case, Edit
from .runner import JAVA_NAME

REGRESSION = Path("test/RegressionTest.java")


@dataclass(frozen=True)
class Project:
    root: Path
    sources: tuple[Path, ...]
    public: tuple[Path, ...]
    held_out: Path

    @classmethod
    def load(cls, root, held_out):
        root = root.resolve(strict=True)
        files = []
        for folder in ("src", "test"):
            directory = root / folder
            if not directory.is_dir() or directory.resolve() != directory:
                raise ValueError(f"Expected a regular {folder}/ directory")
            paths = sorted(directory.glob("*.java"))
            if not paths or any(directory.glob("*/*.java")):
                raise ValueError(f"Use a flat {folder}/ directory with Java files")
            files.append(tuple(path.relative_to(root) for path in paths))
        sources, public = files
        names = {REGRESSION.name.lower()}
        for path in [*(root / p for p in sources + public), held_out]:
            if not path.is_file() or path.is_symlink() or not JAVA_NAME.fullmatch(path.name):
                raise ValueError(f"Expected a regular Java file: {path}")
            if path.name.lower() in names:
                raise ValueError(f"Duplicate or reserved Java filename: {path.name}")
            names.add(path.name.lower())
            if path.stat().st_size > 128 * 1024 or len(names) > 33:
                raise ValueError("Use at most 32 Java files of at most 128 KiB each")
            path.read_text(encoding="utf-8")
        return cls(root, sources, public, held_out.resolve())


PARCEL = Project(EXAMPLE, (SOURCE,), (PUBLIC,), HELD_OUT)


def validate_ticket(ticket, project, mode):
    if not isinstance(ticket, dict) or any(
        not isinstance(ticket.get(field), str) or not ticket[field].strip()
        for field in ("id", "title", "description")
    ):
        raise ValueError("A ticket needs an id, title and description")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,47}", ticket["id"]):
        raise ValueError("Use a lowercase ticket id with letters, digits or hyphens")
    intent(ticket)
    if project is PARCEL:
        Case.parse(ticket.get("example"))
    elif mode != "ai" or "example" in ticket:
        java_regression(ticket.get("example"))


def source_edit(files, patch):
    """Resolve a single replacement against the exact source sent to the model."""
    if not isinstance(patch, dict) or set(patch) != {"path", "before", "after"} or any(
        not isinstance(value, str) or "\x00" in value for value in patch.values()
    ):
        raise ValueError("Expected a path and two source snippets")
    name, before, after = patch["path"], patch["before"], patch["after"]
    if name not in files or not name.startswith("src/"):
        raise ValueError("The model must select an existing source file")
    original = files[name]
    if not before.strip() or original.count(before) != 1 or before == after:
        raise ValueError("A patch must change one unique source snippet")
    updated = original.replace(before, after, 1)
    if len(updated.encode("utf-8")) > 128 * 1024:
        raise ValueError("The replacement exceeds the source file size limit")
    line = original.count("\n", 0, original.index(before)) + 1
    return Path(name), Edit(f"Replace source at line {line}", updated)


def java_regression(example):
    """Generate a check for an int-valued static method from structured inputs."""
    if not isinstance(example, dict) or set(example) != {"method", "args", "expected"}:
        raise ValueError("A Java example needs method, args and expected")
    method, args, expected = example["method"], example["args"], example["expected"]
    if not isinstance(method, str) or not re.fullmatch(
        r"[A-Za-z_]\w*\.[A-Za-z_]\w*", method, re.ASCII
    ):
        raise ValueError("Use a static method name such as ShiftMinutes.between")
    if not isinstance(args, list) or len(args) > 32 or any(
        type(i) is not int or not -(2**31) <= i < 2**31 for i in [*args, expected]
    ):
        raise ValueError("Supply up to 32 Java int arguments and an int result")
    call = f"{method}({', '.join(map(str, args))})"
    return f"""public final class RegressionTest {{
    public static void main(String[] args) {{
        int actual = {call};
        if (actual != {expected}) {{
            throw new AssertionError("{call}: expected {expected}, got " + actual);
        }}
    }}
}}
""".encode("utf-8")
