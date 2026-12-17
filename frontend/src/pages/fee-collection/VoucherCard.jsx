import DigitalStamp from './DigitalStamp'
import QrCode from './QrCode'
import { SHOW_DEFAULTS } from './voucherSettings'

const money = (v) => Number(v || 0).toLocaleString()

/**
 * One student's voucher as the PDF prints it, for the print preview and the sample on the Finance
 * settings tab. The PDF itself is drawn by the server (finance/vouchers.py); keep the two alike.
 */
export default function VoucherCard({ v, data, copyLabel = 'SCHOOL COPY' }) {
  const show = { ...SHOW_DEFAULTS, ...data.show }
  const discount = Number(v.discount || 0)
  const paid = Number(v.paid || 0)
  const kuickpayOn = !!(v.kuickpay_on ?? data.kuickpay?.enabled)
  const accounts = data.accounts || []
  const hasBox = accounts.length > 0 || !!v.kuickpay_number || kuickpayOn
  return (
    <div className="rounded border border-gray-300 bg-white p-3 text-xs text-gray-800">
      <div className="flex items-start justify-between gap-2">
        <div className="flex min-w-0 items-start gap-2">
          {show.logo && data.logo && <img src={data.logo} alt="School logo" className="h-9 w-9 shrink-0 object-contain" />}
          <div className="min-w-0">
            <p className="text-sm font-bold">{data.school_name}</p>
            <p className="text-gray-500">Fee Voucher - {v.month_label}</p>
            {show.contact && data.contact && <p className="text-[10px] text-gray-500">{data.contact}</p>}
          </div>
        </div>
        <span className="shrink-0 rounded border border-gray-700 px-1.5 py-0.5 text-[10px] font-bold">{copyLabel}</span>
      </div>
      <div className="mt-2 grid grid-cols-2 gap-x-3 border-t pt-1">
        <p>Voucher #: <b>{v.voucher_number}</b></p><p>Due date: <b>{v.due_date}</b></p>
        <p>Student: <b>{v.student_name}</b></p><p>Class: <b>{v.class_label}</b></p>
        {show.parent_name && v.parent_name && <p className="col-span-2">Father/Guardian: <b>{v.parent_name}</b></p>}
      </div>
      <div className="relative mt-2">
        {data.stamp && <DigitalStamp stamp={data.stamp} className="absolute left-[62%] top-1/2 h-24 w-24 -translate-x-1/2 -translate-y-1/2" />}
        <table className="relative w-full">
          <tbody>
            {v.lines.map((l) => (
              <tr key={l.label}><td>{l.label}</td><td className="text-right">{money(l.amount)}</td></tr>
            ))}
            <tr className="border-t"><td>Current charges</td><td className="text-right">{money(v.current_total)}</td></tr>
            {discount > 0 && <tr><td>Less: discount</td><td className="text-right">-{money(discount)}</td></tr>}
            <tr><td>Previous unpaid</td><td className="text-right">{money(v.previous_unpaid)}</td></tr>
            {paid > 0 && <tr><td>Less: already paid</td><td className="text-right">-{money(paid)}</td></tr>}
            <tr className="text-sm font-bold"><td>Total payable</td><td className="text-right">{money(v.total_payable)}</td></tr>
          </tbody>
        </table>
      </div>
      <div className={`mt-2 flex gap-2 ${accounts.length > 1 ? 'flex-col' : 'flex-wrap'}`}>
        {(v.kuickpay_number || kuickpayOn) && (
          <div className="min-w-[8.25rem] flex-1 rounded border p-1.5">
            <p className="font-semibold">Pay via Kuickpay</p>
            {v.kuickpay_number
              ? <p className="break-all text-sm font-bold">{v.kuickpay_number}</p>
              : <p>Kuickpay number not available yet. Ask the school office.</p>}
          </div>
        )}
        {accounts.map((a) => (
          <div key={a.id} className="flex min-w-[11rem] flex-[1.8] items-start gap-2 rounded border p-1.5">
            <div className="min-w-0 flex-1 break-words">
              <p className="font-semibold">{a.title}</p>
              {a.lines.map((line) => <p key={line}>{line}</p>)}
            </div>
            {a.qr && <QrCode rows={a.qr} className="h-14 w-14 shrink-0" />}
          </div>
        ))}
        {!hasBox && (
          <div className="flex-1 rounded border p-1.5">
            <p className="font-semibold">Payment</p>
            <p>Pay at the school accounts office.</p>
          </div>
        )}
      </div>
      {data.transfer_line && <p className="mt-1 break-words text-[11px] font-semibold">{data.transfer_line}</p>}
      {data.note && <p className="mt-1 break-words italic text-gray-500">{data.note}</p>}
      <div className="mt-1 flex items-end justify-between gap-2 text-[10px]">
        <p>Please pay by {v.due_date}.{data.office_line && hasBox ? ' You can also pay at the office.' : ''}</p>
        {data.stamp && <p className="shrink-0">No signature or stamp needed</p>}
        {show.signature && !data.stamp && <p className="shrink-0 border-t border-gray-700 pl-4">Signature / Stamp</p>}
      </div>
    </div>
  )
}
