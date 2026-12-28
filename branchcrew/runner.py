"""Execute Java suites locally for Parcel or in disposable Linux containers."""

import io
import re
import subprocess
import tarfile
import tempfile
import uuid
from pathlib import Path

IMAGE = "maven:3.9.11-eclipse-temurin-17"
SCRIPT = Path(__file__).with_name("check.sh")
JAVA_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\.java")


class BuildError(RuntimeError):
    """Compilation failed before any assertions could run."""


def archive(files):
    """Send only explicit Java inputs. No host mounts, Git metadata or file modes."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as bundle:
        for name, data in files.items():
            if not JAVA_NAME.fullmatch(name):
                raise ValueError(f"Invalid Java filename: {name}")
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            bundle.addfile(entry, io.BytesIO(data))
    return buffer.getvalue()


def docker_check(files, suite):
    name = "branchcrew-" + uuid.uuid4().hex
    command = [
        "docker", "run", "--rm", "-i", "--name", name, "--pull=never",
        "--network=none", "--cap-drop=ALL", "--security-opt=no-new-privileges",
        "--read-only", "--user=65534:65534", "--pids-limit=128", "--cpus=1",
        "--memory=512m", "--memory-swap=512m", "--log-driver=none",
        "--tmpfs=/work:rw,noexec,nosuid,nodev,size=64m,mode=1777", "--workdir=/work",
        "--entrypoint=/usr/bin/env", IMAGE, "-i", "HOME=/work", "TMPDIR=/work",
        "PATH=/opt/java/openjdk/bin:/usr/bin:/bin", "LANG=C.UTF-8",
        "/bin/sh", "-c", SCRIPT.read_text(encoding="utf-8"), "check", suite,
    ]
    try:
        result = subprocess.run(command, input=archive(files), capture_output=True, timeout=60)
    except subprocess.TimeoutExpired:
        # Killing the client does not necessarily stop the container.
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=10)
        raise
    if result.returncode == 0:
        return None
    detail = result.stderr.decode("utf-8", "replace").strip()
    if result.returncode == 20:
        raise BuildError("Java compilation failed: " + detail)
    if result.returncode == 21:
        return detail or "Java assertion failed"
    if result.returncode == 22:
        raise RuntimeError(f"{suite} crashed or timed out: {detail}")
    raise RuntimeError(f"Docker failed ({result.returncode}): {detail}")


def local_checks(files, suites):
    with tempfile.TemporaryDirectory(prefix="parcel-") as tmp:
        for name, data in files.items():
            (Path(tmp) / name).write_bytes(data)
        build = subprocess.run(
            ["javac", "--release", "17", "-proc:none", "-encoding", "UTF-8", *files],
            cwd=tmp, capture_output=True, text=True, timeout=30,
        )
        if build.returncode:
            raise BuildError("Java compilation failed: " + build.stderr.strip())
        for suite in suites:
            test = subprocess.run(
                ["java", "-ea", "-cp", ".", suite], cwd=tmp,
                capture_output=True, text=True, timeout=15,
            )
            if test.returncode and "java.lang.AssertionError" not in test.stderr:
                raise RuntimeError(f"{suite} crashed: {test.stderr.strip()}")
            yield test.stderr.strip() if test.returncode else None


def java_checks(runner, sources, suites, phase, checks, proposal=None):
    """Check proposed file contents before the coordinator commits them."""
    files = {}
    for path in [*sources, *suites]:
        if not JAVA_NAME.fullmatch(path.name) or path.name in files:
            raise ValueError(f"Invalid or duplicate Java filename: {path.name}")
        files[path.name] = proposal[path] if proposal and path in proposal else path.read_bytes()
    names = [suite.stem for suite in suites]
    if runner == "docker":
        results = (docker_check(files, name) for name in names)
    elif runner == "local":
        results = local_checks(files, names)
    else:
        raise ValueError(f"Unknown Java runner: {runner}")
    for name, failure in zip(names, results):
        passed = failure is None
        checks.append({"phase": phase, "suite": name, "passed": passed})
        print(f"  {phase} / {name}  {'PASS' if passed else 'FAIL'}", flush=True)
        if failure is not None:
            checks[-1]["detail"] = failure
            return failure
    return None
