# Kuickpay "How to pay" guide — plan

Status: **built 2026-12-01, uncommitted.** All six surfaces done (see "Build notes" at the end).

## Goal

One interactive guide that shows a parent how to pay a Kuickpay fee voucher from **their own bank or wallet**.
The parent picks a bank, picks a way to pay (mobile app, internet banking, ATM, cash at a counter), and sees
numbered steps. When the parent is signed in, the steps show **their child's real consumer number**, with a
Copy button.

The guide appears in:
- the landing site, under "Pay fees online" (and on its own page, `/pay`)
- the web app, on the Kuickpay bill card (parent: Child Fees; student: My Fees)
- the mobile app, on the same Kuickpay bill card

## What the research found

Source: Kuickpay's official guide, `https://app.kuickpay.com/PaymentsBillPayment` (checked 2026-12-01).
Other pages found online (a school's page, a club's page, one knowledge base) say the same thing in less detail.

The steps are the same in every bank. Only the menu names change:
1. Sign in to the bank app, internet banking or ATM.
2. Open **Bill Payment** (some banks call it Payments, Pay, Pay Bills or Corporate Payments).
3. Choose **Kuickpay** as the category or company. Some banks list it under **Others**, **Education**,
   **Utility**, **E-Commerce** or **Digital Vouchers**.
4. Type the **consumer number** from the voucher and fetch the bill.
5. Check the name and amount, then pay. Some banks ask for an OTP, PIN or MPIN.

Some banks make you **add (register) the bill first** and only then pay it: Bank AL Habib, BankIslami, BOK,
BOP, JS Bank, Keenu, MCB, MCB Islamic, Meezan, Soneri. The guide marks these "one-time setup" so parents are
not confused by the extra screens.

Kuickpay lists **29 digital partners** and **8 cash (over-the-counter) partners**:

| Type | Partners |
|---|---|
| Banks | Allied, Al Baraka, Askari, Bank AL Habib, Bank Alfalah, BankIslami, Bank of Khyber, Bank of Punjab, Dubai Islamic, Faysal, First Women Bank, HabibMetro, HBL, JS Bank, MCB, MCB Islamic, Meezan, NBP, NRSP, SAMBA, Silkbank, Soneri, Bank Makramah (BML), UBL, Standard Chartered (ATM only) |
| Wallet apps | Easypaisa, JazzCash, Keenu, Digitt+ |
| Cash at a counter | TCS Express Centre, Meezan branch, HabibMetro branch, Al Baraka branch, NRSP branch, UBL Omni agent, Easypaisa agent, JazzCash agent |

The per-bank menu paths are in the appendix. They become the guide's data file.

Things the guide will **not** say, because we cannot back them: bank charges, how long settlement takes,
payment limits. (Same rule as `FeePayments.astro`.)

## Design

### One data file, three screens

`frontend/src/data/kuickpayPayGuide.json` holds every partner and its steps, in English and Urdu.

```jsonc
{
  "checked": "2026-12-01",
  "source": "https://app.kuickpay.com/PaymentsBillPayment",
  "partners": [
    {
      "id": "hbl",
      "name": "HBL",
      "kind": "bank",            // bank | wallet | counter
      "popular": true,           // shown first
      "channels": {
        "app": {
          "label": { "en": "HBL Mobile app", "ur": "..." },
          "setupFirst": false,
          "steps": [
            { "en": "Open the HBL Mobile app and sign in.", "ur": "..." },
            { "en": "Tap \"More\", then \"KuickPay\" under Payments.", "ur": "..." },
            { "en": "Tap (+) and choose \"KuickPay\" as the company.", "ur": "..." },
            { "en": "Enter the consumer number {number} and tap Next.", "ur": "...", "number": true },
            { "en": "Check the name and amount, then tap Next.", "ur": "..." },
            { "en": "Enter the OTP sent to your phone and tap Next to pay.", "ur": "..." }
          ]
        },
        "web": { "...": "internet banking" },
        "atm": { "...": "ATM" }
      }
    }
  ]
}
```

- `{number}` is replaced with the real consumer number, or a masked sample (`33690xxxxxxx`) on the landing site.
- The step marked `"number": true` gets a Copy button and a highlight.
- Bank menu names stay in English inside quotes in the Urdu text too (the bank apps are in English).
- Steps are written in our own plain words from Kuickpay's menu paths, not copied text.

The mobile app cannot import from `frontend/src`, so it keeps a copy at `mobile/constants/kuickpayPayGuide.json`.
A frontend test fails if the two copies differ.

### The web component

`frontend/src/components/kuickpay/KuickpayPayGuide.jsx`, plain React + Tailwind. It uses no app context,
React Query or API calls, so the landing site can import it the same way `PublicGuide.jsx` imports the guide.

