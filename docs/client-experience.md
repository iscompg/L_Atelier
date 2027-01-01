# What each part of L'Atelier is for

For people who run a restaurant with L'Atelier, and for anyone changing it. Every page has to answer a question that somebody in a restaurant really has. Phase 10B.0 rebuilt the pages around those questions.

L'Atelier never orders stock, starts a dish, changes a shift or accepts a suggestion by itself. A person does.

## Pages

| Page | Who | The question it answers | Look here when | What you decide |
|---|---|---|---|---|
| Overview | Owner, manager | What needs my attention, and how is today going? | You start the day, or come back to the screen | What to deal with first. Each point links to the page where you deal with it |
| Alerts & Approvals | Owner, manager | What did L'Atelier notice, and do I agree? | A number is waiting on the Overview | Approve or reject. Set the smallest team you can work with |
| Ask L'Atelier | Owner, manager | Anything, in your own words | You want an answer without looking for the page | Whatever you asked about |
| Orders | Everyone | What was ordered, and what is still open? | A guest orders, or asks where the food is | Take or cancel an order. See what the kitchen has just finished |
| Kitchen | Owner, manager, kitchen | What do we cook next, and what is stuck? | During service | Start or complete an order, for the whole kitchen or one station |
| Inventory | Owner, manager, kitchen | What is running out? | Before ordering, and when a delivery arrives | Reorder with a shopping list by supplier; record a delivery or waste |
| Menu | Owner, manager | What do we sell, and what goes into it? | A dish, recipe or supplier is unclear | What to correct in the records |
| Team | Owner, manager | Who can work now, and is it enough? | Before service, or when someone is missing | Whom to call in. Mark who is here or away |
| Sales | Owner, manager | What sold, and is it going up or down? | Weekly or monthly review | Menu, prices, opening times |
| Expected Sales | Owner, manager | How much will we probably sell? | Before buying and preparing | How much to buy and prepare |
| Smart Planning | Owner, manager | What should I do to reach this goal? | Before a service or a weekend, or when something goes wrong | Which steps to take, and in what order |
| Try a Scenario | Owner, manager | What if one thing changes? | A quiet or busy evening, a late supplier, a missing person | Whether to prepare for it |
| Restaurant Simulator | Owner, manager | Can we handle the orders we expect? | Before a larger service | How many orders an hour are possible; more room, stock or people, and where |
| Kitchen Order Planning | Owner, manager | In which order should the kitchen cook? | Orders wait although stations are free | Keep the current way or try another |
| Restaurant Data | Owner, manager | What is still missing before we can start? | Setting up, or adding past sales | Which file to add next |
| Restaurant Documents | Everyone | Where is that written down? | A checklist or house rule is needed | How to do the task |
| Saved Preferences | Everyone | What should L'Atelier remember about how we work? | You repeat the same wish | What it may take into account, after a manager approves |
| Account & Access | Everyone; access: owner | Who may use this restaurant? | Someone joins or leaves | Invite or remove |
| Platform Administration | Administrator | Which restaurants use L'Atelier, and who owns them? | A restaurant asks to join | Approve and invite its owner |

### Four planning pages, four questions

| You want | Page |
|---|---|
| A list of things to do for a goal | Smart Planning |
| The effect of one change, in words | Try a Scenario |
| A whole service, step by step, with several changes at once | Restaurant Simulator |
| The best order of cooking for the same orders | Kitchen Order Planning |

They use the same simulation and link to each other. A suggestion from any of them goes to Alerts & Approvals.

## How figures are labelled

| Label | Meaning |
|---|---|
| Recorded | Stored in the restaurant's records |
| Estimate | Calculated from past sales, shown with a range |
| Simulated | From a run on a copy of the records. New orders in it are assumed, never observed |
| Suggestion | L'Atelier's proposal. Nothing has been done |
| Demo data | Invented records of the demonstration restaurant |

- An unknown figure is called unknown. It is never shown as zero.
- **Completed** means that the kitchen finished the order. L'Atelier does not record whether it was served.
- "No new orders" means zero new orders. It is never replaced by the scenario's own number.
- The ordinary 10 orders an hour is an assumption, and the pages say so. Past sales are not linked to the menu, so they cannot supply it.

