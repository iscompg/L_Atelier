# L'Atelier development milestones

| Weeks | Member 1 | Member 2 | Integration outcome |
| --- | --- | --- | --- |
| 1–2 | Python tools, API contracts | Database, orders, tests | V0 local backend |
| 3–4 | LLM, prompts, structured reports | date-based analytics, frontend | V1 read-only AI assistant |
| 5–6 | RAG, tool calling | forecasting, chronological evaluation | V2 grounded assistant |
| 7–8 | inventory/demand agent workflows | inventory logic, capacity rules | V3 proactive agents |
| 9–10 | manager orchestration, approvals | constraint and API validation | V4 multi-agent system |
| 11–12 | candidate action proposals | simulation and alternative rollout | V5 what-if decisions |
| 13–14 | decision logging, agent evaluation | single-agent RL vs heuristics | V6 learned policy |
| 15–16 | interface and evaluation | integration, testing, deployment | V7 complete prototype |

Phase 10A, released on 2026-12-25 as `v0.13.0` (a local stable release; some manual checks are open, see [acceptance.md](acceptance.md)): row-level security in the database (migration 0011), restricted database roles, request limits, daily backups with restore tests, supervised local services, PostgreSQL on localhost only, and a correction for Back after signing out. It runs on one machine and is not deployed publicly. See [security.md](security.md) and [operations.md](operations.md).

Phases 9.5 and 9.5.1, released on 2026-12-23 as `v0.12.2`: shorter, plainer Ask L'Atelier answers with an answer length choice and View details, conversation follow-ups, priorities, suggested questions per restaurant, Stop and Try again, workflow tests, and three release corrections (other restaurants, refusals, where to add missing records).

Phase 10B.0 and its corrections, 10B.0.1, both merged into `main` on 2026-12-25 (not released or installed; proposed as `v0.14.0`): everyday questions, planning by goal, guided scenarios and simulator, and one design for every page. Before a release: the checks in section G of [acceptance.md](acceptance.md), and a trial with restaurant staff. See [client-experience.md](client-experience.md). Phase 10B.0.2 (look, movement, conversation) is on its own branch and waits for review.

Phase 10B.0.2 (look, movement, finder, spoken answers) was merged into `main` through pull request #17. Phase 10B.1 (everyday work: files, service pages, planning by urgency, capacity check, Hindi on trial) was merged through pull request #18 on 2027-01-01. Phase 10B.2 (product quality: clearer pages, direct answers, better Hindi, accessibility) was merged into `main` through pull request #19 on 2027-01-01 (`b3972da`). Phase 10B.3 (corrections from the first acceptance review) is on branch `phase-10b2-product-quality`, not merged. None of them is released. Before a release: sections G and H of [acceptance.md](acceptance.md), a Hindi speaker, and a trial with restaurant staff.

Phase 9.4, released on 2026-12-23 as `v0.12.1`: platform administrators, controlled restaurant registration and invitations, everyday page names, summary-first answers and a local demonstration instance. See [permissions.md](permissions.md) and [navigation.md](navigation.md).

Phase 9, released on 2026-12-22 as `v0.12.0` (with corrections 9.1 and the visual redesign 9.2):
- a React and TypeScript web app for every daily workflow, with sessions in secure cookies, role-aware pages and clear labels for recorded, forecast and simulated figures;
- least-privileged database roles, production start checks and a deployment layout with one HTTPS origin.

This completes V7's interface and deployment preparation, apart from an actual deployment. Streamlit stays as a fallback. See [frontend.md](frontend.md) and [deployment.md](deployment.md).

Phase 8, released on 2026-12-19 as `v0.11.0`: recording of real order times, deliveries and waste, imports, a data quality report, replay of past days, recovery and security measures, CI and a
pilot guide. It is the preparation for V7's deployment. The next step is a pilot in a real restaurant, not more modelling: real calibration and replay wait for its records.

Status on 2026-12-19: V6 has been built and evaluated, and is released as `v0.10.0`. A single Q-learning agent matched the strongest
existing heuristic and did not beat it, so no learned policy is in use. Phase 7B.1 then let an agent choose
individual orders. It beat the strongest simple rule but not a planner that needs no training, so it is not in use either. Phase 7C added replanning to the digital twin, what-if analysis and a new Intelligent Scheduling page,
after it kept its advantage over Collaborative with uncertain preparation times. It was checked in a real browser on 2026-12-19 and is part of `v0.10.0`. Multi-agent learning is not recommended: the records
give a second agent no decision or goal of its own. See [phases.md](phases.md).

Phase 6.1, also on 2026-12-14: the AI Manager was rebuilt to understand everyday questions, use only the agents needed and check that the
question was answered. It improves V4 and V5 and adds no new milestone. It was verified on 2026-12-15 and
released as `v0.9.1`.

Status on 2026-12-14: V5 is complete (release `v0.9.0`): forecasting (6A, planned for V2), simulation (6B) and
what-if decisions (6C). Not started: reinforcement learning and deployment. The entry below is the earlier status.

Status on 2026-12-13: V4 is complete (manager orchestration, agent collaboration, conflict checks and human approval;
Phases 5A to 5D). The candidate action proposals planned for V5 are also in place. Not started: forecasting (planned for
V2), simulation, reinforcement learning and deployment. Evaluation by independent people is still pending.

MARL is a stretch goal after a validated simulator and single-agent RL. No real-world effectiveness claim without real-world calibration and evaluation.