Props:

| Prop | Meaning |
|---|---|
| `consumerNumber` | Real number. If empty, a masked sample is shown. |
| `amount` | Optional. Shown as "Amount to pay" next to the number. |
| `lang` | `en` or `ur`. Urdu turns on RTL. |
| `onClose` | Optional. Shows a close button when the guide is inside a modal. |

How it works:

1. **"How do you want to pay?"** Four tabs: Bank app · Wallet app · ATM · Cash at a counter.
2. **"Choose your bank"**: a grid of bank chips (names only, no logos), popular ones first: HBL, Meezan, UBL,
   MCB, Allied, Bank Alfalah, NBP, Bank AL Habib, Easypaisa, JazzCash. A search box filters the full list.
   The tab hides banks that do not offer that way (for example, BOK has no ATM steps).
3. **Steps**: numbered list for the chosen bank and way. The number step is highlighted and has Copy.
   A "One-time setup" badge appears when the bank makes you add the bill first. If a bank offers both app
   and internet banking, a small switch flips between them.
4. **Tips** (always shown under the steps):
   - Can't find Kuickpay? Look under Others, Education or Utility, or search "Kuickpay".
   - You get an SMS when the payment goes through. The school's record updates by itself.
   - Each month has a new number. Last month's number stops working.
5. Footer: "Steps checked on 1 Dec 2026. Bank apps change; if a screen looks different, see Kuickpay's own guide"
   (link to the official page).

The last bank chosen is saved in `localStorage`, so a returning parent sees their bank straight away.

## The six surfaces

### 1. Web app

- `KuickpayBillCard.jsx`: add a **"How to pay"** button under the number. It opens the guide in a modal,
  with the bill's `consumer_number` and `payable_amount`. Hidden when the bill is suspended or nothing is due.
  This covers both the parent's Child Fees page and the student's My Fees page, which share the card.
- No backend change: the card already has the number and amount.
- Tests: `KuickpayPayGuide.test.jsx` (tabs, filtering, search, number shown and copyable, Urdu RTL, setup badge),
  `kuickpayPayGuideData.test.js` (every partner has at least one way, every way has exactly one number step,
  Urdu text present, mobile copy identical), and a line in `KuickpayBillCard.test.jsx` for the button.

### 2. Mobile view (web app on a phone)

- The modal becomes full screen under 640px. Bank chips go to 2 columns. The tabs scroll sideways.
- The Copy button is large enough to tap (44px).
- The `src/components/cards/` system is **not needed**: this is a guide, not a list of records.

### 3. Mobile app (Expo)

- New `mobile/components/finance/KuickpayPayGuideSheet.tsx`: a bottom sheet with the same 3 steps
  (way to pay → bank → steps), reading `mobile/constants/kuickpayPayGuide.json`.
- `mobile/components/parent/KuickpayBillCard.tsx` (`KuickpayBillSummaryCard`): add a "How to pay" button that
  opens the sheet with the real number. Used by both the parent and the student fee screens.
- Logic that picks partners and fills in the number goes in `mobile/services/kuickpayPayGuide.ts`, with a jest
  test, the same way `kuickpayBill.ts` is tested.
- Needs a new APK only for the screen; no new native library.

### 4. Docs

- This plan file (progress notes added as phases finish).
- `docs/FRONTEND_COMPONENTS.md`: the new component and its props.
- `docs/MOBILE.md`: the new sheet.
- `docs/KUICKPAY_TECHNICAL_ASSESSMENT.md`: one line pointing to the guide data and its "checked" date.

### 5. User guide

