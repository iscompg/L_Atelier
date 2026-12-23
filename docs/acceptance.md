# Acceptance checks for the local live and demonstration instances (Phase 10A.7)

Automated checks were run by the development assistant; manual checks need a person at the browser. A manual check is marked
passed only when the person who did it reports the result. Record the date, the person and what was seen.

Live: http://127.0.0.1:4173 (API 127.0.0.1:8000). Demonstration: http://127.0.0.1:5174 (API 127.0.0.1:8020).
Use a private browser window per account, so sessions do not mix.

## Status, 2026-12-23

| Check | Instance | Status |
|---|---|---|
| Administrator sees all restaurants, the administration log works, operational pages stay hidden | live | **passed**, reported by the project owner after the 0011 upgrade (Phase 10A.5.1) |
| Each existing owner, steps 1 to 6 below | live | **pending** |
| Demonstration accounts, steps 7 to 10 below | demo | **pending** (manual); role rules passed automatically, 72 of 72 |
| Role and tenant rules through the API (owners, managers, kitchen staff, waiters, administrator) | demo | passed automatically, 72 of 72 (Phase 10A.7) |
| Restricted roles and row-level security on the database | live | passed automatically, 36 of 36 (Phase 10A.7) |

## Existing restaurant owners (live), one owner at a time

1. Sign in with your own username and password. Expected: your restaurant's dashboard; no other restaurant's name anywhere.
2. Open Orders, Inventory and Menu. Expected: only your restaurant's records, the same as before the upgrade.
3. Open the restaurant switcher, if shown. Expected: only restaurants you belong to.
4. Ask L'Atelier one question about your own stock. Expected: an answer about your restaurant only.
5. Settings → change nothing; sign out. Expected: back at the sign-in page; the browser Back button does not show your data.
6. Report: your username's restaurant, what you saw at each step, and anything unexpected. Do not send your password.

## Demonstration accounts (demo instance)

7. Owner and manager accounts: steps 1 to 5 above, on the demonstration site. Expected: only their own demonstration restaurant.
8. Kitchen staff account: Orders, Menu, Inventory and the kitchen views open; Tables, Settings and the team pages are not offered or say access is not allowed; changing an order's status works, creating records does not.
9. Waiter (service staff) account: Orders, Menu and Tables open; Inventory, analytics and Settings are not offered or say access is not allowed.
10. Administrator account: the restaurant list and administration log open; restaurant operations are not offered.

Report each account's result separately; a demonstration result is never a live result.
