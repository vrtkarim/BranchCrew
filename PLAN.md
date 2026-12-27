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

The first repair space is deliberately narrow. The model can select data and comparison changes, never shell commands or arbitrary executable code. Local Git worktrees separate edits but share the host. Use only the trusted example until sandboxing is in place.

## Next milestones

1. **Unseen tickets and isolation.** Run each code-changing agent in a disposable container with limited resources, no credentials and restricted networking. Then accept general patches, new repositories and issue types. Add a second ticket that requires a different set of specialists.
2. **Coordination.** Expose roles through A2A. Route Git, build and log operations through narrowly scoped tools. Persist task state and support bounded retries, reassignment and requests for clarification.
3. **Resilience.** Exercise conflicting branches, parallel tickets, regressions, dependency changes, flaky tests, ambiguous tickets, failed agents and held-out test failures. Preserve the last passing revision and record what needs human review.
4. **Deployment.** Package the services and CI runner with Docker Compose. Show the current ticket, agent state, branches, tests, conflicts, errors, usage and outcome on a live dashboard.
5. **Evaluation.** Run a single coding agent, a fixed team and a dynamically selected team on identical snapshots and unseen tickets with comparable token budgets. Measure solve rate, public and held-out pass rates, regressions, retries, time, tokens or cost, and human intervention. Report the offline search separately.
