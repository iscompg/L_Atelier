# Acceptance checks for the local live and demonstration instances (Phase 10A.7)

Automated checks were run by the development assistant; manual checks need a person at the browser. A manual check is marked
passed only when the person who did it reports the result. Record the date, the person and what was seen.

Live: http://127.0.0.1:4173 (API 127.0.0.1:8000). Demonstration: http://127.0.0.1:5174 (API 127.0.0.1:8020).
Use a private browser window per account, so sessions do not mix.

Sign in with your own account and never send anyone your password. The menu on the left lists the only pages your role may use. Pasting the address of any other page opens your start page instead.

## Status, 2026-12-25

`v0.13.0` was published on 2026-12-25 from commit `5946664`, and both sites run it. It differs from `e32d102`, the version most checks below were done on, only in the version number and documents. The checks marked pending were still open at the release, so manual acceptance is **not complete**.

"Browser run passed" means the development assistant did the section's steps in Chrome, by script, on the demonstration site (2026-12-24, details in [phases.md](phases.md), Phase 10A.8). It does not replace a person's check, which stays pending until someone reports it.

| Check | Instance | Status | Person, date, result |
|---|---|---|---|
| Administrator | live | **passed**, reported by the project owner (Phase 10A.5.1) | |
| A. Owner of restaurants 1 and 2 (one account: do steps 2 to 5 for each restaurant) | live | **passed** | Tester's name not given, 2026-12-24: all steps as expected for both restaurants, including Back after a second page load in the tab (version `e32d102`) |
| A. Owner of restaurant 3 | live | **pending**, not performed | The owner account's password is unavailable, and no live credential was reset. Required before any external client is onboarded |
| A. Owner (`demo_owner_a`) | demo | browser run passed; person **passed** | Tester's name not given, 2026-12-25: as expected (version `e32d102`) |
| A. Owner (`demo_owner_b`) | demo | browser run passed; person **pending** | |
| B. Managers (`demo_manager_a`, `demo_manager_b`) | demo | browser run passed; person **pending** | |
| C. Kitchen staff (`demo_kitchen_a`) | demo | browser run passed; person **pending** | |
| D. Waiter (`demo_waiter_a`) | demo | browser run passed; person **pending** | |
| E. Outsider (`demo_outsider`) | demo | browser run passed; person **pending** | |
| F. Administrator (`demo_admin`) | demo | browser run passed; person **pending** | |
| Role and tenant rules through the API | demo | passed automatically, 72 of 72 (Phase 10A.7) | |
| Restricted roles and row-level security | live | passed automatically, 36 of 36 (Phase 10A.7) | |

Live has only an administrator and two owners (one owns restaurants 1 and 2, the other restaurant 3), so sections B to E can be checked only on the demonstration site. A demonstration result is never a live result.

Steps marked **(demo only)** change records. Do not do them on the live site.

## A. Owners (live, then demonstration)

1. Sign in. Expected: **Overview** opens, with your restaurant's name at the top.
2. Open the **Restaurant** list at the top of the menu. Expected: only restaurants you belong to.
3. Open **Orders**, **Inventory** and **Menu**. Expected: only your restaurant's records. On live, they match what you had before the upgrade.
4. Open **Team**, **Sales** and **Alerts & Approvals**. Expected: each opens without an error.
5. In **Ask L'Atelier**, ask "What stock is running low?". Expected: an answer about your restaurant only.
6. Open **Account & Access**. Expected: your team's access and *Invite someone new* are shown. Change nothing.
7. Check the menu. Expected: **Request a Restaurant** is there; **Platform Administration** is not.
8. Sign out, then press the browser's Back button. Expected: the sign-in page, with none of your data. If the site was loaded more than once in that tab, versions before the 2026-12-24 correction can show the last page again: report the version if you see it.

## B. Managers (demonstration)

1. Sign in. Expected: **Overview** opens for your restaurant (Demo Bistro A or Demo Cafe B).
2. Do steps 2 to 5 of section A. Expected: the same results, with nothing from the other demonstration restaurant.
3. Open **Account & Access**. Expected: you cannot invite people or change anyone's access.
4. Check the menu. Expected: neither **Request a Restaurant** nor **Platform Administration** is there.
5. Sign out and press Back, as in step 8 of section A.

## C. Kitchen staff (demonstration)

