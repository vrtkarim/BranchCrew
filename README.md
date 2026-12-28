# BranchCrew

BranchCrew routes a Java maintenance ticket to specialists, tests their changes on separate Git branches and validates the merge. Try a shipping calculator repair or a request for more test coverage.

The [implementation plan](PLAN.md) tracks progress against the [course brief](projectaiagents.pdf). The coordinator uses Python's standard library. The code under repair and its tests are Java. GNU Make runs the project from this directory.

## Try the first ticket

Install GNU Make, Git 2.28 or later, Python 3.10 or later, and a JDK 17 or later. Make sure `java` and `javac` are on your path. No Python packages or build plugins are needed.

```sh
make reproduce
make demo
make test
```

| Command | Result |
| --- | --- |
| `make reproduce` | Run the public tests and reproduce the customer's report. An initial regression failure is expected. Stop before developing a fix. |
| `make demo` | Try comparison edits locally until one passes the tests, then verify the merge. This offline baseline makes no model calls. |
| `make isolated` | Run the same search with the Java compiler and tests inside Docker. |
| `make coverage` | Add a regression test for shift duration in Docker. The manager skips development. |
| `make ai` | Use Codex to generate another regression case and choose the edit. This requires a signed-in Codex CLI and uses your model quota. |
| `make test` | Run the offline suite, including real Java builds, Git merges, rejected repairs and model failure handling. |

On Windows, Make uses `python`. On other platforms it uses `python3`. Override the executable with `make demo PYTHON=python3` if needed.

### Isolate Java execution

Use Docker with Linux containers. Pull the image once on the same engine that runs BranchCrew. The runner uses the image's JDK directly and downloads no build dependencies.

```sh
docker pull maven:3.9.11-eclipse-temurin-17
make isolated
python -m branchcrew reproduce --runner docker
```

Each suite gets a new non-root container with one CPU, 512 MiB of memory, a read-only root filesystem, temporary build storage and no external network. The coordinator sends Java inputs over stdin. It keeps Git, the model client, credentials and repository history outside the container. Docker failures stop the run. The default local runner is for the trusted Parcel demo only.

Set `BRANCHCREW_TEST_DOCKER=1` when running `make test` to include the live isolation check.

### Try a different Java project

```sh
python -m branchcrew demo --project examples/shifts --ticket tickets/shifts-coverage.json --held-out evaluation/shifts/DaytimeTest.java
```

The [coverage ticket](tickets/shifts-coverage.json) checks that a shift from noon to noon lasts zero minutes. When a `coverage` case passes, integration merges the test alone. When it fails, the manager flags the discrepancy for review and stops. For a `bug` ticket, the manager assigns a developer only after reproducing a failing assertion.

To use another snapshot, supply `--project` and `--held-out` together. Docker is mandatory for these runs.

- Put dependency-free Java 17 source files directly under `src/`. Each file directly under `test/` should be a Java test with a `main` method. Use the default package, unique filenames and no more than 32 Java files of 128 KiB each. Reserve `RegressionTest.java` for the testing agent.
- Provide an independent validation class outside those folders via `--held-out`. The runner enables Java assertions with `-ea`. Only the source and public test files go into the new Git repo.
- Copy the coverage ticket and provide an `id`, `title`, `description`, `kind` and `example`. The example specifies a static method, integer arguments and an expected integer result. Use `reproduce` to stop after checking the example or `demo` to let the team integrate a test or search for a comparison fix.

### Run with AI

Check `codex login status`, then run `make ai`. For a reproduced ticket, the testing role sends the ticket to Codex. The developer role sends the ticket, Java source, failure and candidate edits. The model returns numeric decisions. BranchCrew validates them and performs file operations locally. An unavailable model or rejected decision fails the run.

## What gets fixed

[Parcel ticket 1](tickets/parcel-1.json) reports a 499-cent fee on a 5,000-cent order weighing 1,200 grams. The correct fee is zero. A parcel over 5,000 grams still carries a 299-cent surcharge.

1. **Manager** creates a fresh local Git repository from the [Java example](examples/parcel) and assigns testing. If the example already passes, the run stops before any model call or development.
2. **Testing** runs the public suite and generates a Java regression test from the ticket. In AI mode the tester adds a second case covering the interaction between weight and price. It commits the test to `parcel-1/testing`.
3. **Developer** works on `parcel-1/developer`. It changes one comparison and runs the public and regression tests before committing the Java fix.
4. **Integration** merges both branches on `parcel-1/integration` and runs the public, regression and [held-out tests](evaluation/parcel/HeldOutTest.java). Only a passing merge advances the run's `main` branch.

The checked-in example stays buggy so that every run starts from the same code. The held-out tests are visible in this project for review but excluded from the agents' repositories and prompts.

## Inspect a run

The terminal prints the exact path under `.branchcrew/runs/`. Each run has its own Git repository, branches and worktrees. Successful repairs include the following files.

| Path within the run | Contents |
| --- | --- |
| `repo/` | Fixed Java checkout. Run `git log --graph --oneline --all` here to see the merge history. |
| `fix.patch` | Source change and regression test, relative to the original Java checkout. |
| `report.json` | Ticket, mode, selected agents, branches, checks, errors, elapsed time, attempts, commits and reported token usage. |

To try another case for the same calculator, copy the ticket JSON, change the description and example, and run `python -m branchcrew demo --ticket path/to/ticket.json`.

## Current scope

The offline repair search changes the inclusivity of a single comparison. The manager and integration steps are deterministic. Local Git worktrees separate file changes. General patches for unseen issues, A2A communication, a dashboard and comparative experiments are [planned](PLAN.md#next-milestones).
