import { useQuery } from '@tanstack/react-query'
import { financeApi } from '../../services/api'

const fmt = (v) => (v ? new Date(v).toLocaleString() : '—')

function Pill({ ok, yes = 'Yes', no = 'No' }) {
  return (
    <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${ok ? 'bg-green-100 text-green-700' : 'bg-gray-100 text-gray-600'}`}>
      {ok ? yes : no}
    </span>
  )
}

function Table({ head, rows, empty }) {
  if (!rows.length) return <p className="text-sm text-gray-500">{empty}</p>
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full text-sm">
        <thead>
          <tr className="text-left text-gray-500 border-b">{head.map((h) => <th key={h} className="py-2 pr-4 font-medium">{h}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b last:border-0">{r.map((c, j) => <td key={j} className="py-2 pr-4 whitespace-nowrap">{c}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// Read-only on purpose: go-live (enabling a PROD biller) stays in Django admin.
export default function KuickpayTab() {
  const { data, isLoading, isError } = useQuery({
    queryKey: ['kuickpayPlatformStatus'],
    queryFn: () => financeApi.getKuickpayStatus(),
    refetchInterval: 60 * 1000,
  })
  if (isLoading) return <p className="text-sm text-gray-500">Loading…</p>
  if (isError || !data?.data) return <p className="text-sm text-red-600">Could not load Kuickpay status.</p>

  const { settings, endpoints, billers, mappings, summary, recent_transactions: txns, recent_callbacks: logs } = data.data
  const stats = [
    ['Last request from Kuickpay', fmt(summary.last_request_at)],
    ['Failed logins', summary.failed_logins],
    ['Suspended bills', summary.suspended_bills],
    ['Payments needing attention', summary.transactions_needing_attention],
    ['Urgent payments', summary.urgent_transactions],
  ]

  return (
    <div className="space-y-6">
      <div className="card">
        <h2 className="text-lg font-semibold text-gray-900 mb-3">Connection</h2>
        <div className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
          <span>Integration enabled: <Pill ok={settings.enabled} /></span>
          <span>Credentials set: <Pill ok={settings.credentials_set} /></span>
          <span>Amount unit: <strong>{settings.amount_unit || 'not set (payments refused)'}</strong></span>
          <span>Time zone: <strong>{settings.timezone}</strong></span>
          <span>HTTPS required: <Pill ok={settings.require_https} /></span>
        </div>
        <p className="text-xs text-gray-500 mt-3">URLs for Kuickpay: {endpoints.join(' and ')}. Credentials are never shown; change them in Render.</p>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        {stats.map(([label, value]) => (
          <div key={label} className="card"><p className="text-xs text-gray-500">{label}</p><p className="text-lg font-bold text-gray-900">{value}</p></div>
        ))}
      </div>

      <div className="card">
        <h2 className="text-lg font-semibold text-gray-900 mb-3">Billers</h2>
        <Table
          empty="No billers yet. Add one in Django admin."
          head={['Name', 'Prefix', 'Mode', 'Length', 'Schools', 'Open bills', 'Enabled']}
          rows={billers.map((b) => [b.name, b.prefix, b.mode, b.consumer_number_length ?? 'not set', b.schools, b.open_bills, <Pill key={b.id} ok={b.is_enabled} />])}
        />
      </div>

      <div className="card">
        <h2 className="text-lg font-semibold text-gray-900 mb-3">School mappings</h2>
        <Table
          empty="No schools mapped yet."
          head={['School', 'Biller', 'Settlement account', 'Due day', 'Enabled']}
          rows={mappings.map((m) => [m.school, m.biller, m.settlement_account, m.due_day, <Pill key={m.id} ok={m.is_enabled} />])}
        />
      </div>

      <div className="card">
        <h2 className="text-lg font-semibold text-gray-900 mb-3">Recent payments</h2>
        <Table
          empty="No payments received yet."
          head={['Received', 'Consumer no.', 'Auth ID', 'Amount', 'Status', 'Reason']}
          rows={txns.map((t) => [fmt(t.received_at), t.consumer_number, t.tran_auth_id, t.amount, t.urgent ? `${t.status} (urgent)` : t.status, t.reason || '—'])}
        />
      </div>

      <div className="card">
        <h2 className="text-lg font-semibold text-gray-900 mb-3">Recent requests from Kuickpay</h2>
        <Table
          empty="No requests received yet."
          head={['Received', 'Endpoint', 'Login', 'Consumer no.', 'Result', 'HTTP', 'ms']}
          rows={logs.map((c) => [fmt(c.received_at), c.endpoint, <Pill key={c.id} ok={c.auth_ok} yes="OK" no="Failed" />, c.consumer_number || '—', c.result_code || '—', c.http_status ?? '—', c.latency_ms ?? '—'])}
        />
      </div>
    </div>
  )
}
