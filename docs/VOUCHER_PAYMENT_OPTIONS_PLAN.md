# Ways to pay on fee vouchers: plan

Status: **approved 2026-12-17. All steps built the same day, not committed or deployed. Open: your print test (step 2), a real-phone test, then release.** Follows `FINANCE_CONTROLS_PLAN.md` and replaces its bank rule (D1).

Step 1 notes:
- QR code: `finance/voucher_qr.py`. A code that plainly carries another account's IBAN is refused.
- Release the server and the web together. Installed phone apps keep working.
- Accounts need the screenshot number; a school that printed one before keeps printing without it.
- In the fullest case everything fits at 3 per page. The QR is 13 mm wide and reads back from a 200 dpi image; a real print is still to be scanned.

Step 3 notes:

- Settings > Finance: `VoucherAccounts.jsx` (accounts, QR, new account, screenshot number). A QR picture is saved at once; everything else waits for "Save changes". `QrCode.jsx` draws the code from the server's rows.
- `POST /api/finance/accounts/` now also returns `id`, so a new account can be chosen straight away. The web needs this backend first.
- The teacher's read of the voucher settings also has `strips_per_page`, so the print window shows the right number of students per page.
- Checked in a browser on local data, desktop and phone width. The super admin form was checked by tests only.

Step 4 notes:

- Settings > Fee vouchers: `components/settings/VoucherAccounts.tsx` (accounts, QR from the gallery, new account sheet, screenshot number). `components/finance/QrCode.tsx` draws the code with `react-native-svg`.
- `VoucherSheet` and `VoucherCard` show every account, the QR, the screenshot line and the page size.
- Checked at phone size in a browser on local data. **Still to test on a real phone:** picking a QR picture from the gallery, and Share PDF / Share sample PDF.

Step 5 notes:

- Guide 7.3, 7.6 and 7.15 rewritten; landing Finance line changed (upload it last). The Fees videos (R3) are still to be recorded.

## Aim

Kuickpay and bank transfer become two separate things. A school prints either, both or neither, and nobody has to unlock anything.

## Decided with the user (2026-12-17)

1. The printed bank account has nothing to do with Kuickpay. No lock, no permission from Education AI.
2. Up to 2 accounts on one voucher. Easypaisa and JazzCash count as accounts.
3. A QR code for each account. No Kuickpay QR and no WhatsApp QR.
4. Kuickpay prints as it does now, with no extra instruction: the fee record updates by itself.
5. Bank transfer also prints a line asking the parent to send the screenshot and the voucher to the school's number. Staff then record the payment by hand.
6. Page size adapts: 2 accounts print 2 students per page, otherwise 3 per page.

## How it is today

- Kuickpay off: the school can print one bank account, picked from Finance > Accounts.
- Kuickpay on: the bank account is hidden unless a super admin ticks a box on the school's Kuickpay form.
- The account that receives Kuickpay money can never be printed.
- No screenshot line, no QR codes, no wallets by name.

## What changes

### Rules

| Topic | New rule |
|---|---|
| Lock | Removed, with the "Ask Education AI to allow it" button and the super admin tick box |
| Which accounts | Any active Bank account of the school, also the one that receives Kuickpay money |
| Settlement account | Stays on the super admin's Kuickpay form. It only says where Kuickpay money is recorded, and is renamed there to "Account for Kuickpay money" so it is not mistaken for the printed one |
| Screenshot number | Needed before an account can be added. A school that already prints an account keeps printing it, and Settings reminds it to add the number |
| Nothing chosen | "Pay at the school accounts office", as today |

### Adding an account

In Settings > Finance the school picks an existing account or clicks "Add account" and enters: type (Bank, Easypaisa or JazzCash), bank name, title, number and IBAN. This makes a normal account in Finance > Accounts, so staff can record the transfer into it. Nothing is stored twice.

### QR code

- The school uploads a screenshot of the QR from its own bank or wallet app.
- The server reads the code from the picture, keeps only its content and draws it fresh on the voucher. It prints sharp and no picture is stored. The tools for this are already in the project, so there is no new package.
- A picture with no readable QR is refused, with a message asking for a clearer one.
- **Safety:** if the account's number or IBAN is changed later, its QR stops printing until a new one is uploaded. Otherwise the text and the QR could point to different accounts.
- The app cannot prove that a QR belongs to the typed account. The screen asks the school to scan the sample voucher and check the name before using it.

### What the voucher shows

- **Kuickpay box:** as now.
- **One box per account:** bank or wallet name, title, number, IBAN, and the QR if there is one.
- **One line under the boxes:** "Send the fee transfer screenshot and this voucher via WhatsApp to 03xx-xxxxxxx. Without the screenshot, the fee may not be marked as paid."

| Printed | Students per page |
|---|---|
| No account, or 1 account, with or without Kuickpay and a QR | 3 (6 with student copies only) |
| 2 accounts | 2 (4 with student copies only) |

The window and the sample say how many fit on a page before printing.

**Space check:** with Kuickpay, one account and its QR at 3 per page, the boxes just fit if the Kuickpay box is made narrower. The QR is then only about 13 mm wide. It must be scanned from real paper before release. If it does not scan, that one case also moves to 2 per page.

### Paying twice

- Office records the transfer first, then the parent also pays by Kuickpay: the Kuickpay payment is kept aside for review and is not added to the fee. This already works.
- Parent pays by Kuickpay first: the fee already shows Paid, so staff see it before recording a transfer.
- The remaining gap is the time before staff record a transfer. The fee still shows unpaid then, and the parent can be reminded or pay again.