1. Sign in. Expected: **Kitchen** opens for Demo Bistro A.
2. Check the menu. Expected: only **Orders**, **Kitchen**, **Inventory**, **Restaurant Documents**, **Saved Preferences** and **Account & Access**.
3. Open **Orders**. Expected: the orders are listed, with no way to place or cancel one.
4. **(demo only)** If an order is pending, choose **Start**, then **Complete**. Expected: its status changes each time. If there is none, do section D step 3 first.
5. Change the end of the address to `#/overview`. Expected: **Kitchen** opens instead.
6. Sign out and press Back, as in step 8 of section A.

## D. Waiters (demonstration)

1. Sign in. Expected: **Orders** opens for Demo Bistro A.
2. Check the menu. Expected: only **Orders**, **Restaurant Documents**, **Saved Preferences** and **Account & Access**.
3. **(demo only)** Place an order for one dish. Expected: it appears as pending, without **Start** or **Complete**.
4. **(demo only)** Place a second order, choose **Cancel…**, pick a reason and confirm. Expected: it becomes cancelled. Leave the first order for the kitchen check.
5. Change the end of the address to `#/inventory`. Expected: **Orders** opens instead.
6. Sign out and press Back, as in step 8 of section A.

## E. Outsiders: an account with no restaurant (demonstration)

1. Before signing in, open http://127.0.0.1:5174/#/orders. Expected: the sign-in page, with no restaurant data and no way to create an account.
2. Sign in. Expected: **Request a Restaurant** opens and the profile says "No restaurant".
3. Check the menu. Expected: only **Request a Restaurant** and **Account & Access**, with no **Restaurant** list.
4. Change the end of the address to `#/orders`, then `#/platform`. Expected: **Request a Restaurant** opens both times. Do not send a request.
5. Sign out and press Back, as in step 8 of section A.

## F. Administrator (demonstration)

1. Sign in. Expected: **Platform Administration** opens, with the restaurant list and the administration log.
2. Check the menu. Expected: only **Platform Administration** and **Account & Access**. Register nothing.
3. Sign out and press Back, as in step 8 of section A.

## G. Phases 10B.0 to 10B.0.2 on their preview (not live, not the demonstration)

Preview: http://127.0.0.1:5190, with invented data and its own accounts. Sections A to F stay as they are and still apply to the live and demonstration sites.

| Check | Status |
|---|---|
| Browser suite: six roles, both themes, 360 to 1920 px | passed automatically, 2026-12-25 (10B.0.1) and 2026-12-31 (10B.0.2) |
| Owner: ask three questions of your own. Are the answers right and clear? | person **pending** |
| Owner or manager: make a plan for tonight, and try "Fewer customers than usual" with no new orders | person **pending** |
| Kitchen, on a tablet or phone: start and complete an order | person **pending** |
| Waiter, on a phone: take an order and cancel it | person **pending** |
| Owner: compare the amounts to order on Inventory, in Smart Planning ("Manage low stock") and in the answer to "What should I reorder?". Are they the same? | person **pending** (automatic: passed) |
| Owner: add a small file under Restaurant Data | person **pending** |

## H. Phase 10B.1 on its preview (not live, not the demonstration)

Preview: http://127.0.0.1:5191, with invented data and the accounts of the 5190 preview. None of these checks has been done by a person yet.

| Check | Status |
|---|---|
| Browser suite: six roles, both themes, 360 to 1920 px | passed automatically, 2027-01-01 |
| Owner: download the filled example for Menu, change a price to a word, and add it. Is it clear what to correct? | person **pending** |
| Owner: "How many orders can we handle?" Does the answer fit your experience of a busy evening? | person **pending** |
| Owner or manager: make a plan for tonight. Are the steps under "Do now" really the urgent ones? | person **pending** |
| Manager: mark someone away and back. Do Overview and Alerts follow? | person **pending** |
| Kitchen, on a tablet: work one service with your own station chosen | person **pending** |
| Waiter, on a phone: notice a finished order without asking the kitchen | person **pending** |
| A Hindi speaker: ask ten questions of your own. Is the line "Understood as" right? | person **pending** |
| Screen reader (NVDA or VoiceOver): add a file, and run the capacity check | person **pending** |

## Reporting

For each account, send: the site (live or demonstration), the account's role and restaurant, the date, "as expected" or what differed at which step, and a screenshot of any problem. Leave out passwords.
