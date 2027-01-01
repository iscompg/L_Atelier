# Permissions, restaurant registration and onboarding

Phase 9.4. The server enforces everything here, on every request. The frontend and the Streamlit dashboard only hide what the server would refuse.

## Who is who

| Kind of account | How it is made | What it may do |
|---|---|---|
| **Platform administrator** | `python -m app.platform create-admin`, typed at the server's console by someone with the migration (owner) database role. Always a new, dedicated account: an existing username is refused, so nobody is promoted. | Register restaurants, give each its first owner (an existing account, or an invitation), decide restaurant requests, read the administration log. **No** restaurant records: orders, menu, stock, staff, sales, documents, AI and the rest return 403, and an administrator cannot select a restaurant. |
| **Owner** | Assigned by a platform administrator, by an approved request, or the bootstrap owner of restaurant 1. | Everything in their own restaurant(s); invite managers and staff; give or remove access; complete the restaurant's details; ask for another restaurant (waits for approval). |
| **Manager** | Invited by the owner, or given access by user number. | All operations, reports, planning, AI and reviews in that restaurant. Not access for others. |
| **Kitchen staff** | As above. | Orders (read), Kitchen (start and complete tickets), Inventory, Restaurant Documents, Saved Preferences, own account. |
| **Service staff** | As above. | Orders (take and cancel with a reason), Restaurant Documents, Saved Preferences, own account. |
| **No restaurant** | An account that has not joined one. | Own account, and asking for a restaurant. Every restaurant endpoint returns 403. |

Being a platform administrator is a separate fact (`platform_admins` table), not a restaurant role, so it never mixes with the per-restaurant roles and gives nothing inside a restaurant. Someone who is both, for instance for a demonstration, signs in to the restaurant with their restaurant role and sees the console as an extra page.

### What stops escalation

- `POST /auth/register` is off unless `ALLOW_REGISTRATION=true`, which is now the default `false`. Even when open, a new account has no restaurant.
- `POST /restaurants` no longer creates a restaurant. It records a **request** (202) that a platform administrator approves or rejects; one pending request per account.
- Owners can invite or grant only `manager`, `kitchen_staff` or `service_staff` (anything else is 422). Owner invitations come only from a platform administrator.
- No endpoint writes `platform_admins`. In production the application database role cannot insert, change or delete rows there, and cannot change or delete the administration log (`deploy/postgres/roles.sql`, checked by `deploy/postgres/check_roles.py`).
- Invitation tokens are 32 random bytes, stored only as a SHA-256 digest, single use, valid 7 days, and can be withdrawn. Accepting one for an existing username requires that account's current password.
- Every administration action is written to `platform_audit`, including **refused** attempts (`refused_<action>`) by accounts that are not administrators.

### Tenant isolation

Restaurant tables sit behind views filtered by the session's selected restaurant, and a session can select only a restaurant the account is a member of. Migration 0011 (Phase 10A.4, live since 2026-12-23) adds row-level security on all 29 restaurant tables. With no restaurant selected nothing is visible, and the application role can no longer read the base tables. It does not protect against someone holding the application role's password; see [security.md](security.md). The new tables (`platform_admins`, `invitations`, `restaurant_requests`, `platform_audit`) are platform-level and read only by the platform endpoints.

## Role matrix

Expected behaviour; the browser checks (`frontend/e2e/browser.mjs`, 9.4 checks) record the actual result for each row in `role-matrix.json`.

| Action | Admin | Owner | Manager | Kitchen | Service | No restaurant |
|---|---|---|---|---|---|---|
| Platform Administration page, `/platform/*` | yes | 403 | 403 | 403 | 403 | 403 |
| Register a restaurant / invite its owner | yes | 403 | 403 | 403 | 403 | 403 |
| Ask for a restaurant (`POST /restaurants`) | n/a | 202, waits | 202 (page hidden) | 202 (page hidden) | 202 (page hidden) | 202, waits |
| Restaurant records (orders, menu, stock, reports) | 403 | own restaurant | own restaurant | kitchen pages | orders | 403 |
| Select another restaurant | 403 | only own | only own | only own | only own | 403 |
| Invite staff (`/auth/invitations`) | 403 | manager, kitchen, service | 403 | 403 | 403 | 403 |
| Invite an owner | yes (console) | 422 | 403 | 403 | 403 | 403 |
| Restaurant details (`PUT /setup/profile`) | 403 | yes | 403 | 403 | 403 | 403 |
| Readiness (`GET /setup/readiness`) | 403 | yes | yes | 403 | 403 | 403 |
| Alerts & Approvals | 403 | yes | yes | 403 | 403 | 403 |
| Mark a team member here or away (`PATCH /staff/{id}`) | 403 | yes | yes | 403 | 403 | 403 |

## Onboarding a restaurant

1. **The administrator registers it** (Settings → Platform Administration → Register a restaurant): name, location, cuisine, hours and the owner. For a new owner, give a username: the console shows an activation link **once** (only its digest is kept). Send it privately.
2. **The owner opens the link** (`/#/activate?token=…`), sees the restaurant and role, chooses a password (12+ characters) and is signed in. An owner who already has an account enters its current password instead.
3. **The owner completes the details and brings in data** under Settings → Restaurant Data. *Getting started* lists what is required (details, kitchen stations, menu, stock, recipes, team) and optional (tables, suppliers, sales history), each with a count and a plain-language hint. Imports use the existing validation: map columns, *Validate and preview*, read the errors or the preview, then *Save import*. Nothing is saved before that.
4. **The owner invites the team** under Settings → Account & Access → *Invite someone new*. Each person gets their own link and role.
5. **Readiness** shows *Ready to run* when every required item is in place.

No demonstration or invented records are added to a registered restaurant; it starts empty.

The Streamlit dashboard follows the same rules: *Request a Restaurant* sends a request, and the registration form only appears when registration is open.

## Migration

`migrations/versions/0010_platform.py` adds the four tables. It is forward only, and has been applied to the live and demonstration databases. On another database, apply it with the migration role (`alembic upgrade head`) after approval, then re-apply `deploy/postgres/roles.sql` so the application role loses write access to `platform_admins` and the log.

Upgrading changes behaviour for existing accounts: nobody becomes an administrator; existing owners and memberships are kept; registration is closed unless `ALLOW_REGISTRATION=true` is set.
