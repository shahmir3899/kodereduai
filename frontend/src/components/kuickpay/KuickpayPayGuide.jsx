import { useEffect, useMemo, useState } from 'react'
import CopyableNumber from '../CopyableNumber'
import {
  GUIDE, METHODS, SAMPLE_NUMBER, channelsFor, displayName, findPartner, partnersFor, splitOnNumber,
} from './payGuide'

/**
 * Step-by-step help for paying a Kuickpay bill from the parent's own bank, wallet, ATM or a cash counter.
 * Used on the landing site (sample number) and on the parent/student fee pages (the child's real number).
 * It must not use app context, React Query or the API: the landing site imports it as a plain island.
 */

const STORE_KEY = 'kuickpayPayGuide.last'

const TEXT = {
  en: {
    how: 'How do you want to pay?',
    methods: { bank: 'Bank app', wallet: 'Wallet app', atm: 'ATM', counter: 'Cash at a counter' },
    choose: { bank: 'Choose your bank', wallet: 'Choose your wallet', atm: 'Choose your bank', counter: 'Choose where to pay' },
    search: 'Search',
    none: 'Nothing matches. Look for Kuickpay under Bill Payment in your bank app.',
    change: 'Change',
    pick: 'Pick your bank to see the steps.',
    channels: { app: 'Mobile app', web: 'Internet banking', atm: 'ATM', counter: 'Counter' },
    setup: 'One-time setup: the first time, you add the bill to your app, then pay it. Next month you only pick the saved bill and enter the new number.',
    number: 'Consumer number',
    sample: 'Your number is printed on the fee voucher.',
    amount: 'Amount to pay',
    tipsTitle: 'Good to know',
    tips: [
      "Can't find Kuickpay? Look under 'Others', 'Education' or 'Utility', or search for 'Kuickpay'.",
      'You get an SMS when the payment goes through. The school sees it in its records by itself.',
      "Each month's bill has a new number. Last month's number stops working.",
    ],
    checked: (date) => `Steps checked on ${date}. Bank apps change; if a screen looks different, see`,
    source: "Kuickpay's own guide",
  },
  ur: {
    how: 'آپ کیسے ادائیگی کرنا چاہتے ہیں؟',
    methods: { bank: 'بینک ایپ', wallet: 'والٹ ایپ', atm: 'اے ٹی ایم', counter: 'کاؤنٹر پر نقد' },
    choose: { bank: 'اپنا بینک چُنیں', wallet: 'اپنا والٹ چُنیں', atm: 'اپنا بینک چُنیں', counter: 'ادائیگی کی جگہ چُنیں' },
    search: 'تلاش کریں',
    none: 'کچھ نہیں ملا۔ اپنی بینک ایپ میں Bill Payment کے اندر Kuickpay دیکھیں۔',
    change: 'تبدیل کریں',
    pick: 'طریقہ دیکھنے کے لیے اپنا بینک چُنیں۔',
    channels: { app: 'موبائل ایپ', web: 'انٹرنیٹ بینکنگ', atm: 'اے ٹی ایم', counter: 'کاؤنٹر' },
    setup: 'ایک بار کا کام: پہلی بار بل کو ایپ میں شامل کریں، پھر ادائیگی کریں۔ اگلے مہینے صرف محفوظ بل چُنیں اور نیا نمبر لکھیں۔',
    number: 'کنزیومر نمبر',
    sample: 'آپ کا نمبر فیس واؤچر پر چھپا ہوتا ہے۔',
    amount: 'قابلِ ادا رقم',
    tipsTitle: 'یاد رکھیں',
    tips: [
      "کوئیک پے نہیں مل رہا؟ 'Others'، 'Education' یا 'Utility' میں دیکھیں، یا 'Kuickpay' تلاش کریں۔",
      'ادائیگی ہونے پر آپ کو SMS آتا ہے۔ اسکول کے ریکارڈ میں یہ خود بخود درج ہو جاتی ہے۔',
      'ہر مہینے کے بل کا نیا نمبر ہوتا ہے۔ پچھلے مہینے کا نمبر بند ہو جاتا ہے۔',
    ],
    checked: (date) => `یہ طریقے ${date} کو چیک کیے گئے۔ بینک ایپس بدلتی رہتی ہیں؛ اسکرین مختلف لگے تو دیکھیں`,
    source: 'کوئیک پے کی اپنی گائیڈ',
  },
}

