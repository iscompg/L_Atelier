# Release readiness: `v0.14.0`

State on 2027-01-02. Nothing here has been released. Each merge, the update of the two sites and the tag need the owner's approval.

**Verdict: the software is ready, the acceptance is not. Do not release yet.** All automatic checks pass, but no manual check in sections G and H of [acceptance.md](acceptance.md) has passed. G1 was reviewed and needs a second look; the other 14 have not been done.

## What the release contains

Phases 10B.0 to 10B.3, everything since `v0.13.0` (`5946664`): clearer pages for each role, Ask L'Atelier in everyday words, planning by goals, scenarios, file import, a kitchen capacity check, and Hindi and Hinglish on trial. Details: [phases.md](phases.md).

No database migration (the schema stays at `0011`), no new or changed package, no retrained model.

## Evidence

| Area | State |
|---|---|
| Code | 10B.0 to 10B.2 are on `main` (`b3972da`, CI passed). 10B.3 is on branch `phase-10b2-product-quality` (CI passed on `4dd7b0d`), **not merged** |
| Backend and frontend tests, types, lint, build | pass in CI |
| Browser suite, throwaway data | passed: 82 checks, run locally on the code of 10B.3. Not part of CI |
| Everyday questions in English (67) | 67 correct, every figure in the evidence |
| Hindi question sets (41 / 30 / 25 / 60) | 41 / 30 / 24 / 60. The same author wrote the questions and the rules, so real use will score lower |
| Frontend packages (`npm audit`, runtime) | no known vulnerability on 2027-01-02 |
| Python packages | not scanned again. The last scan (2026-12-23) had one Pillow advisory without a fix |
| Live and demonstration sites | healthy on `v0.13.0` (`5946664`), unchanged |
| Backups, night of 2027-01-02 | both succeeded, and both test restores matched: 41 of 41 tables identical |

## Manual acceptance

| Checks | State | Needed before release |
|---|---|---|
| G1 | Reviewed on 2027-01-02, improvements requested. The corrections are accepted as implemented; the check itself is not passed | Yes: ask again |
| G2 to G6, H1 to H6, H9 | Pending | Yes. One person can do them with the preview accounts, in about 40 minutes |
| H7, a Hindi speaker | Pending | No, if Hindi stays labelled as a trial and the release notes say so |
| H8, a screen reader user | Pending | No, if the release notes say so |
| Owner of restaurant 3 (Phase 10A.8) | Still open from `v0.13.0` | No, if the release notes say so |

The third column is a recommendation. The owner decides.

## Unresolved limits, for the release notes

- No restaurant has used this version in real service. All results come from invented data.
- Hindi and Hinglish are experimental and not validated by a speaker.
- Shifts, bookings, expected guests, costs and expiry dates are not recorded. Answers say so instead of guessing. "Needed tonight" counts open orders only.
- Simulations and the capacity check have not been compared with a real service.
- Wording the fixed rules do not know needs the local language model. Without it, the assistant asks back.
- Automatic accessibility checks found nothing on the pages as they open; result screens were not scanned.
- Carried over from `v0.13.0`: one shared application credential, no second factor, no independent penetration test, backups unencrypted and only on this computer, and services that run only while the Windows account is signed in.
- This is a local release. It is not a public deployment.

The design work in the `design-toolkit` folder is kept separately and is not part of the release.

## Recommended procedure

1. Finish the required manual checks and correct real defects only.
2. Merge the 10B.3 pull request after CI passes.
3. On a branch from `main`, set 0.14.0 with step 1 of the `v0.13.0` procedure (Phase 10A.8 in [phases.md](phases.md)), update README, HANDOFF and roadmap, and merge once CI passes.
4. Check that both backups of the day succeeded (`D:\Backups\latelier-auto`), and record the row counts and contents of all 41 tables in both databases.
5. Update the demonstration folder first, with step 2 of that procedure. Open it, sign in, ask one question, and compare the tables. Then do the same for live.
6. Tag the merge commit `v0.14.0` and publish, with the limits above and every open check in the release notes.

**Rollback:** both folders go back to `5946664` with the same commands. No database step is needed, because the schema does not change.

**Stop** if CI fails, a backup is missing, a table differs after the update, or a site is not healthy within five minutes.
