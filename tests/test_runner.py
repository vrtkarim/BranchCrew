import io
import os
import subprocess
import tarfile
import unittest
from pathlib import Path
from unittest.mock import patch

from branchcrew.runner import BuildError, archive, docker_check, java_checks


class RunnerTests(unittest.TestCase):
    def test_proposal_runs_in_container_without_changing_checkout(self):
        source, test = Path("src/Example.java"), Path("test/Check.java")
        inputs = {source: b"new source", test: b"new test"}
        checks = []
        with patch("branchcrew.runner.subprocess.run") as run:
            run.return_value.returncode = 0
            self.assertIsNone(java_checks("docker", [source], [test], "proposal", checks, inputs))
        args = run.call_args.args[0]
        for flag in ("--rm", "--read-only", "--network=none", "--cap-drop=ALL",
                     "--security-opt=no-new-privileges", "--user=65534:65534",
                     "--memory=512m", "--pids-limit=128", "--cpus=1"):
            self.assertIn(flag, args)
        self.assertNotIn("--mount", args)
        self.assertNotIn("-v", args)
        with tarfile.open(fileobj=io.BytesIO(run.call_args.kwargs["input"])) as tar:
            self.assertEqual(tar.getnames(), ["Example.java", "Check.java"])
            self.assertEqual(tar.extractfile("Example.java").read(), b"new source")
        self.assertEqual(checks, [{"phase": "proposal", "suite": "Check", "passed": True}])

    def test_reject_unsafe_archive_names(self):
        for name in ("../Escape.java", "A/B.java", "-X.java", ".git", "T.java\n"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                archive({name: b""})

    def test_docker_build_and_runtime_errors_are_not_reproductions(self):
        with patch("branchcrew.runner.subprocess.run") as run:
            for code, error in ((20, BuildError), (22, RuntimeError), (125, RuntimeError)):
                run.return_value = subprocess.CompletedProcess([], code, stderr=b"unavailable")
                with self.subTest(code=code), self.assertRaisesRegex(error, "unavailable"):
                    docker_check({}, "Check")
            self.assertEqual(run.call_count, 3)

    def test_timeout_removes_only_the_named_container(self):
        with patch("branchcrew.runner.subprocess.run",
                   side_effect=[subprocess.TimeoutExpired("docker", 60), None]) as run:
            with self.assertRaises(subprocess.TimeoutExpired):
                docker_check({}, "Check")
        start, stop = (call.args[0] for call in run.call_args_list)
        self.assertEqual(stop, ["docker", "rm", "-f", start[start.index("--name") + 1]])

    @unittest.skipUnless(os.getenv("BRANCHCREW_TEST_DOCKER") == "1", "requires Docker")
    def test_live_container_has_no_host_checkout_or_non_loopback_interface(self):
        source = b"""
            import java.net.NetworkInterface;
            import java.nio.file.*;
            public class Check {
                public static void main(String[] args) throws Exception {
                    assert !Files.exists(Path.of(".git"));
                    assert !Files.exists(Path.of("/var/run/docker.sock"));
                    assert (int) Files.getAttribute(Path.of("Check.java"), "unix:uid") == 65534;
                    assert NetworkInterface.networkInterfaces().allMatch(i -> i.getName().equals("lo"));
                    assert System.getenv("BRANCHCREW_TEST_DOCKER") == null;
                    assert !Files.isWritable(Path.of("/etc"));
                }
            }
        """
        self.assertIsNone(docker_check({"Check.java": source}, "Check"))
