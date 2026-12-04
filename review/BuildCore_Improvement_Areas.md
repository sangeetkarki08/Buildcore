# BuildCore – Major Improvement Areas

**Basis:** survey of all 14 modules (about 200 screens) on the buildcore-git-main preview, 4 December 2026, plus hands-on entry of the Daraundi Lot-1 contract (BOQ, contract, machines, materials, trades). Screens with no data were read, not exercised, so items marked *(not tested)* are observations of what is absent from the menus, not proven gaps.

**Updated 4 December 2026 against the code.** Each area now has a **Status** line, checked against `main` (commit `0cc0c7a`, web 2.61.0) and the open branches. Where the survey said something was missing but the code has it, the status says so. Those features may still be hard to find on screen, which is itself a finding for area 4.

Bug-level items are in `BuildCore_Correction_Note.md`. This note is about direction.

### Status at a glance

| Area | Status |
|---|---|
| 1 Calculation engine | **Partly done.** Empty-project cases fixed on `main`; still not one engine |
| 2 Contract terms | **Partly exists.** LD rate/cap and price adjustment by index are in the code; not linked to the contract form |
| 3 Guided setup | Open. AI assistant work is on an unmerged branch |
| 4 Navigation | **Partly done.** Control room no longer says "Good" for empty projects |
| 5 Speed | **Reverted.** Work exists on a branch; taken off `main` after HTTP 500 in production |
| 6 Hydropower and tunnel | **Partly exists.** A hydropower DPR template with a tunnel faces table is in the code |
| 7 Data integrity | Open |
| 8 Field use | Open |
| 9 Trust and control | **Partly done.** Two-step sign-in is on `main`; backups still open |

---

## 1. One calculation engine for cost, forecast and profit  *(highest value)*

**Seen:** four screens gave four different answers for the same empty project – forecast cost 1.59 Cr and a loss (Project cost & exposure), cost 0 and margin 100% (CVR), margin 100 per component (BOQ control), "needs cost estimates" (Dashboard, Cost & earned value).

**Status – partly done (`b4c1ef9`, on `main`).** The cause was found: the 2.61 complete forecast adds a defects provision (1%) and demobilisation (0.5%) of contract value, while revenue with no cost estimate is left out, so an uncosted project showed a loss of exactly 1.5%. A web-layer fix (`engine/web/webpatch.py`) now applies when a project has nothing costed or booked:
- project EVM: EAC, ETC, forecast profit and margin show "not available" with a note;
- CVR total and BOQ by component no longer show a 100% margin;
- dashboard: no loss alert without a margin, never "None%".

This closes correction-note items P1-1 to P1-3 only. Two limits remain:
- the fix is a patch on top of the engine, not a single calculation, so the screens can disagree again once a project is partly costed;
- the desktop engine still has the original behaviour.

**Still to do:**
- Compute EV, AC, EAC, ETC, margin in one server function; every screen reads it.
- Return "not available" with the reason when an input is missing, in all cases, not only the empty project; never a default number.
- Put a "How is this worked out?" link on every figure showing inputs and formula.
- Add automated tests with fixed data sets (empty project, budget only, cost only, complete). The fix was checked with 9 local checks; these are not yet in `tests/`.
- Move the fix into the engine so desktop and web agree.

## 2. Contract setup that drives the rest of the system

**Seen:** the contract form holds value, retention %, advance, dates and a free-text Remarks box. Everything else from the Contract Data had to go into Remarks: liquidated damages, bonus, price adjustment coefficients, advance instalments and recovery rule, defects period, sectional completion, programme update period.

**Status – some of this exists, but not where the survey looked:**
- **Liquidated damages:** "LD per day" and "LD cap (% of contract price)" are project settings in the Schedule module (`api_sched.py`, `pages_sched.js`), used to work out delay exposure. They are not on the contract form.
- **Price adjustment:** a module exists (`api_decide.py`): an index table (code, period, value, source), a formula with base month and weights, and the adjustment worked out per IPC with the indices used. The subcontract bill screen also shows a "Price adjustment (formula)" line. The survey's "no screen found" was wrong, but the screen is hard to find, and the CVR does not link to it.