## 1. Server

- `School.finance_config`: `voucher_bank_account_ids` (up to 2), `transfer_proof_number`, `voucher_qr` (per account: the QR content and the account number it was added for). **No migration and no data change.**
- The old single `voucher_bank_account_id` is still read and returned (the first account), so installed phone apps keep working. When an old app saves the same first account, the second one is kept.
- `voucher_bank_rules` and the bank request endpoint are removed. `bank_details_locked` is still returned, always false, for old apps.
- The column `KuickpaySchoolMapping.allow_voucher_bank_details` stays in the database, unused. Dropping it needs separate approval.
- New endpoint to add or remove an account's QR. Admin and principal only; picture size and type are checked.
- `vouchers.py`: up to 3 boxes, QR drawing, screenshot line, 2 or 3 per page.
- The change log covers accounts, QR added or removed, and the screenshot number. Account numbers stay masked.

## 2. Web app

- **Settings > Finance, "How parents can pay":** Kuickpay (on or off) and Bank transfer (accounts, QR, screenshot number) as two separate blocks, plus the office line. Includes "Add account", and the sample with its QR.
- **Print Vouchers window:** the summary lists each account and the screenshot number, and shows how many students fit on a page.
- **Super admin Kuickpay tab:** tick box, "asked for bank details" mark and lock text removed; the account field renamed.

## 3. Mobile view (web on a phone browser)

The two blocks and the account list stack in one column. QR upload uses the phone's photo picker.

## 4. Mobile app

- `VoucherSettingsScreen.tsx`: the same two blocks, add account, and QR from the gallery.
- `VoucherSheet.tsx` and `VoucherCard.tsx`: new summary lines, several accounts, QR and the screenshot line.
- Needs a new APK. The gallery and QR display parts are already in the app.

## 5. Docs

`API_ENDPOINTS.md`, `API_RESPONSES.md`, `FRONTEND_PAGES.md`, `MOBILE.md`, and a "replaced" note beside the old bank lock in `FINANCE_CONTROLS_PLAN.md` and `FEE_VOUCHERS_OPTIONAL_FEES_PLAN.md`.

## 6. User guide

- Rewrite 7.15 (the lock text goes; accounts, QR and the screenshot number come in), and correct 7.3, which says bank details are hidden with Kuickpay.
- Add to 7.6: how to record a transfer after a parent sends a screenshot.
- Videos: build this before the Fees batch (R3) is recorded.

## 7. Landing site

Change the new Finance line to "Choose how parents pay: Kuickpay, bank transfer or wallet, with QR code". Goes live after the feature.

## Tests

| Area | What is checked |
|---|---|
| Separate | Kuickpay on and an account chosen: both print, with no super admin step |
| Accounts | A third is refused; another school's account is refused; an inactive one does not print |
| QR | Readable picture saved, unreadable refused, the printed QR reads back to the same content, a changed account number stops it |
| Screenshot line | Prints only with an account; number needed for a new choice; existing schools keep printing |
| Pages | 2 accounts give 2 per page, 1 gives 3, also with student copies only |
| Old phone apps | Read and save without losing the second account |
| Fullest voucher | Checked by eye: 6 fees, discount, part paid, two accounts with QR, Kuickpay, long note |

Only new and touched test files are run while building.

## Build order

1. **Server:** rules, accounts, screenshot line, page size, QR. **Built.**
2. **Print test:** you print the sample, then scan its QR with a bank app.
3. **Web. Built.**
4. **Phone. Built.**
5. **Docs, guide, landing line. Done.**

## Release order

Release together with `FINANCE_CONTROLS_PLAN.md`: backend, then web straight after, then one new APK, then the landing site. Neither Focus branch has a bank account chosen (checked 2026-12-17), so nothing new prints there until an admin adds one.

## Risks

- **More work by hand.** Every bank or wallet transfer must be recorded by staff. Schools that use only Kuickpay avoid this.
- **Unpaid fees that were paid.** This is why the lock was added on 2026-12-09. The screenshot line reduces it but cannot remove it.
- **Mixed money.** If the school prints the same account that receives Kuickpay money, both appear in one bank statement. Settings shows a short hint, but does not block it.
- **Wrong QR.** A wrong picture sends money to the wrong person. Only admin and principal can change it, every change is logged, and the sample must be scanned first.

## Left for later

- Parent uploads the screenshot in the app, and staff approve it with one tap. This would remove most of the typing.
- Showing the bank accounts and QR in the parent app.
- WhatsApp and Kuickpay QR codes.

## Added later: digital stamp (2026-12-17)

Settings > Finance > What prints has "Signature or stamp": a line to sign on (as before), a round digital stamp, or nothing.

- The stamp shows a short school name (`stamp_name`, max 24; empty = the school name without its branch, or its initials when still too long), the print date and "Digitally issued". It does not say "verified" or "paid": nobody can look a voucher up yet, and it must not pass for a receipt.
- Saved as `voucher_stamp` (`line`/`digital`) beside `voucher_show.signature`, which stays the on/off switch, so older phone apps keep working. No migration.
- Drawn by `finance/voucher_stamp.py` in the empty middle of the fee table; the web and phone samples use `DigitalStamp.jsx` / `DigitalStamp.tsx`.
- Possible next step: a "scan to verify" QR code that opens a public page saying whether the voucher is genuine and paid.