function readLast() {
  try { return JSON.parse(localStorage.getItem(STORE_KEY) || 'null') } catch { return null }
}
function saveLast(value) {
  try { localStorage.setItem(STORE_KEY, JSON.stringify(value)) } catch { /* private window or blocked storage */ }
}

// Bank menu names stay in English inside Urdu steps. Two of them in one sentence ('Bills & Top up' ...
// 'Add Bills & Mobile Number') get their words shuffled by the browser's right-to-left ordering, so
// each quoted name is isolated as its own left-to-right run.
function withLabels(text) {
  return text.split(/('[^']+')/).map((part, i) => (i % 2 ? <bdi key={i} dir="ltr">{part}</bdi> : part))
}

function formatChecked(iso, lang) {
  const d = new Date(`${iso}T00:00:00`)
  return d.toLocaleDateString(lang === 'ur' ? 'ur-PK' : 'en-GB', { day: 'numeric', month: 'long', year: 'numeric' })
}

export default function KuickpayPayGuide({ consumerNumber, amount, lang = 'en', className = '' }) {
  const t = TEXT[lang] || TEXT.en
  const isUr = lang === 'ur'
  const number = consumerNumber || SAMPLE_NUMBER

  const [method, setMethod] = useState('bank')
  const [partnerId, setPartnerId] = useState(null)
  const [channel, setChannel] = useState(null)
  const [query, setQuery] = useState('')

  // A returning parent sees their own bank straight away. Read after mount: the landing page is
  // pre-rendered without a browser, so the first render must not depend on storage.
  useEffect(() => {
    const last = readLast()
    const partner = last && findPartner(last.partnerId)
    if (partner && METHODS.some((m) => m.id === last.method) && channelsFor(partner, last.method).length) {
      setMethod(last.method)
      setPartnerId(partner.id)
    }
  }, [])

  const partners = useMemo(() => partnersFor(method, query), [method, query])
  const partner = partnerId ? findPartner(partnerId) : null
  const available = partner ? channelsFor(partner, method) : []
  const activeChannel = available.includes(channel) ? channel : available[0]
  const flow = partner && activeChannel ? partner.channels[activeChannel] : null

  const chooseMethod = (id) => {
    setMethod(id)
    setQuery('')
    // Keep the bank if it also works the new way (HBL app -> HBL ATM); otherwise ask again.
    if (!(partner && channelsFor(partner, id).length)) setPartnerId(null)
    setChannel(null)
  }

  const choosePartner = (id) => {
    setPartnerId(id)
    setChannel(null)
    saveLast({ method, partnerId: id })
  }

  return (
    <div
      dir={isUr ? 'rtl' : 'ltr'}
      lang={lang}
      className={`rounded-2xl border border-gray-200 bg-white text-gray-800 dark:border-gray-700 dark:bg-gray-800 dark:text-gray-100 ${className}`}
      data-testid="kuickpay-pay-guide"
    >
      <div className="border-b border-gray-100 p-4 sm:p-5 dark:border-gray-700">
        <p className="mb-3 text-sm font-semibold">{t.how}</p>
        <div className="-mx-1 flex gap-2 overflow-x-auto px-1 pb-1" role="tablist">
          {METHODS.map((m) => (
            <button
              key={m.id}
              type="button"
              role="tab"
              aria-selected={method === m.id}
              onClick={() => chooseMethod(m.id)}
              className={`min-h-[40px] whitespace-nowrap rounded-full border px-4 text-sm font-medium transition-colors ${
                method === m.id
                  ? 'border-violet-600 bg-violet-600 text-white'
                  : 'border-gray-300 text-gray-700 hover:border-violet-400 dark:border-gray-600 dark:text-gray-200'
              }`}
            >
              {t.methods[m.id]}
            </button>
          ))}
        </div>
      </div>

      <div className="grid md:grid-cols-[17rem_1fr]">
        {/* Partner list. On a phone it folds to one line once a bank is chosen, so the steps stay in view. */}
        <div className={`border-gray-100 p-4 sm:p-5 dark:border-gray-700 md:border-e ${partner ? 'hidden md:block' : ''}`}>
          <p className="mb-2 text-sm font-semibold">{t.choose[method]}</p>
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t.search}
            aria-label={t.search}
            className="mb-3 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:border-violet-500 focus:outline-none dark:border-gray-600 dark:bg-gray-900"
          />
          {partners.length === 0 ? (
            <p className="text-sm text-gray-500 dark:text-gray-400">{t.none}</p>
          ) : (
            <ul className="grid max-h-80 grid-cols-2 gap-2 overflow-y-auto md:grid-cols-1">
              {partners.map((p) => (
                <li key={p.id}>
                  <button
                    type="button"
                    onClick={() => choosePartner(p.id)}
                    aria-pressed={p.id === partnerId}
                    className={`min-h-[44px] w-full rounded-lg border px-3 py-2 text-start text-sm font-medium transition-colors ${
                      p.id === partnerId
                        ? 'border-violet-500 bg-violet-50 text-violet-800 dark:bg-violet-900/30 dark:text-violet-200'
                        : 'border-gray-200 hover:border-violet-300 dark:border-gray-600'
                    }`}
                  >
                    {displayName(p, method, lang)}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="p-4 sm:p-5">
          {!flow ? (
            <p className="text-sm text-gray-500 dark:text-gray-400">{t.pick}</p>
          ) : (
            <>
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-base font-bold">{displayName(partner, method, lang)}</h3>
                <button
                  type="button"
                  onClick={() => setPartnerId(null)}
                  className="min-h-[36px] rounded-lg border border-gray-300 px-3 text-xs font-medium md:hidden dark:border-gray-600"
                >
                  {t.change}
                </button>
              </div>

              {available.length > 1 && (
                <div className="mb-4 inline-flex rounded-lg border border-gray-200 p-0.5 dark:border-gray-600" role="tablist">
                  {available.map((c) => (
                    <button
                      key={c}
                      type="button"
                      role="tab"
                      aria-selected={c === activeChannel}
                      onClick={() => setChannel(c)}
                      className={`min-h-[36px] rounded-md px-3 text-xs font-medium ${
                        c === activeChannel ? 'bg-gray-900 text-white dark:bg-white dark:text-gray-900' : 'text-gray-600 dark:text-gray-300'
                      }`}
                    >
                      {t.channels[c]}
                    </button>
                  ))}
                </div>
              )}

              {flow.setupFirst && (
                <p className="mb-4 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:bg-amber-900/30 dark:text-amber-100" data-testid="setup-note">
                  {t.setup}
                </p>
              )}

              <ol className="space-y-3">
                {flow.steps.map((step, i) => {
                  const [before, , after] = splitOnNumber(step[lang] || step.en)
                  return (
                    <li
                      key={i}
                      className={`flex gap-3 ${step.number ? 'rounded-xl border-2 border-violet-300 bg-violet-50 p-3 dark:border-violet-700 dark:bg-violet-900/20' : ''}`}
                    >
                      <span className="flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full bg-violet-100 text-xs font-bold text-violet-700 dark:bg-violet-900/50 dark:text-violet-200">
                        {(i + 1).toLocaleString(isUr ? 'ur-PK' : 'en')}
                      </span>
                      <div className="min-w-0 flex-1 text-sm leading-relaxed">
                        {after === undefined ? withLabels(before) : (
                          <>{withLabels(before)}<bdi dir="ltr" className="font-mono font-semibold">{number}</bdi>{withLabels(after)}</>
                        )}
                        {step.number && (
                          <div className="mt-2" dir="ltr">
                            {consumerNumber ? (
                              <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                                <CopyableNumber value={consumerNumber} textClassName="text-lg font-semibold text-gray-900 dark:text-white" />
                                {amount ? <span className="text-xs text-gray-600 dark:text-gray-300" dir={isUr ? 'rtl' : 'ltr'}>{t.amount}: <b>{amount}</b></span> : null}
                              </div>
                            ) : (
                              <p className="text-xs text-gray-600 dark:text-gray-300" dir={isUr ? 'rtl' : 'ltr'}>{t.sample}</p>
                            )}
                          </div>
                        )}
                      </div>
                    </li>
                  )
                })}
              </ol>
            </>
          )}

          <div className="mt-6 rounded-xl bg-gray-50 p-4 dark:bg-gray-900/40">
            <p className="mb-2 text-sm font-semibold">{t.tipsTitle}</p>
            <ul className="list-disc space-y-1 ps-5 text-xs leading-relaxed text-gray-600 dark:text-gray-300">
              {t.tips.map((tip) => <li key={tip}>{withLabels(tip)}</li>)}
            </ul>
          </div>
          <p className="mt-3 text-[11px] text-gray-500 dark:text-gray-400">
            {t.checked(formatChecked(GUIDE.checked, lang))}{' '}
            <a href={GUIDE.source} target="_blank" rel="noopener noreferrer" className="underline hover:text-violet-600">{t.source}</a>.
          </p>
        </div>
      </div>
    </div>
  )
}
