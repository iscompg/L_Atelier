# Navigation and everyday names

Phase 9.4 groups the React frontend's pages into twelve sections and names features in plain words. Only the words people see changed. Route ids (`#/twin`), API paths, code, tests and the technical documents keep the original terms, so the table below maps one to the other.

## Sections

A section with one page is a single link; the others list their pages under the section's name. Pages a role may not use are not shown, and the API refuses them anyway (see [permissions.md](permissions.md)).

| Section | Page (route) | Owner | Manager | Kitchen | Service | Admin only |
|---|---|---|---|---|---|---|
| Overview | Overview (`overview`) | ✓ | ✓ | | | |
| Orders | Orders (`orders`) | ✓ | ✓ | ✓ | ✓ | |
| Kitchen | Kitchen (`kitchen`) | ✓ | ✓ | ✓ | | |
| Inventory | Inventory (`inventory`) | ✓ | ✓ | ✓ | | |
| Menu | Menu (`menu`) | ✓ | ✓ | | | |
| Team | Team (`staff`) | ✓ | ✓ | | | |
| Reports | Sales (`sales`), Expected Sales (`forecasting`) | ✓ | ✓ | | | |
| Ask L'Atelier | Ask L'Atelier (`assistant`) | ✓ | ✓ | | | |
| Smart Planning | Smart Planning (`agents`), Try a Scenario (`what-if`), Restaurant Simulator (`twin`), Kitchen Order Planning (`scheduling`, includes Review Past Operations) | ✓ | ✓ | | | |
| Data & Documents | Restaurant Data (`setup`), Restaurant Documents (`knowledge`), Saved Preferences (`memory`) | ✓ | ✓ | documents, preferences | documents, preferences | |
| Alerts & Approvals | Alerts & Approvals (`operations`): Smart Alerts and Review and Approve | ✓ | ✓ | | | |
| Settings | Account & Access (`account`), Request a Restaurant (`new-restaurant`), Platform Administration (`platform`) | account, request | account | account | account | console |

Start pages: owners and managers → Overview; kitchen staff → Kitchen; service staff → Orders; platform administrators → Platform Administration; an account with no restaurant → Request a Restaurant. The activation page (`#/activate?token=…`) works signed in or out.

## Everyday name ↔ technical name

| People see | Technical name (code, API, technical docs) |
|---|---|
| Ask L'Atelier | Conversational manager, AI Manager (`/agents/assistant`) |
| Smart Planning | Multi-agent collaboration, agent workspace (`/agents/*`, `/agents/collaborate`) |
| Restaurant Documents | RAG knowledge base (`/knowledge`) |
| Saved Preferences | Persistent (agent) memory (`/memory`) |
| Restaurant Simulator | Digital twin (`/simulation/*`) |
| Try a Scenario | What-if analysis (`/what-if/analyse`) |
| Expected Sales | Demand forecasting (`/forecasts/*`) |
| Review Past Operations | Historical replay (`/data/replay`) |
| Smart Alerts | Proactive monitoring (`/monitor`) |
| How we found your answer | Agent execution trace (`agent_trace`, participants) |
| Review and Approve | Human-in-the-loop review (`/monitor/proposals/{id}/review`) |
| Restaurant Data | Setup & data (`/setup/*`, `/data/quality`) |
| Kitchen Order Planning | Intelligent scheduling |

## Answers from Ask L'Atelier

Each answer is laid out summary first:

1. **What is happening**: the answer itself.
2. **What you could do**: recommendations, each pointing to its evidence, marked as suggestions. Nothing is carried out; decisions are recorded under Review and Approve.
3. **How sure this is**: a partial or missing answer, figures that are expected sales or simulated, what is not in the records, and stated limitations.
4. **Sources and evidence** (with document citations) and **Figures behind the answer**, collapsed.
5. **How we found your answer (advanced)**, collapsed: agents and their status, tools (reports read), timings, conflicts, corrections, checks, whether rules or the local model read the question, model calls and the recorded execution steps.

Alerts & Approvals uses the same words: a suggestion's recorded steps sit under *How we found this (advanced)*.

The Streamlit dashboard keeps its Phase 8 page names.
