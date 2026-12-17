# Finance and voucher controls: plan

Status: **approved 2026-12-17 with recommendations D1 to D5. All 5 steps built the same day, not committed or deployed. Next: phone test, then release.**

**The bank rule (D1, the lock and the super admin permission) is replaced by `VOUCHER_PAYMENT_OPTIONS_PLAN.md`: bank transfer and Kuickpay are separate.**

Step 1 notes:
- Problems 1 to 4 are fixed.
- One web change came forward: on a new mapping in the Kuickpay tab, the due day starts blank and the server uses the school's own. The old form always sends 10, which would now replace the school's day, so **upload the web right after the backend and add no new mapping in between.**

Step 2 notes:
- Problem 5 is fixed: a 150-character note prints on two lines. The fullest case was checked by eye and fits, so the note limit stays 150.
- The server does **not** fill in `copies` or `only_unpaid` when a client leaves them out. Today's web and phone "Download PDF" means both copies by sending no `copies`, so a server default would turn it into student copies only. The new screens read the defaults and send the choice.
- Saving a school's mapping form in the Kuickpay tab counts as the answer to its bank details request, yes or no.
- The per-school status and the request mark are already in `kuickpay-status/`, ready for step 3.

Step 3 notes:
- **Old bug found and fixed:** asking for missing Kuickpay numbers failed for every school admin and teacher, on web and phone, since 2026-11-30. Both send an empty (`null`) request body, and `HasSchoolAccess` crashed on it. Fixed on the server, so installed phone apps are fixed too. The old tests sent `{}` and so did not see it.
- The print window has one "Copies" choice in place of the "Student copies only" button. Its buttons wait for the school's settings to load.
- The Activity tab lists old and new values for every log that records changes, not only finance.
- Checked in a browser on a local copy of the test data, desktop and phone width.

Step 4 notes:
- New screen "Fee vouchers" under Settings on the phone, for admin and principal with the Finance module. `VoucherCard.tsx` is shared by the print sheet's preview and the sample.
- Checked in a phone-size browser on local test data. **Not** checkable there, so to test on a real phone: "Share sample PDF" and "Share PDF", which use the phone's own share sheet.

Step 5 notes:
- Guide: new section 7.15 "Fee Voucher Settings"; 7.3 and 7.6 point to it. The guide is in English only.
- Live check for D5 (2026-12-17): the only two Kuickpay schools (Focus Branch 1 and Branch 2) have due day 10 in both places and their biller is on. Nothing to decide or correct.

## Aim

Give each school one place to control what its fee vouchers show, and give the platform admin clear limits over it.

The rule for every control: **the platform sets what is allowed, the school chooses within it.** A control the platform has locked stays visible with its reason.

## What exists today

| Control | Who | Where |
|---|---|---|
| Due day, bank account printed, note | Admin, principal | Print Vouchers popup (web), voucher sheet (phone), Aura |
| Kuickpay on/off, biller, settlement account, due day, "Allow bank details on vouchers" | Super admin | Platform admin, Kuickpay tab |

Everything else on the voucher is fixed in `backend/finance/vouchers.py`.

## Problems this batch fixes

All five were confirmed in the code on 2026-12-17.

1. **Dead Kuickpay numbers can print.** The voucher checks only the school's switch. Bank enquiries need the school **and** its biller on (`enabled_mapping`), so with the biller off the voucher prints a number that banks refuse, and still hides the bank box.
2. **Due dates can differ.** A school's change is copied to Kuickpay. A super admin's change in the Kuickpay tab, or a new school mapping (default 10), is not copied back to the voucher.
3. **A saved bank choice can be lost.** While the bank box is locked the screen shows "None", and saving the note sends that "None" back.
4. **No record of changes.** Nobody can see who changed the printed bank account, or the account number behind it.
5. **Long notes are cut.** 150 characters are allowed, but about 100 fit on the printed line (measured).

## Decisions (recommendations approved 2026-12-17)

| # | Question | Recommendation |
|---|---|---|
| D1 | The report suggested three bank policies. Are all three needed? | **No, keep two.** "Hidden while Kuickpay is on" and "School decides" are what today's tick box already does. "Always hidden" only matters for a school without Kuickpay, which has no reason to hide its bank. This avoids a database change. |
| D2 | When the biller is off, what should print? | **Treat Kuickpay as off:** no number, and the school's own bank choice prints. The settlement account still never prints. |
| D3 | May a school hide the Kuickpay number? | **Yes**, with a warning. Hiding it does not unlock the bank box, and parents still see the number in the app. |
| D4 | Keep editing settings in the print popup too? | **No.** The popup shows a short summary and a "Change in Settings" link, so there is one place to edit. |
| D5 | Where two due days already differ, which wins? | **You decide per school** from a list I prepare with a read-only check. Nothing is changed without your approval. |

