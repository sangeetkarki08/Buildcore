# What is different from BuildCore desktop

The menus, module names, groups, icons, order, screens, reports, figures and permissions are the desktop's.
These are the only differences, all because a website has no Windows computer behind it.

## Where things are kept

| Desktop | Web |
|---|---|
| `data\buildcore.db` (one file per company) | Supabase PostgreSQL, one schema per company (`buildcore`, `buildcore_<name>`) |
| `data\files\` (photos, documents) | Supabase Storage, private bucket `buildcore-files`, folder `<schema>/files/`. Links are signed and last a few minutes. |
| `backups\` (made every day automatically) | Backup & restore saves to Storage `<schema>/backups/` when you press *Save a backup*. There is no automatic daily copy by BuildCore; use *Download a backup now* regularly, and Supabase's own daily backups on its paid plans. |
| `licence\` files | A small table `web_kv` in the database |
| `companies.json` | The same table `web_kv` |

## Behaviour

- **Restore** takes a desktop backup (`.db` file) and replaces the current company's data with it. The data
  that was there before is kept in schema `<schema>__before_<date_time>` (the two newest are kept).
  A number column that holds text in the desktop file (SQLite allows that, PostgreSQL does not) is left empty
  and the original text is kept word for word in table `web_import_notes`. In the tests, no such value existed.
- **Download a backup** gives a desktop data file: it opens in BuildCore desktop with the same records and ids.
- **Attachments from BuildCore desktop** is a new panel on Backup & restore, to send the desktop's
  `data\files` folder after a restore.
- **Files larger than 4 MB** go straight from the browser to Storage with a one-time link (Vercel limits a
  request to 4.5 MB).
- **First administrator**: asks for the setup key (`BCO_SETUP_KEY`).
- **Licence**: the web edition is one "computer". Its request code comes from the Supabase project.
  Keys made on the web (if the web holds the master key) are listed from the database.
- **AI document reading and other background jobs** run within the request (up to 300 seconds) instead of
  in a background thread.
- **Team & devices / Remote access** (the desktop's own local-network server) have nothing to do on the web:
  everyone simply opens the web address.
- **Sign-in** is BuildCore's own users and passwords, as on desktop. Supabase Auth is not used.
- **Two-step sign-in (web only)**: after the password, a 6-digit code from an authenticator app (Google
  Authenticator, Microsoft Authenticator…; standard 30-second codes). Each person turns it on from the user menu
  (top right › Two-step sign-in) by scanning a QR code. In Administration › Users an administrator can require it for
  everyone (people without it see the QR code right after their password), see who has it, and reset it for someone
  who lost their phone. Five wrong codes lock the user like five wrong passwords. A password reset with the setup key
  also turns it off for that user, so the owner can always get back in. Stored in table `web_totp`; a desktop data
  file restored on the web does not carry it, so people set it up again after a restore.
- **Accounting (keyboard voucher screen, ledgers)** — `engine/web/webacc.py` and the end of `public/web.js`:
  - *Delete a mistaken voucher*: on an opened voucher, Delete (Alt+D), for accounts approvers, with a reason. A posted
    voucher is erased with its earlier versions and reversals (and, for a payment, its payment record). To do that the
    request lifts the database guard `bco_voucher_no_delete` / `bco_vline_no_delete` inside its own transaction and puts
    it back before it ends. The Edit Log and the audit trail keep a full copy. Refused for a closed period or the lock
    date, a bank-reconciled line, bills settled against it, an adjusted advance, a payment request or cheque, or any
    other record that points at the voucher (GRN, invoice, depreciation run…: delete or reverse that first).
  - *Payments post at once*: "Manual vouchers need a second approver" no longer holds back payment vouchers. Payment
    requests (Accounts › Payments › Money settings) are a separate rule and are not changed.
  - *VAT line in a payment or receipt to a party*: saving asks first ("VAT line in a payment"), because the party's
    bill already counted the VAT and a second VAT line leaves it as a balance on the party. "Save anyway" saves it.
  - *Codes optional* for ledgers, groups and parties; left blank, the next free code is given.
  - *Ledger creation* ("+ Create ledger", Alt+C, and "Create new…" in account lists) lists every group, predefined
    and the company's own; type, BuildCore group and cash/bank role follow from the group. Under Sundry Creditors /
    Debtors it makes a party.
  - *Dates as dd/mm/yyyy* when the date setting is English (AD): date boxes are typed and shown dd/mm/yyyy (the
    screens still receive yyyy-mm-dd), and dates in screen text are shown the same way. BS and "both" are unchanged.

## Screen texts changed by `tools/sync_desktop.py`

- Page title "BuildCore Offline" becomes "BuildCore"; `web.js` is loaded before the screens.
- "BuildCore server is not running…" becomes "Cannot reach BuildCore. Check the internet connection and try again."
- "See data/error.log" becomes "The details are in the Vercel logs."
- First-run text: "Everything is stored on this computer" becomes "…in your own Supabase database".
- Sign-in page: "Your data stays on your own computer or office server" becomes "…in your own Supabase database".
- Licence page title: "Activate BuildCore on this computer" becomes "Activate BuildCore".
- Backup & restore subtitle is reworded by `web.js` (no automatic daily backups on the web).

## Document library (2.34) on the web

- Files are read from Supabase Storage. To read a document's words the server fetches it into a temporary
  folder first, so the first search after adding many files can take a little longer.
- **Check for missing files** looks in Storage instead of the data folder.
- Search keeps the desktop's search words: all words, "exact phrase", word starts (`penst` finds penstock),
  `OR`, and `-word` to leave a word out. PostgreSQL has no SQLite full-text index (FTS5), so the web lists
  the documents found **newest first** instead of best match first.

## Engine start-up run more than once

The web runs the engine's start-up again in the same server copy after a restore and for each extra company.
The web layer makes sure the screens' connections made at start-up (My work, search) are not made twice;
without it, My work would show each claim deadline or letter more than once after a restore.

## Earlier known issue

Up to 2.29 the web (like the desktop) showed "no such column: project_id" on 8 screens in the project
workspace. With 2.35.0 every screen opened without an error in both workspaces (see `tests/README.md`).

## Screen sizes and the phone view (`public/web_layout.css`, `public/web_layout.js`)

The desktop's screens are used as they are; these two files only change where things sit. `tools/sync_desktop.py`
keeps them (with `web.js`) and adds them to `index.html` after each desktop update.

- **Any desktop size.** The page uses the whole window (it stopped at 1500px, leaving wide monitors half empty),
  figures in the summary tiles shrink to fit instead of being cut off ("1,05,76,70,452...."), and on laptops up to
  1280px the side menu is slimmer and the top bar wraps instead of pushing buttons off the edge.
- **Phone (up to 760px, or a phone turned sideways): simplified view by default.**
  - Top bar in one row: project, search, alerts, user menu.
  - Bottom bar: Home, Site (the big-button phone entry page), + New (the same list as the top bar's "+ New"),
    Approvals, Menu.
  - The menu opens as a drawer. It also holds the top bar's other buttons: company workspace, dates, dark screen,
    refresh, help and sign out. Tapping outside it only closes it.
  - Forms are one column, dialogs fill the screen with their buttons at the bottom, and inputs are 16px so iPhones
    don't zoom in. A table wider than the screen scrolls sideways inside its own box.
  - Desktop-only buttons are hidden: import, export, copy, columns, print and the keyboard hints.
  - **Full view** in the menu brings every button back on that phone, and **Simple view** turns the simplified
    view on again. The choice is remembered per browser.
- Rights, data and screens are the same as on the desktop. Every button added here opens a screen or presses a
  button that already exists.

## More than one job per person; purchase requests from the store (`engine/web/webjobs.py`, `public/web_access.js`)

- **Additional jobs.** Administration › Users › a person has **Additional jobs** under the main job. The person gets
  the main job's rights plus each additional job's rights, and the menu groups of all of them. The main job still
  decides the home screen and whether they are head office or on chosen projects, so an additional job never opens
  more projects. Administrator cannot be an additional job. The Users list shows e.g. "Storekeeper + Company
  accountant". Stored in `users.web_jobs`, a new nullable column (JSON list of job keys). Empty means the main job
  only, as before.
- **Purchase requests from the store.** A storekeeper (main or additional job) can create, edit, delete and submit
  purchase requests, and raise one from an approved requisition's shortfall, like a procurement officer. Purchase
  orders, quotation comparison and bills still need procurement edit. Approving a request still needs procurement
  approve (project manager, director, admin).
- How: the engine's `can` / `require` checks are replaced (wherever they were imported) by one that adds these two
  rules and otherwise answers exactly as before. Tests: `tests/test_webjobs.py`.