**Still to do:**
- Structured contract terms on the contract itself: LD rate and cap (move or link from Schedule), bonus, DLP, advance instalments and recovery rule, retention release rule, sectional completion table, VAT included or not.
- Generate from those terms: the obligations calendar, time-bar clocks, bond and insurance reminders, and the IPC deductions.
- Price adjustment: check it against a real IPC (A, B, C, D coefficients; NRB and NOC indices), make it reachable from the contract and the IPC, and link the CVR "price adjustment certified" total to it.
- Milestones should allow "N days after start" so they can be entered before the start date is fixed.

## 3. Guided project setup

**Seen:** setting up one project needed nine separate screens across two workspaces, some reachable only by typing the address. Several traps along the way (project value locked by the contract, client typed twice, materials list in another workspace).

**Status – open.** Branch `feature/claude-automation` (`843962e`, not merged) adds a Claude assistant, alerts and a daily site summary on the web. It does not yet propose contract terms or BOQ from an uploaded PDF.

**Do:**
- A setup checklist per project: contract → BOQ → budget → programme → resources → opening balances, with a completeness percentage. The dashboard's "Portfolio health" list already hints at this; make it the entry point. The new control-room "Attention" notes (area 4) already name what is missing per card and can feed this.
- One import workbook (BOQ, materials, machines, trades, parties on separate sheets) with a single validation report.
- Finish the "Contract documents (AI)" reader so it proposes the contract terms and BOQ from the uploaded PDF for the user to confirm. It is switched off in this build; decide whether it builds on `feature/claude-automation`.

## 4. Navigation and workspaces

**Seen:** about 200 screens; the same data appears under several names (BOQ items / BOQ control; Asset register / Capital register / Equipment register; five dashboards). The project and company workspaces hide screens from each other without saying so, and switching loses your place.

**Status – partly done.**
- `0cc0c7a` (on `main`): control-room cards (schedule, quality, resources, commercial) said "Good" when nothing had been entered. They now say "Attention" and what to add. The dashboard and portfolio read the same cards.
- `25bf689` (on `main`): previous / next month on the dashboard's "This month".
- Area 2 shows the other side of the problem: LD settings and price adjustment exist but sit where a QS setting up a contract will not look.

**Still to do:**
- Merge duplicates; one register per thing, with tabs.
- Role-based menus (site engineer, storekeeper, QS, accountant, management) that show 10–15 screens each.
- Show company-only screens greyed in the project workspace with one-click switch that keeps the target.
- Close dialogs on navigation; refresh lists after every save or import.

## 5. Speed and scale

**Measured:** 72 separate script files loaded; API calls averaged about 600 ms; importing 151 BOQ rows made about 300 calls and took about 30 s.

**Status – done once, then reverted.** A performance pass (cacheable assets, WOFF2 fonts, faster tables, no page-wide polling, line-table indexes, lock-free polling, cached company check, plus audit reports and a company isolation test) was merged, then taken off `main` by `28c6be0` after an HTTP 500 in production. It is kept on branch `perf/audit-and-optimization`, which has one later fix (`f7be0d7`, restore of document-search tables). The cause of the 500 is not recorded in the repo.

**Do:**
- Find the cause of the production 500 and re-land the branch in smaller pieces, each checked on the preview first.
- Bundle and lazy-load scripts by module.
- Batch endpoints for import validation and for dashboard tiles (one call per screen).
- Cache master lists on the client and refresh on change.
- Page large tables on the server; the BOQ table rendered all 151 rows with 17 columns at once.

## 6. Hydropower and tunnel work

