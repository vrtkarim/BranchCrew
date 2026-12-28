"""Create a new local Git history for each ticket. Never edit the parent project."""

import os
import shutil
import subprocess


def git(repo, *args, raw=False):
    # A command invoked from a Git hook must not inherit its index or working tree.
    env = os.environ.copy()
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
        env.pop(key, None)
    result = subprocess.run(
        ["git", *args], cwd=repo, env=env, capture_output=True, timeout=30,
    )
    if result.returncode:
        detail = (result.stderr.strip() or result.stdout.strip()).decode("utf-8", "replace")
        raise RuntimeError(f"git {args[0]}: {detail}")
    return result.stdout if raw else result.stdout.decode("utf-8", "replace")


def seed(repo, project):
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "core.autocrlf", "false")
    git(repo, "config", "commit.gpgSign", "false")
    git(repo, "config", "user.name", "BranchCrew")
    git(repo, "config", "user.email", "branchcrew@example.invalid")
    inputs = project.sources + project.public
    for path in inputs:
        (repo / path).parent.mkdir(exist_ok=True)
        shutil.copyfile(project.root / path, repo / path)
    git(repo, "add", "--", *inputs)
    git(repo, "commit", "-m", "Import Java snapshot before the ticket")
    return git(repo, "rev-parse", "HEAD").strip()


def worktree(repo, branch, role):
    directory = repo.parent / role
    git(repo, "worktree", "add", "-b", branch, str(directory), "main")
    return directory


def commit(directory, path, message):
    git(directory, "add", "--", path)
    git(directory, "commit", "-m", message)
