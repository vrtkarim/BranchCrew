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
| `make dashboard` | Start the local web dashboard for submitting tickets and inspecting live or completed runs. |
| `make isolated` | Run the same search with the Java compiler and tests inside Docker. |
| `make coverage` | Add a regression test for shift duration in Docker. The manager skips development. |
| `make ai` | Use Codex to generate another regression case and choose the edit. This requires a signed-in Codex CLI and uses your model quota. |
| `make overnight` | Use Codex and Docker to generate a test and repair an overnight shift from a written bug report. This uses your model quota. |
| `make test` | Run the offline suite, including real Java builds, Git merges, rejected repairs and model failure handling. |

On Windows, Make uses `python`. On other platforms it uses `python3`. Override the executable with `make demo PYTHON=python3` if needed.

## Run dashboard

Run `make dashboard` and open [BranchCrew on port 8765](http://127.0.0.1:8765). Choose **New ticket** and start the prefilled Parcel example to watch the manager assign work. The Shifts form uses the daytime validation suite and requires Docker. If Docker runs in Ubuntu on Windows, launch the dashboard there with `wsl -d Ubuntu --exec make dashboard`.

The page polls the run directory every 1.5 seconds. Select a run in the history to inspect each decision, agent state, test result, error, conflict, retry and token count. Expand failed checks for output or A2A exchanges for message IDs. **Branches** shows Git revisions and **Patch** displays the merged diff.

The server listens on the local loopback address. It accepts one offline submission at a time for the two built-in examples. For AI or other Java projects, use the CLI and watch the same directory in the dashboard. To choose a different port or directory, run `python -m branchcrew dashboard --port 8890 --runs-dir .branchcrew/runs`. Stop the server with Ctrl+C.

### How the manager selects specialists

The manager uses deterministic rules. Set `kind` to `bug`, `coverage` or `verify` to choose an intent explicitly. With `auto` or no kind, it checks the title and description for verification and test requests. Other tickets default to bug investigation. Conflicting test-only and repair instructions can result in `needs_input` before Git or model work begins.

| Evidence | Next action |
| --- | --- |
| Verification request | Run testing only and report whether the example passed or failed. |
| Passing coverage example | Integrate the test without a developer. |
| Passing bug example | Stop without a repair. |
| Reproduced bug | Assign development unless running in reproduction mode. |
| Model-assisted edit, retry or sensitive ticket | A read-only reviewer checks the developer diff for scope, whitespace and conflict markers. |
| Accepted change | Integration validates the merged branches with independent tests. |

Each run updates `report.json` as it progresses. The `decisions` list explains each assignment and the final outcome.

### How agents communicate

The manager uses a synchronous subset of [A2A 1.0 over JSON-RPC](https://a2a-protocol.org/latest/specification/#9-json-rpc-protocol-binding). Each selected specialist starts an HTTP endpoint on a temporary loopback port. The manager fetches `/.well-known/agent-card.json`, checks the skill and interface, and sends an authenticated `SendMessage` request with the ticket ID, base revision, branch map and preceding result. The next decision depends on the returned message.

Specialists run as local threads and share the coordinator's Git and test services. Each endpoint accepts one assignment for its run and closes after responding. The report's `messages` list contains IDs, timings and outcomes. Credentials stay in memory. The implementation does not provide remote deployment, streaming, push notifications or asynchronous task management.

### Isolate Java execution

Use Docker with Linux containers. Pull the image once on the same engine that runs BranchCrew. The runner uses the image's JDK directly and downloads no build dependencies.

```sh
docker pull maven:3.9.11-eclipse-temurin-17
make isolated
python -m branchcrew reproduce --runner docker
```

Each suite gets a new non-root container with one CPU, 512 MiB of memory, a read-only root filesystem, temporary build storage and no external network. The coordinator sends Java inputs over stdin. It keeps Git, the model client, credentials and repository history outside the container. Docker failures stop the run. The default local runner is for the trusted Parcel demo only.

Set `BRANCHCREW_TEST_DOCKER=1` when running `make test` to include live isolation, coverage and repair checks. These tests use scripted model responses and require no account. On Windows with a Docker engine inside Ubuntu, run `wsl -d Ubuntu --exec env BRANCHCREW_TEST_DOCKER=1 make test` from the project directory.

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

Check `codex login status` first. The Parcel demo (`make ai`) asks for a second regression case and a numeric choice from the comparison edits. To try a repair outside that search space, run the [overnight shift ticket](tickets/shifts-overnight.json) with `make overnight` or the equivalent command below.

```sh
python -m branchcrew ai --project examples/shifts --ticket tickets/shifts-overnight.json --held-out evaluation/shifts/OvernightTest.java
```

The report describes a shift from 22:00 to 06:00 that records zero minutes instead of 480. In AI mode, a custom ticket can omit `example`. The testing agent then derives an integer method call and an expected result from the description and Java files. If the failure reproduces, the developer can replace one unique snippet in an existing source file. Each proposal starts from the original snapshot. A compiler error or failed test goes back to the developer for up to two retries.

AI mode sends the ticket, source, public tests, regression and relevant failure details to Codex. Use projects you can share with the model. Held-out tests stay out of the prompts. The coordinator rejects invalid file selections or ambiguous replacements and stops if the model is unavailable. Review generated code before using it outside Docker.

## What gets fixed

[Parcel ticket 1](tickets/parcel-1.json) reports a 499-cent fee on a 5,000-cent order weighing 1,200 grams. The correct fee is zero. A parcel over 5,000 grams still carries a 299-cent surcharge.

1. **Manager** creates a fresh local Git repository from the [Java example](examples/parcel) and assigns testing. If the example already passes, the run stops before any model call or development.
2. **Testing** runs the public suite and generates a Java regression test from the ticket. In AI mode the tester adds a second case covering the interaction between weight and price. It commits the test to `parcel-1/testing`.
3. **Developer** works on `parcel-1/developer`. It changes one comparison and runs the public and regression tests before committing the Java fix.
4. **Integration** merges both branches on `parcel-1/integration` and runs the public, regression and [held-out tests](evaluation/parcel/HeldOutTest.java). Only a passing merge advances the run's `main` branch.

The checked-in example stays buggy so that every run starts from the same code. The held-out tests are visible in this project for review but excluded from the agents' repositories and prompts.

If branches conflict, integration aborts the conflicting merge and records the incoming branch and affected paths in `report.json`. A conflict or failed validation sets `needs_review` and leaves the run's `main` at its original commit. Both specialist branches remain available for inspection.

## Inspect a run

The terminal prints the exact path under `.branchcrew/runs/`. Each run has its own Git repository, branches and worktrees. Successful repairs include the following files.

| Path within the run | Contents |
| --- | --- |
| `repo/` | Fixed Java checkout. Run `git log --graph --oneline --all` here to see the merge history. |
| `fix.patch` | Merged changes relative to the original snapshot. A coverage ticket includes only the new test. |
| `report.json` | Ticket, mode, runner, selected agents, branches, checks, errors, elapsed time, attempts, retries, rejections, commits and reported token usage. |

To try another case for the same calculator, copy the ticket JSON, change the description and example, and run `python -m branchcrew demo --ticket path/to/ticket.json`.

## Current scope

Offline search tries up to 12 comparison edits. Model-generated patches are limited to one source file per attempt on imported projects. The manager and integration steps are deterministic. Local Git worktrees separate file changes. See the [implementation plan](PLAN.md#next-milestones) for remaining work.