**Status – partly exists** (the survey marked this *not tested – absent from menus*). `engine/udpr_templates.py` has a hydropower DPR template:
- component per work row (headworks, intake, desander, headrace tunnel, adit, surge shaft, pressure shaft, penstock, powerhouse, tailrace and others), with face / heading;
- a **tunnel faces** table: chainage from / to, advance, rock class (I–V), Q value, groundwater inflow, rock bolts and length, shotcrete, wire mesh, steel ribs, grouting, cycles, geology remarks;
- a surge shaft, pressure shaft and penstock table.

Explosives appear only in resource and rate-analysis seed data. How the hydropower template is switched on for a project was not checked.

**Still to do:**
- Make the hydropower template easy to find for hydropower projects, and turn its daily entries into reports: progress by chainage with a strip chart, advance per round, overbreak, shift cycle times.
- Explosives register with licence and magazine stock reconciliation.
- Shotcrete, rock bolt and steel rib consumption against tunnel metre and rock class (the DPR already records the quantities).
- Concrete pour register tied to BOQ item, mix design and cube test results (Plant has mix designs; link them).
- Dewatering, ventilation and power logs as daily costs.

## 7. Data integrity

**Seen:** project client is free text while contracts use a party list; the same employer exists twice. Imports silently assume values (machines "owned" and "Working"). BOQ codes must be unique across the project, though contracts repeat item numbers per bill.

**Status – open.** Note that 2.47 "BOQ by location and short codes" (`d931027`) exists; check whether it can carry the bill → section → item structure before building a new one.

**Do:**
- Every name picked from a master list; duplicate detection on create and import.
- Bill → section → item hierarchy in the BOQ so original item numbers can be kept.
- Imports show assumed defaults before saving.
- Unit list with conversions (m3, MT/ton, rm/m were all typed freely).

## 8. Field use

**Seen:** a phone page exists and the sign-in screen mentions offline use *(neither tested)*. Desktop tables do not fit a narrow pane; the BOQ description column collapsed to a few characters.

**Status – open.** No offline queue or service worker was found in the web code (`public/`).

**Do:**
- Phone-first forms for DPR, material issue, machine log, photos, with offline queue and sync status visible.
- Photo and location stamp on DPR and measurement entries.
- Nepali labels throughout, not only Nepali dates.

## 9. Trust and control

**Status – partly done.** Two-step sign-in with an authenticator app is on `main` (`d6768e1`): each person turns it on from the user menu; an administrator can require it for everyone, see who has it, and reset it for a lost phone. It is off by default. Codes cannot be reused and wrong codes count toward the 5-try lock-out.

**Still to do:**
- Require two-step sign-in for administrators at least (today it is optional unless an administrator turns it on for everyone).
- Approval trail visible on each record (who entered, checked, approved, posted).
- Field-level change history on contract value, BOQ rates and quantities.
- Scheduled automatic backup with a restore test, and a visible "last backup" date. No scheduled backup was found in the code.

---

## Suggested order

| Order | Area | Why first | Status |
|---|---|---|---|
| 1 | Calculation engine (1) | Management cannot rely on any figure until the screens agree | Empty project fixed; single engine and tests still to do |
| 2 | Refresh, dialogs, workspace switching (4, part) | Daily friction for every user | Control room fixed; rest open |
| 3 | Structured contract terms and price adjustment (2) | Direct money effect on every IPC | LD and price adjustment exist; link them to the contract and IPC |
| 4 | Guided setup and single import (3) | Cuts onboarding of each new project from hours to minutes | Open |
| 5 | Speed (5) | Needed before more users and projects are added | Find the production 500, then re-land the branch |
| 6 | Tunnel and hydropower logs (6) | Differentiates the product for this type of work | DPR template exists; reports and registers still to do |
| 7 | Remaining items | Ongoing | 2FA done; backups and audit trail open |

### Open branches

| Branch | What it adds | State |
|---|---|---|
| `perf/audit-and-optimization` | Performance pass (area 5) | Reverted from `main` after HTTP 500 |
| `feature/claude-automation` | Claude assistant, alerts, daily site summary (area 3) | Not merged |
| `feature/po-delivery` | PO delivery tracking, step 1: tables and delivery quantities | Not merged |
