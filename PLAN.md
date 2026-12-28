# BranchCrew implementation plan

## First milestone — repair a Java shipping quote

**Implemented and tested.** Both the offline search and the AI workflow repaired the example. The AI run selected the correct edit on its first attempt. The integrated change passed the public, regression and held-out suites.

A customer gets charged 499 cents for standard delivery when the order subtotal is exactly 5,000 cents. The store offers free standard delivery from 5,000 cents. A heavy parcel still carries a separate surcharge.

Keep the faulty Java project under `examples/parcel`. Each run starts a new local Git repository from that snapshot. Only that run's repository can receive the repair. A fresh run must reproduce the same failure.

| Step | Work | Acceptance check |
| --- | --- | --- |
| 1 | Add a Java delivery calculator, public tests, ticket and independent validation tests. | Existing tests pass while the reported order fails. |
| 2 | Use a root Makefile to drive the Python coordinator, Git and the JDK. | The demo works from a fresh checkout with no third-party Python packages. |
| 3 | Have the manager assign a tester, then request a developer only for a reproduced failure. | A passing regression skips development. Invalid inputs and broken builds stop the run. |
| 4 | Generate regression cases and select a repair in separate agent worktrees. | The tester commits a failing Java test. The developer commits a production change that passes both public and regression tests. |
| 5 | Merge both branches into an integration branch and run independent checks. | Only a fully passing merge advances the run's main branch. Keep the Git history, patch and run report. |
| 6 | Exercise the workflow with a model and with a repeatable offline baseline. | In AI mode the model proposes cases and chooses among source-derived comparison edits. In offline mode use the ticket example and test candidates until one passes. Record which mode ran. |

The local Parcel runner accepts numeric decisions and comparison edits. Keep local execution limited to this trusted example.

## Second milestone — isolated builds and new tickets

**Working for small Java snapshots.** The coordinator imports source and public tests into a new Git repository. For imported projects, every build and test runs inside a disposable, resource-limited Linux container without host mounts or external networking. The coordinator, Git operations and Codex client remain on the host.

| Scenario | What has been verified |
| --- | --- |
| Parcel in Docker | The offline search reproduces the wrong charge and integrates a fix that passes the three suites. |
| Shift coverage | The manager selects testing and integration. Only a new test reaches the run's main branch. A contradictory expectation requires review. |
| Overnight shift | A scripted model supplies a regression case and source replacements. Docker rejects a compile error and a regression before the third proposal passes. A live model run on this ticket remains to be evaluated. |
| Conflicting edits | Two branches change the same line in the shift calculator. Integration records the conflicting branch and path, aborts the merge and flags the ticket for review. |

Imported projects use a flat Java 17 layout and static integer methods for regression examples. A proposal can change one unique snippet in one production file. Test and compiler feedback can trigger two retries. See the [run instructions](README.md#try-a-different-java-project).

## Third milestone — dynamic teams, A2A and live monitoring

**Implemented locally.** The manager infers ticket intent, uses test results to assign specialists and requests a read-only review for model edits, sensitive tickets or retries. Every decision and exchange is recorded in a live run report. A conflicting request can stop for clarification.

The manager discovers local specialists through A2A agent cards and exchanges synchronous JSON-RPC messages. The [dashboard](README.md#run-dashboard) displays run history, status, agent assignments, messages, checks, branches, conflicts, usage and patches. It can submit offline tickets for the bundled examples.

## Next milestones

1. **Broader projects and isolation.** Evaluate live model repairs on unseen projects. Extend isolation to whole agent processes and support package layouts, dependencies, richer tests and multi-file changes.
2. **Coordination.** Extend local A2A exchanges to independently deployed services. Add resumable tasks, reassignment after worker failure and a way to answer clarification requests.
3. **Resilience.** Extend the conflict, regression, model failure and held-out rejection tests to parallel tickets, dependency changes, flaky tests and ambiguous requests. Preserve the last passing revision and record what needs human review.
4. **Deployment.** Package the dashboard, agent services and CI runner with Docker Compose. Add authentication before exposing the dashboard beyond loopback.
5. **Evaluation.** Run a single coding agent, a fixed team and a dynamically selected team on identical snapshots and unseen tickets with comparable token budgets. Measure solve rate, public and held-out pass rates, regressions, retries, time, tokens or cost, and human intervention. Report the offline search separately.
