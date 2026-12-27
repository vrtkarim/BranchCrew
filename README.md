# BranchCrew

BranchCrew is a planned team of AI agents that takes a software ticket, works on a real Git repository, and delivers a tested change. The central question is whether choosing specialists for each ticket improves results over a single coding agent or a fixed team.

**Status** — Planning. The [original project brief](projectaiagents.pdf) defines the requirements. Implementation has not started.

## How a ticket moves through BranchCrew

| Agent | Responsibility |
| --- | --- |
| Manager | Analyze the issue, choose the specialists it needs, and reassign work if an agent fails. |
| Developer | Reproduce the problem, inspect the code, and commit a focused change. |
| Testing | Write regression tests, run them, and report failures with enough detail to reproduce them. |
| Integration | Detect conflicts, merge compatible branches, and run the full suite in CI. Send failures back for fixes before final validation. |

Agents will coordinate through the Agent2Agent (A2A) protocol. Each agent that changes files will use an isolated environment and a separate Git branch. For example, a bug fix on `issue-42/developer` and its regression test on `issue-42/tests` can be checked together before integration.

## Milestones

- [ ] Take one unseen bug report from reproduction to a validated fix on a real repository.
- [ ] Exercise recovery with overlapping tickets, incompatible patches, regressions, dependency changes, flaky tests, ambiguous requests, agent failures, and hidden test failures.
- [ ] Deploy the system with a dashboard showing the ticket, selected agents and their states, branches, test results, errors, conflicts, token usage, and final outcome.
- [ ] Compare the three configurations on the same tickets under comparable compute or token budgets.

## Evaluation

Run each ticket with **one coding agent**, **a fixed team**, and **a team selected for that ticket**. Record the share of tickets solved, public and hidden test pass rates, regressions, retries, elapsed time, token usage or estimated cost, and how often a person had to intervene.