## When the team is below its minimum

An order starts only when the smallest team set under Alerts & Approvals is there. If a waiter is missing right now, a simulation of next Saturday would finish no orders, which says nothing about Saturday.

Questions that are not about staff therefore assume the minimum team, and the answer says so: "This assumes your minimum team is present: 3 waiters instead of the 2 available now." Questions about staff, and today's plan, always use the people who are really there.

## Everyday names for ways of working

| On the page | In the code | How it works |
|---|---|---|
| First come, first served | `fifo` | Strictly by arrival |
| Oldest order that can start now | `feasible_first` | An order that must wait does not hold up the others |
| Start as many orders as possible | `collaborative` | The largest group that fits together |
| Protect stock | `collaborative_protect_stock` | No ingredient falls below its reorder level |
| Re-plan after every order | `replanning` | Plans the whole queue again after each change |

The last one is a planner, not a trained model. The learned policies of Phase 7 did not beat simpler planning and are not used here.

## How Ask L'Atelier talks

1. **The situation first**, as a colleague would say it: what is wrong, what it means, what to do first. It is put together from the records by fixed rules, not written by the AI model, so every figure in it is a recorded one. Its first step is the first point of the list below it.
2. **The points** with figures, then what is not known.
3. **General advice.** "How do I keep my waiters motivated?" is not in any record. Owners and managers then get a short text from the local AI model under the label *General advice, written by AI*. The model gets the question only, no restaurant records. Text that states figures, prices, links or claims about the restaurant is not shown, and the page says so.
4. Food safety, allergies, law, tax and dismissal never go to the model for advice: a wrong answer there can hurt someone. Common wordings get a fixed, careful reply that says who or what to check instead ("If you are in doubt, don't serve it"). They are recognised by rules, so an unusual wording can still get an ordinary answer from the records.
5. "Explain that simply", "how are you?" and "I don't understand" get a fitting reply. It never claims to be a person.

Tried and dropped: letting the local 3B model reword the answers. It passed the checks only about a third of the time, and some versions were wrong ("order 2 kg of paneer" when 2 kg was left).

## Hindi and Hinglish (trial)

Ask in Devanagari ("पनीर कितना बचा है?") or in Latin letters ("paneer kitna bacha hai"). The reply starts in the same script. Above it stands how the question was understood, in English: **check that line first**. The details below are in English.

- "Kal" means both yesterday and tomorrow. If the sentence does not settle it, L'Atelier asks.
- Common questions about stock, orders, team, sales and the kitchen work. In the last test, 57 of 60 questions were understood on the first try (37 before Phase 10B.2). The questions were written by the same assistant as the rules, so expect less with your own wording ([details](phases.md#hindi-and-hinglish)).
- Follow-ups work too: "aur chicken?", "kyun?", "kitna mangwana chahiye?".

## Everyday questions: results

113 questions; no model was retrained. "Correct" means that the answer is about the right subject, contains what was asked for, and shows no raw dates or technical words.

| Question set | Before | First run of the new version | After corrections |
|---|---:|---:|---:|
| Development, 44 | 30 | 41 | 44 |
| Held-out, 33 | 17 | **25** | 33 |
| Second unseen set, 36 | 22 | **30** | 36 |

- Only the two bold figures measure questions the new version had not been adjusted to. The last column shows that nothing broke afterwards. It says nothing about new questions.
- Expect about four in five everyday questions to be answered well at the first attempt.
- The question sets were frozen before use, but the same AI assistant that wrote the program wrote them. Restaurant staff have not tested it yet.
- Wording is read by fixed rules first. Only wording that they do not recognise goes to the local model, which picks the subject. Figures always come from the records.
- Without the local model, everything works except the reading of unusual wording. The page says so.

- After the corrections of Phase 10B.0.1, all 113 questions still pass, and every figure in the answers is in the evidence. The sets are no longer unseen, so this shows only that nothing broke.
- The local model can need more than 8 seconds to start after a pause. An unusual question asked at that moment gets a question back; asking again works.

Files: `evaluations/client_10b0_*.json`, run with `evaluations/client_experience.py`.