- `frontend/src/data/userGuide.json`: the parent and student fee steps (the step that says "Copy the number and
  pay it from any bank app...") gain one sentence: tap "How to pay" to see the steps for your bank.
- Guide videos: **not needed now**. The current parent fee video still matches; the new button is one tap.
  Record again only if you ask.

### 6. Landing site

- `FeePayments.astro`: under the existing "For parents" steps, add a "See the steps for your bank" button that
  scrolls to a new full-width block below the section, holding the guide as an island
  (`client:visible`, masked sample number). Urdu home page passes `lang="ur"`.
- New page `/pay` (and `/ur/pay`): just the guide, with a short heading. Schools can print this link on
  vouchers or share it on WhatsApp.
- Footer link "Online Fee Payment" stays pointing at `/#fee-payment`; add "How to pay" pointing at `/pay`.
- The landing site builds and deploys on its own.

## Build order

1. Data file (English steps for all 37 partners) + data test.
2. Web component + tests.
3. Web app button and modal.
4. Landing section block + `/pay` pages.
5. Urdu text for all steps.
6. Mobile copy of the data + sheet + button + test.
7. Docs and user guide text.

## Choices made by default (say if you want them different)

- **No bank logos.** They are other companies' trademarks; names only. Logos can be added later if you have
  permission files.
- **All 37 partners**, popular ones first, rather than only the top 10.
- **Urdu for every step**, with bank menu names left in English.
- **A `/pay` page** on the landing site in addition to the block on the home page.
- **No link printed on the voucher** for now (that changes the printed voucher layout); easy to add later.

## Appendix: per-partner menu paths (from Kuickpay's guide, 2026-12-01)

Short form. "→" is the next screen. "N" is the consumer number. "Setup" means the bill is added first, then paid.

**Allied Bank** — App (myABL) and Internet: Pay Bills → category KuickPay → biller (or "Others" if not listed) → N → Validate → pay.

**Al Baraka** — App and Internet: Payments / Bill Payments → Kuickpay → N → fetch → Pay Now.

**Askari** — App: Bill Payments → pay from account → E-Commerce → Kuick Pay → N → Next → confirm → Financial PIN → Submit.
Internet: Payments → Other Payments → E-Commerce → Kuick Pay → N → Proceed → account or card → Financial PIN → Proceed.

**Bank AL Habib** (setup) — App and Internet: Bill Payment → Register Biller → Add New Biller → group Kuickpay, biller Kuickpay → N → Submit → Financial PIN; then Pay Bill → pick the saved Kuickpay bill → pay.
ATM: Bill Payment → Kuickpay → N → pay.

**Bank Alfalah** — App (Alfa): open the menu (down arrow) → Payments → N under Other → Fetch Title → Pay Now → account, card or wallet.
Internet: Services → Payments → Others → Kuickpay → beneficiary Other → N → Fetch Details → Pay Now.
ATM: Bill Payment → Kuickpay (under Others or Education) → N → pay.

**BankIslami** (setup) — App: Payments → Bills → (+) → type Others, company Kuickpay → N → name it → OTP → pick the bill → pay.
Internet: Bill Payments → Bills / Payments Management → Add → Others → Kuickpay → N → name → OTP; then Pay Bills → Others → Kuickpay → pick the bill → Next.
ATM: Bill Payment → Others → Kuickpay → Unregistered (new) or Registered → N → pay.

**Bank of Khyber** (setup) — App: Bill Payments → Add+ → Others → KUICKPAY → N → Next → OTP (bill is added; then pay it).

**Bank of Punjab** (setup) — App: Bill Payments → Add Bill Payee → type Others, category Others, company kuickpay → N → confirm → OK; then Bill Payment → pick the bill → account → Confirm.
ATM: Bill Payment → Others → Kuickpay → N → pay.

**Dubai Islamic** — App and Internet: Bill Payment → service type Utility, service KPay → One Time Payment (new) or a saved bill → N → Get Bill → pay.

**Digitt+** — App: Payment → category Kuickpay, company Kuickpay → N → Submit → Pay Now → 5-digit PIN.

**Easypaisa** — App: More → Bill Payment: Others → KuickPay → N → Next → pay.
Agent: tell the agent "Kuickpay", show the voucher or SMS with N, pay cash.

**Faysal** — App and Internet: Payments → Bill Payments → Kuickpay → N → fetch → Pay Now.

**First Women Bank** — Internet: Bill Payments → Kuickpay → N → fetch → pay.

**HabibMetro** — App: Payments & Transfers → Payment → Payment to Non-Beneficiary → Educational Fee → Kuick Pay → N → Confirm → code/OTP if asked → Confirm.
Internet: Online Payments / Bill Payments → Utility/Others → Educational Fee → Kuick Pay → N → Proceed → verification code → Proceed.
ATM: Bill Payment → Educational Fee / Others → Kuickpay → N → pay.
Branch: ask for Kuickpay (under Education), show N, fill deposit slip if asked, pay cash.

**HBL** — App: More → KuickPay (under Payments) → (+) → company KuickPay → N → Next → confirm → OTP → pay.
Internet: Pay → Add New → KuickPay → KuickPay → N → Next → OTP + transaction password → Pay.

**JazzCash** — App: Corporate Payments → Kuickpay → N → fetch → MPIN → pay.
Agent: tell the agent "Kuickpay", show N, pay cash.

**JS Bank** (setup) — App: Pay → Corporate Payments → Add Payee → KUICKPAY → N + nickname → tokens → Register → pick the bill → PIN if asked → pay.
Internet: Bill Payment → Bill Registration → type DIGITALPAYMETS, service KUICKPAY → N + nickname → tokens → Register → Pay Now → Financial PIN.

**Keenu** (setup) — App: Mobile & Bill Payment → (+) Add a Bill → type Digital Vouchers, company KuickPay → N + short name → OTP → pay.

**MCB** (setup) — App: Payments → Utility Bill Payment → Add Beneficiary → Utility Bill Payment → KuickPay → N + name → OTP; then Payments → pick the bill → Submit.
Internet: Bill Payment → Register Biller → Add New Biller → Customer → "Innovarge (Kuick Pay)" → N + nickname → Transaction PIN; then Pay Bill → pick the bill → Confirm.

**MCB Islamic** (setup) — App and Internet: Payments → Add Payee → type Utility, name KuickPay → N → finish adding → Pay Bill → pick the bill → Confirm.

**Meezan** (setup) — App: Bills & Top up → Add Bills & Mobile Number → KUICKPAY → N → nickname → Add → Pay Now → pick the bill → Confirm.
Internet: Bill Payments → Add Bills & Mobile No → KUICKPAY → N + nickname → passcode → Pay Now → Pay.
ATM: Bill Payment → Others/Education → Kuickpay → NO (new bill) or YES (saved) → N → Continue.
Branch: ask for Kuickpay, show N, fill deposit slip if asked, pay cash.

**NBP** — App: Payments → search "kuickpay" (add the bill if asked) → N → fetch → PIN/OTP if asked → pay.

**NRSP** — Internet: Payments / Bill Payments → search "kuickpay" (add if asked) → N → fetch → PIN/OTP → pay.
Branch: ask for Kuickpay, show N, pay cash.

**SAMBA** — App and Internet: Payments / Bill Payments → search "kuickpay" (add if asked) → N → fetch → PIN/OTP → pay.

**Silkbank** — App: Bill Payments → Bill Payment → type kuickpay → New Consumer Number → N + name → account or card → PIN → pay.
Internet: Bill Payment → kuickpay → N → fetch → PIN/OTP → pay.

**Soneri** (setup) — App and Internet: Payments / Bill Payments → Add Bill/Payee → type Utility, name KuickPay → N → PIN/OTP if asked → pay.

**Bank Makramah (BML)** — App: Payments & Transfers → Payment → Payment to Non-Beneficiary → KUICKPAY → company KUICKPAY → N → Confirm → code/OTP → Confirm.
Internet: Bill Payments → type KUICKPAY, company KUICKPAY → N → Get Bill → pay.
ATM: Bill Payment → KUICKPAY → your school, or KUICKPAY if not listed → N → pay.

**UBL** — App: Payments → Government & Online Payments → Online Payments → Kuickpay → N → Review → OTP if asked → Pay.
Internet: My Payments → Business Payments → find KuickPay under Other Payments → N → Display Detail → Pay → OTP.
ATM: Bill Payments → Others → KUICKPAY → New Bill → N → pay.
UBL Omni agent: tell the agent "Kuickpay", show N, pay cash.

**Standard Chartered** — ATM only: Utility Bill Payment → Kuickpay → N → pay.

**TCS Express Centre** — tell the counter "Kuickpay", show the voucher or SMS with N, pay cash.

## Build notes (2026-12-01)

- Data: `frontend/src/data/kuickpayPayGuide.json`, 30 partner entries (bank branches and agents sit under their bank's or wallet's `counter` way, so 37 places in all). Copy: `mobile/constants/kuickpayPayGuide.json`.
- One step was added beyond Kuickpay's text: for Bank of Khyber, Kuickpay's steps stop at "bill added"; the guide adds "choose the saved bill and pay".
- Web: `src/components/kuickpay/KuickpayPayGuide.jsx` + `payGuide.js`; "How to pay" button and modal in `KuickpayBillCard.jsx`. The app's shared `Modal` keeps its usual phone gutter rather than going full screen.
- Landing: block `#how-to-pay` in `FeePayments.astro` (EN + UR home), pages `/pay` and `/ur/pay`, footer link "How to Pay Fees". The landing Tailwind config now scans the shared files and uses `darkMode: 'class'`, so a phone in dark mode does not darken the shared panels.
- Mobile: `components/finance/KuickpayPayGuideSheet.tsx`, `services/kuickpayPayGuide.ts`, button in `components/parent/KuickpayBillCard.tsx`. English only on the phone; it does not remember the last bank.
- User guide: student "My Fees" step and the parent "Fees" info box (which still said online payment was not available) now mention the button.
- Tests: `kuickpayPayGuideData.test.js`, `KuickpayPayGuide.test.jsx`, a case in `KuickpayBillCard.test.jsx`, and mobile `kuickpayPayGuide.test.ts`.
