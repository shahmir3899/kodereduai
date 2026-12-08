import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import Badge from '../../components/ui/Badge'
import Button from '../../components/ui/Button'
import { TONE } from '../../components/ui/statusTones'
import { questionPaperApi, schoolsApi } from '../../services/api'
import { RecordCard, CardGrid } from '../../components/cards'
import { Empty, OpenSchoolLink, QueryError, TH, TableSkeleton } from './adminShared'

export default function OverviewTab() {
  const statsQuery = useQuery({ queryKey: ['platformStats'], queryFn: () => schoolsApi.getPlatformStats() })
  const demoQuery = useQuery({ queryKey: ['demoInsights'], queryFn: () => schoolsApi.getDemoInsights() })
  const pStats = statsQuery.data?.data || {}
  const demoStats = demoQuery.data?.data || {}

  if (statsQuery.isLoading) return <TableSkeleton rows={4} />
  if (statsQuery.isError) return <QueryError query={statsQuery} what="platform stats" />

  return (
    <div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 sm:gap-4 mb-6">
        <StatCard label="Active Schools" value={pStats.active_schools || 0} note={`${pStats.total_schools || 0} total`} />
        <StatCard label="Total Students" value={(pStats.total_students || 0).toLocaleString()} />
        <StatCard label="Total Users" value={pStats.total_users || 0} />
        <StatCard label="Uploads This Month" value={pStats.uploads_this_month || 0} />
      </div>

      <div className="card mb-6">
        <h3 className="text-base font-semibold text-gray-900 mb-3">Recent Activity (30 days)</h3>
        <div className="flex flex-wrap gap-x-6 gap-y-2 text-sm text-gray-600">
          <span className="flex items-center gap-2">
            {pStats.recent_schools || 0} new schools
            <TrendBadge current={pStats.recent_schools || 0} previous={pStats.previous_period_schools || 0} />
          </span>
          <span className="flex items-center gap-2">
            {pStats.recent_users || 0} new users
            <TrendBadge current={pStats.recent_users || 0} previous={pStats.previous_period_users || 0} />
          </span>
        </div>
        <p className="text-xs text-gray-400 mt-2">vs. {pStats.previous_period_schools || 0} schools / {pStats.previous_period_users || 0} users in the prior 30 days</p>
      </div>

      <PaperAiCard />

      {/* Demo Funnel — credential emails sent (landing page) vs. actual demo-school
          logins. Tier 1 only: shared demo credentials mean a login can't be tied
          back to the specific visitor who was emailed, so this reports funnel
          volume on each side, not per-visitor correlation. */}
      <div className="card mb-6">
        <h3 className="text-base font-semibold text-gray-900 mb-3">Demo Funnel</h3>
        {demoQuery.isError ? (
          <QueryError query={demoQuery} what="demo funnel" />
        ) : (
          <>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 sm:gap-4">
              <DemoFunnelStat label="Credential Emails Sent" total={demoStats.emails_sent_total} byWindow={demoStats.emails_sent_by_window} />
              <DemoFunnelStat label="Demo Logins" total={demoStats.logins_total} byWindow={demoStats.logins_by_window} />
            </div>
            {demoStats.logins_by_role?.length > 0 && (
              <div className="flex flex-wrap gap-2 mt-4">
                {demoStats.logins_by_role.map((r) => (
                  <span key={r.role || 'unknown'} className={`px-2 py-1 ${TONE.neutral} text-xs rounded-full font-medium`}>
                    {r.role || 'Unknown'}: {r.count}
                  </span>
                ))}
              </div>
            )}
          </>
        )}
      </div>

      {/* Credential emails and logins merged into one time-sorted feed so a superadmin
          can eyeball recent funnel activity. */}
      {(demoStats.recent_recipients?.length > 0 || demoStats.recent_logins?.length > 0) && (
        <div className="card mb-6">
          <h3 className="text-base font-semibold text-gray-900 mb-3">Recent Demo Activity</h3>
          <DemoActivityFeed recipients={demoStats.recent_recipients} logins={demoStats.recent_logins} />
        </div>
      )}

      {pStats.school_breakdown?.length > 0 && (
        <div className="card">
          <h3 className="text-base font-semibold text-gray-900 mb-4">School Breakdown</h3>
          <div className="sm:hidden">
            <CardGrid>
              {pStats.school_breakdown.map((s) => (
                <RecordCard
                  key={s.id}
                  title={s.name}
                  fields={[{ label: 'Students', value: s.student_count }, { label: 'Users', value: s.user_count }]}
                >
                  {s.subdomain && <OpenSchoolLink subdomain={s.subdomain} />}
                </RecordCard>
              ))}
            </CardGrid>
          </div>
          <div className="hidden sm:block overflow-x-auto">
            <table className="min-w-full divide-y divide-gray-200">
              <thead className="bg-gray-50">
                <tr><TH>School</TH><TH>Students</TH><TH>Users</TH><TH></TH></tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {pStats.school_breakdown.map((s) => (
                  <tr key={s.id} className="hover:bg-gray-50">
                    <td className="px-4 py-3 font-medium text-gray-900">{s.name}</td>
                    <td className="px-4 py-3 text-sm text-gray-900">{s.student_count}</td>
                    <td className="px-4 py-3 text-sm text-gray-900">{s.user_count}</td>
                    <td className="px-4 py-3 text-sm">{s.subdomain && <OpenSchoolLink subdomain={s.subdomain} />}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}

// The paper reading AI (Gemini) is prepaid: after Google refuses it, "Read with AI" is grey for an hour in every school.
function PaperAiCard() {
  const queryClient = useQueryClient()
  const status = useQuery({ queryKey: ['paperAiStatus'], queryFn: () => questionPaperApi.getPaperAiStatus() })
  const check = useMutation({
    mutationFn: () => questionPaperApi.checkPaperAi(),
    onSuccess: (res) => queryClient.setQueryData(['paperAiStatus'], res),
  })
  const available = status.data?.data?.available
  const detail = check.isError ? 'The check did not work. Please try again.' : check.data?.data?.detail
  return (
    <div className="card mb-6">
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="text-base font-semibold text-gray-900">Paper reading AI</h3>
        {available !== undefined && <Badge colors={available ? TONE.success : TONE.danger}>{available ? 'On' : 'Off'}</Badge>}
        <Button size="sm" variant="secondary" className="ml-auto" disabled={check.isPending} onClick={() => check.mutate()}>
          {check.isPending ? 'Checking...' : 'Check now'}
        </Button>
      </div>
      <p className="text-sm text-gray-500 mt-2" role="status">{detail || 'After a Gemini top-up, check here to turn "Read with AI" back on at once.'}</p>
    </div>
  )
}

function StatCard({ label, value, note }) {
  return (
    <div className="card">
      <p className="text-sm text-gray-500">{label}</p>
      <p className="text-2xl sm:text-3xl font-bold text-gray-900">{value}</p>
      {note && <p className="text-xs text-gray-400">{note}</p>}
    </div>
  )
}

function TrendBadge({ current, previous }) {
  if (current === 0 && previous === 0) return null
  const diff = current - previous
  const up = diff >= 0
  return (
    <span className={`inline-flex items-center gap-0.5 text-xs font-medium ${up ? 'text-green-600' : 'text-red-600'}`}>
      {up ? '▲' : '▼'} {diff >= 0 ? '+' : ''}{diff}
    </span>
  )
}

function DemoFunnelStat({ label, total, byWindow }) {
  return (
    <div>
      <p className="text-sm text-gray-500">{label}</p>
      <p className="text-2xl sm:text-3xl font-bold text-gray-900">{total || 0}</p>
      <p className="text-xs text-gray-400">
        {byWindow?.today || 0} today &middot; {byWindow?.last_3d || 0} last 3d &middot; {byWindow?.last_7d || 0} last 7d
      </p>
    </div>
  )
}

// Merges the two Tier-1 demo-funnel feeds (credential emails sent, demo logins)
// into one time-sorted list — there's no per-visitor link between the two
// (shared demo credentials), so each row is tagged by which side it came from.
function DemoActivityFeed({ recipients = [], logins = [] }) {
  const events = [
    ...recipients.map((r) => ({
      kind: 'email',
      at: r.created_at,
      label: `Email sent → ${r.name || 'Unknown'}${r.school ? ` (${r.school})` : ''}`,
    })),
    ...logins.map((l) => ({
      kind: 'login',
      at: l.created_at,
      label: `Login → ${l.username || 'unknown'} (${l.role || 'no role'})`,
    })),
  ].sort((a, b) => new Date(b.at) - new Date(a.at)).slice(0, 20)

  if (events.length === 0) return <Empty text="No demo activity yet." />

  return (
    <ul className="divide-y divide-gray-100">
      {events.map((e, i) => (
        <li key={i} className="py-2 flex items-center justify-between gap-3 text-sm">
          <span className="flex items-center gap-2 min-w-0">
            <span className={`px-2 py-0.5 rounded-full text-xs font-medium shrink-0 ${e.kind === 'email' ? TONE.info : TONE.success}`}>
              {e.kind === 'email' ? 'Email' : 'Login'}
            </span>
            <span className="text-gray-700 truncate">{e.label}</span>
          </span>
          <span className="text-xs text-gray-400 shrink-0">{new Date(e.at).toLocaleString()}</span>
        </li>
      ))}
    </ul>
  )
}
