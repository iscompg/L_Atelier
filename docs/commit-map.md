# Commit map

On 2026-12-13, before first publication, the history was rewritten to remove automated co-author trailers and
`data/raw/indian_food.csv`, whose licence does not allow redistribution. Code, authors, dates and order did not change.

Recorded evaluation summaries name the commit they measured by its **original** hash. Those files are kept as they were.
Use this table to find the published commit.

| Original | Published | Subject |
|---|---|---|
| `2933d63` | `da1d768` | Complete Phase 1A PostgreSQL integration |
| `04375f9` | `8072fcb` | Complete Phase 1B synthetic restaurant operations |
| `ed6e4cb` | `37d6b41` | Complete Phase 1C restaurant analytics APIs |
| `10380c3` | `ae26fe3` | Complete Phase 1 restaurant operations platform |
| `3d77238` | `2fc0dec` | Complete Phase 2B structured AI responses |
| `fceb8cd` | `7323411` | Complete Phase 2C LLM evaluation baseline |
| `4b7bc6e` | `531d916` | Complete Phase 2D multi-restaurant architecture |
| `d5894e8` | `1f5f07a` | Complete Phase 2E authentication and login fixes |
| `634d2ba` | `bcf38a9` | Complete Phase 2F restaurant onboarding |
| `aafc256` | `994c05b` | Complete Phase 3A tool calling baseline |
| `41bf2e2` | `538ab4c` | Complete Phase 3A.1 tool reliability |
| `6963e67` | `be4d982` | Complete Phase 3B restaurant RAG |
| `eb9407b` | `7e1d0cd` | Complete Phase 4A LangGraph agent baseline |
| `76ef530` | `07d31b4` | Complete Phase 4A.1 adaptive agent routing |
| `e53bea2` | `6189c1f` | Complete Phase 4B persistent agent memory |
| `44cd369` | `7df8b5a` | Complete Phase 4C proactive monitoring and human approval |
| `976a524` | `62bf36a` | Phase 5A: specialist agents (pre-audit checkpoint) |
| `3891a54` | `f45fe1d` | Document OLLAMA_NUM_PARALLEL=1 as the source of model-call serialisation |
| `890aeb2` | `b73d0a4` | Monitor: missing specialist reports still produce proposals; only errors fail |
| `669c153` | `507a027` | Evaluation: pin the demand oracle facts with their own SHA-256 |
| `b2673a2` | `fca056a` | Evaluation: record commit, dirty tree and cases SHA-256 in summaries |
| `292c5cb` | `066e64f` | Evaluation: correct the dem-08 to dem-10 comment; they are not held out |
| `0d01f7d` | `f75f164` | Evaluation: frozen held-out cases (sha256 7c205e2a) with --cases, --label and alternating order |
| `636a95e` | `fc0b84e` | Specialists: additive per-node and model-call timings in the specialist trace |
| `2632c7f` | `3e6bac9` | Evaluation: latency diagnosis for specialist vs general agent |
| `cf177fe` | `55f4e7e` | Evaluation: record Ollama token counts and durations in latency diagnosis |
| `e902396` | `913d3f9` | Phase 5A: held-out results, latency diagnosis, README |
| `d69ec75` | `6816d8d` | Write filter: refuse clear, dismiss, acknowledge and similar alert verbs before planning |
| `9c8b7ab` | `79b22be` | Specialists: return missing for questions that match only another department |
| `a9d760b` | `f422567` | Specialists: ignore unknown null tool arguments instead of retrying with a structured call |
| `0f9374f` | `52bdf4d` | Evaluation: one recorded warm-up request before timing in the Phase 5A runners |
| `6e16e71` | `98e01be` | Tools: resolve entity filters against the restaurant's own records |
| `159701c` | `668cca7` | Write filter: allow read-only questions such as 'What do I need to reorder?' |
| `c77e2cd` | `32fc1e7` | Specialists, monitor: reserve deadline for the fallback when Ollama stalls |
| `a5cb7e2` | `c9b907c` | Add development handoff |
| `9f531df` | `e489605` | Evaluation: freeze 20 unseen specialist cases before any run |
| `1d3f1d4` | `db518c0` | Evaluation: record Phase 5A.1 results and update README and handoff |
| `b590ff4` | `ca2cc80` | Phase 5B: Manager Agent delegates to the department agents |
| `472a58f` | `40f6291` | Evaluation: freeze 24 unseen multi-department scenarios before any run |
| `ac1c44b` | `bf818f4` | Evaluation: record Phase 5B comparison and update README and handoff |
| `6bde0ba` | `e044ccd` | Phase 5B.1: grade manager clauses on evidence, add order status to the Kitchen Agent |
| `dfc1019` | `ac152ad` | Evaluation: freeze 24 scenarios drafted by a writer blind to the routing rules |
| `8d492b3` | `252ba29` | Kitchen Agent: select the orders report by rule instead of offering it to the model |
| `625f416` | `0f99906` | Evaluation: record Phase 5B.1 results and update README and handoff |
| `1317c5d` | `e3db4fe` | Phase 5B.2: precise write refusals, stricter completion, every sales period, order volume |
| `7bed507` | `f052e3e` | Evaluation: record Phase 5B.2 regression runs and update README and handoff |
| `e126c28` | `29b69e8` | Phase 5C: agent collaboration, conflict resolution and reviewed plans |
| `cbf284b` | `93330a9` | Evaluation: freeze Phase 5C and 5D scenarios and add their runners |
| `33d88b6` | `986bab8` | Evaluation: record the Phase 5C comparison |
| `0a42da4` | `885ff6d` | Evaluation: record the Phase 5D planning comparison |
| `ac21ec8` | `6ad54a0` | Evaluation: record the Phase 5D architecture comparison |
| `959f73e` | `8d83875` | Refuse buy, hire, pretend and send-home commands found by the Phase 5D run |
| `e4c0e60` | `496bf96` | Docs: Phase 5C and 5D behaviour, results, limitations and handoff |
| `2faf001` | `ec998a3` | Docs: record the Phase 5 merge in the handoff |