## What the school gets: Settings → Finance

For admin and principal, only when the Finance module is on.

**Payment methods printed**

| Control | Default | Notes |
|---|---|---|
| Kuickpay number | On | Shown only when Kuickpay is live for the school |
| Bank account | None | Locked with its reason when not allowed, with an "Ask to allow" button |
| "You can also pay at the school office" | Off | A line of text, not a third box: with three boxes an IBAN no longer fits |

If nothing is chosen or available, the voucher prints "Pay at the school accounts office", as it does now. A voucher therefore always says how to pay.

**What prints**

| Control | Default | Notes |
|---|---|---|
| Logo | On | |
| School phone and address | Off | New line under the voucher title |
| Father/guardian name | On | |
| Discount shown separately | On | When off, each fee prints after its discount, so the total is the same |
| Signature line | On | |

**Defaults for printing:** due day, note, copies (school and student, or student only), only unpaid students. The person printing can still change copies and unpaid for one print.

**Also on the tab**
- A sample voucher beside the settings that changes as you edit, and a "Download sample PDF" button that uses the real printer code.
- "Last changed by ... on ...".

With every default, the voucher has the same content as today. A school that changes nothing sees only fixes 1 and 5 and slightly closer fee rows.

## What the platform gets: Kuickpay tab

- **One status per school:** Live, School off, Biller off, Server off, or Contact details missing.
- **Bank details:** the existing tick box, reworded as "Hidden while Kuickpay is on" or "School decides".
- **"Asked to allow bank details"** label when a school has used the button, cleared when you answer.
- **Change log:** school finance changes appear in the Activity tab with old and new values.

Biller, settlement account, Kuickpay on/off and credentials stay platform-only.

## 1. Server

No migration. New settings are keys in the existing `School.finance_config`, and the log uses the existing `AdminActionLog`.

| File | Change |
|---|---|
| `schools/models.py` | `default_finance_config` gains `print_kuickpay`, `print_office_line`, `voucher_show` (logo, contact, parent_name, discount, signature), `default_copies`, `default_only_unpaid` |
| `finance/vouchers.py` | One `voucher_config(school)` reader that fills in defaults, so old saved rows keep working. Kuickpay state comes from `enabled_mapping`. The PDF follows the options. The note wraps onto two lines |
| `finance/views.py` `FeeVoucherSettingsView` | Accepts and checks the new keys. While locked, "None" for the bank is ignored. Returns `lock_reason`, `saved_bank_account` and `last_change`. Logs every real change |
| `finance/views.py` new endpoints | `POST voucher-settings/sample/` (PDF from made-up data and the unsaved settings), `POST voucher-settings/request-bank-details/` |
| `finance/views.py` vouchers | JSON preview returns the options. No Kuickpay numbers are issued before printing when the school does not print them |
| `finance/views.py` `AccountViewSet` | Logs changes to bank name, title, number and IBAN, with only the last 4 characters of numbers |
| `finance/kuickpay/platform_admin.py` | Saving a due day also saves it on the school, in one transaction. A new mapping starts from the school's due day |
| `finance/kuickpay/platform.py` | Adds `status` and `bank_details_requested_at` per school |
| `assistant/skills/fee_admin_tools.py` | Unchanged limits: due day, bank, note. Its lock message uses the same reason text |

**Teachers** can print vouchers but cannot read these settings today, so their popup has no due date filled in. They get a reduced read: due day and print defaults only, no bank details.

**Older phone apps** keep working: the fields they use stay, and the "None" they send while locked is now harmless.

## 2. Web app

- `SettingsPage.jsx`: new **Finance** tab, opened directly with `/settings?tab=finance`. The tab is its own file, `pages/settings/FinanceSettingsTab.jsx`.
- `VoucherCard` moves out of `VoucherModal.jsx` into its own file, so the sample and the print preview are the same component.
- `VoucherModal.jsx`: the settings block becomes a summary with the link. Copies and "only unpaid" start from the school's defaults.
- `KuickpayTab.jsx`, `KuickpayForms.jsx`: status, "Asked" label and the new wording.
- `services/api.js`: the two new calls.

`VoucherModal.jsx` and nearby fee files have uncommitted changes from other work. Commit those first.

## 3. Mobile view (web on a phone browser)

- The tab is one column, with the sample voucher below the settings.
- "Save" stays visible at the bottom while there are unsaved changes.
- The Settings tab row already scrolls sideways, so a third tab fits.
- The Kuickpay tab uses its existing cards.

## 4. Mobile app

- New screen `app/(admin)/voucher-settings.tsx` with a "Fee vouchers" row on the Settings screen.
- `VoucherSheet.tsx`: summary and link, the same as the web.
- `services/feeVouchers.ts`: new fields, checks and payload.
- The sample opens as a PDF through the existing download and share path.
- The platform Kuickpay tab is web-only today and stays that way.

## 5. Docs

- `API_ENDPOINTS.md`, `API_RESPONSES.md`: voucher settings (not listed today) and the two new endpoints.
- `FRONTEND_PAGES.md`, `MOBILE.md`: the new tab and screen.
- `FEE_VOUCHERS_OPTIONAL_FEES_PLAN.md`: the new bank rule, with a link here.
- `CLAUDE.md`: not needed, no convention changes.

## 6. User guide

- Update step 4 under recording payments, and add a short "Fee voucher settings" topic in chapter 7, in English and Urdu where the guide has both. Edit by hand; do not regenerate `userGuide.json`.
- **Videos:** the next planned batch, R3 (Fees), re-records the payments video that shows vouchers. Build this first, so the video does not show the old popup. No new video is part of this plan.

## 7. Landing site

Small change: one line in the fees feature list, such as "Choose what prints on your fee vouchers". No new page or screenshot. Goes live only after the feature does.

## Tests

| Area | What is checked |
|---|---|
| Kuickpay state | Biller off: no number printed, bank choice prints, settlement account still never prints |
| Due day | Same value after a change from either side, and on a new mapping |
| Bank choice | Survives saving other settings while locked |
| Options | Each option changes the PDF; defaults keep today's content; the total is the same with the discount line on or off |
| Note | 150 characters print in full |
| Log | A change is logged once with old and new values; an unchanged save is not; numbers are masked |
| Permissions | Teacher gets the reduced read; finance manager can read but not change; a school cannot send `allow_voucher_bank_details` |
| Web and phone | New tab and screen, locked state, summary in the popup, old settings without the new keys |

One existing test changes on purpose: `test_school_cannot_pick_a_bank_while_locked_but_can_clear_it`. Sending "None" while locked will now keep the saved choice.

Only new and touched test files are run while building. The sample PDF is also checked by eye with the longest case: 6 fees, a discount, part paid, both boxes, contact line, office line and a 150-character note.

## Build order

1. **Server fixes** (problems 1 to 4) with tests. Useful alone. **Built.**
2. **Voucher options,** two-line note, sample PDF. **Built.**
3. **Web:** Finance tab, popup summary, Kuickpay tab. **Built.**
4. **Phone:** settings screen and voucher sheet. **Built.**
5. **Docs, guide text, landing line.** **Built.**

## Release order

1. Read-only check of live data: due days that differ, and schools that are on with their biller off. You decide D5 from that list.
2. Backend first, then web upload, then the new phone app, then the landing site.
3. Check one real voucher for a Kuickpay school and one for a school without Kuickpay.

No migration and no data change is needed for release. Any due day correction needs your separate approval.

## Risks

- **The voucher is a tight space.** In the longest case only about 3 mm is free between the payment boxes and the footer, so a second note line does not fit today. The plan is to set the fee rows slightly closer (3.4 mm to 3.2 mm, about 2 mm gained), and to put the office text on the same line as "Please pay by ...". Moving the footer lower is not an option, because many printers cut the page edge. If the longest case still does not fit, the note limit drops to 100 characters instead.
- **Bank details return when a biller is switched off** (D2). Vouchers printed then stay with parents after it is back on, and those bank transfers must be recorded by hand.

## Left for later

- Late fee with grace days.
- Collection rules: teacher collection, part payments, required receipt number.
- Parent app: show or hide fees, download own voucher.
- Schools editing their own phone, email and address.
- Previous dues split by month.
- Module on/off, app listing, AI usage limits, defaults for new schools, copy settings to all branches.
- Attendance risk setting on the Settings page always shows 75%: a separate small bug, not part of finance.
