import { useMemo, useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { hrApi } from '../../services/api'
import { useToast } from '../../components/Toast'
import Spinner from '../../components/ui/Spinner'
import Modal from '../../components/ui/Modal'
import { TONE } from '../../components/ui/statusTones'
import CardGrid from '../../components/cards/CardGrid'
import RecordCard from '../../components/cards/RecordCard'
import { schoolYMD } from '../../utils/schoolTime'

const CELLS = {
  PRESENT: { letter: 'P', label: 'Present', cls: TONE.success },
  ABSENT: { letter: 'A', label: 'Absent', cls: TONE.danger },
  LATE: { letter: 'L', label: 'Late', cls: TONE.warning },
  HALF_DAY: { letter: 'H', label: 'Half day', cls: TONE.orange },
  ON_LEAVE: { letter: 'V', label: 'On leave', cls: TONE.info },
  OFF: { letter: '', label: 'Off day', cls: TONE.neutral },
  UNMARKED: { letter: '·', label: 'Not marked', cls: 'text-gray-400' },
  FUTURE: { letter: '', label: '', cls: '' },
  NOT_EMPLOYED: { letter: '–', label: 'Not employed', cls: 'text-gray-300' },
}
const LEGEND = ['PRESENT', 'ABSENT', 'LATE', 'HALF_DAY', 'ON_LEAVE', 'OFF', 'UNMARKED']
const TOTALS = [
  ['present', 'Present', 'text-green-700'],
  ['absent', 'Absent', 'text-red-700'],
  ['late', 'Late', 'text-amber-700'],
  ['half_day', 'Half day', 'text-orange-700'],
  ['on_leave', 'On leave', 'text-blue-700'],
  ['unmarked', 'Not marked', 'text-gray-600'],
]
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

const pct = (v) => (v == null ? '—' : `${v}%`)
const pad = (n) => String(n).padStart(2, '0')

function Change({ value }) {
  if (value == null) return <span className="text-gray-400">—</span>
  if (value === 0) return <span className="text-gray-500">0</span>
  const up = value > 0
  return <span className={`font-medium ${up ? 'text-green-700' : 'text-red-700'}`}>{up ? '▲' : '▼'} {Math.abs(value)}</span>
}

function PersonMonth({ row, data }) {
  const details = Object.fromEntries(row.details.map((d) => [Number(d.date.slice(8)), d]))
  const lead = new Date(data.year, data.month - 1, 1).getDay()
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-3 sm:grid-cols-6 gap-2 text-center">
        {TOTALS.map(([key, label, cls]) => (
          <div key={key} className="bg-gray-50 rounded-lg p-2">
            <p className={`text-lg font-bold ${cls}`}>{row[key]}</p>
            <p className="text-xs text-gray-500">{label}</p>
            {row.previous?.[key] != null && <p className="text-[10px] text-gray-400">last month {row.previous[key]}</p>}
          </div>
        ))}
      </div>
      <p className="text-sm text-gray-600">
        Attendance {pct(row.attendance_rate)} of {row.working_days} working days. {data.previous_label}: {pct(row.previous_rate)}
      </p>
      <div className="grid grid-cols-7 gap-1 text-center">
        {WEEKDAYS.map((d) => <div key={d} className="text-xs text-gray-500">{d}</div>)}
        {Array.from({ length: lead }, (_, i) => <div key={`blank${i}`} />)}
        {row.cells.map((cell, i) => {
          const c = CELLS[cell]
          const d = details[i + 1]
          return (
            <div key={i} title={[c.label, d?.notes].filter(Boolean).join(': ')} className={`rounded-lg p-1 min-h-[52px] ${c.cls}`}>
              <div className="text-[10px] opacity-70">{i + 1}</div>
              <div className="text-sm font-semibold">{cell === 'OFF' ? 'Off' : c.letter}</div>
              {d?.check_in && <div className="text-[9px] leading-tight">{d.check_in}</div>}
            </div>
          )
        })}
      </div>
      {row.details.length > 0 && (
        <div>
          <p className="text-sm font-medium text-gray-900 mb-1">Times and notes</p>
          <ul className="divide-y divide-gray-100 text-sm">
            {row.details.map((d) => (
              <li key={d.date} className="py-1.5 flex flex-wrap gap-x-4">
                <span className="text-gray-500 w-24">{d.date}</span>
                <span>In {d.check_in || '—'} · Out {d.check_out || '—'}</span>
                {d.notes && <span className="text-gray-600">{d.notes}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

/** The whole month for every staff member, compared with the month before. */
export default function StaffAttendanceMonth() {
  const { showError } = useToast()
  const now = schoolYMD()
  const [ym, setYm] = useState({ year: now.year, month: now.month })
  const [department, setDepartment] = useState('')
  const [search, setSearch] = useState('')
  const [openId, setOpenId] = useState(null)
  const [exporting, setExporting] = useState('')

  const { data, isLoading, isError, isPlaceholderData, refetch } = useQuery({
    queryKey: ['hrAttendanceMonth', ym.year, ym.month],
    queryFn: async () => (await hrApi.getStaffAttendanceMonth(ym)).data,
    placeholderData: keepPreviousData,
  })

  const departments = useMemo(
    () => [...new Map((data?.staff || []).filter((r) => r.department).map((r) => [r.department, r.department_name]))]
      .sort((a, b) => a[1].localeCompare(b[1])),
    [data],
  )
  const rows = useMemo(() => {
    const term = search.trim().toLowerCase()
    return (data?.staff || []).filter((r) =>
      (!department || String(r.department) === department)
      && (!term || `${r.name} ${r.employee_id || ''}`.toLowerCase().includes(term)))
  }, [data, department, search])

  const atCurrent = ym.year === now.year && ym.month === now.month
  const step = (delta) => setYm((p) => {
    const index = p.year * 12 + (p.month - 1) + delta
    return { year: Math.floor(index / 12), month: (index % 12) + 1 }
  })

  const download = async (file) => {
    setExporting(file)
    try {
      const params = { ...ym, file, ...(department && { department }), ...(search.trim() && { search: search.trim() }) }
      const res = await hrApi.exportStaffAttendanceMonth(params)
      const url = window.URL.createObjectURL(new Blob([res.data]))
      const link = document.createElement('a')
      link.href = url
      link.download = `staff-attendance-${ym.year}-${pad(ym.month)}.${file}`
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.URL.revokeObjectURL(url)
    } catch {
      showError('Could not make the file. Please try again.')
    }
    setExporting('')
  }

  const open = rows.find((r) => r.staff_member === openId)
  const label = new Date(ym.year, ym.month - 1).toLocaleString('en-GB', { month: 'long', year: 'numeric' })

  return (
    <>
      <div className="card mb-4 flex flex-col lg:flex-row lg:items-center gap-3">
        <div className="flex items-center justify-center gap-2">
          <button onClick={() => step(-1)} aria-label="Previous month" className="px-3 py-1.5 bg-gray-100 rounded-lg hover:bg-gray-200 text-sm">&larr;</button>
          <span className="text-sm font-medium text-gray-900 min-w-[140px] text-center">{label}</span>
          <button onClick={() => step(1)} disabled={atCurrent} aria-label="Next month" className="px-3 py-1.5 bg-gray-100 rounded-lg hover:bg-gray-200 text-sm disabled:opacity-40">&rarr;</button>
        </div>
        <select value={department} onChange={(e) => setDepartment(e.target.value)} aria-label="Department" className="input lg:w-48">
          <option value="">All departments</option>
          {departments.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>
        <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search name or ID" aria-label="Search name or ID" className="input lg:w-56" />
        <div className="flex gap-2 lg:ml-auto">
          {['pdf', 'xlsx'].map((file) => (
            <button key={file} onClick={() => download(file)} disabled={!!exporting || !rows.length} className="btn btn-secondary text-sm flex-1 lg:flex-none disabled:opacity-50">
              {exporting === file ? 'Preparing…' : file === 'pdf' ? 'PDF' : 'Excel'}
            </button>
          ))}
        </div>
      </div>

      {isLoading ? (
        <div className="text-center py-12"><Spinner size="md" className="mx-auto" /></div>
      ) : isError ? (
        <div className="card text-center py-8">
          <p className="text-red-600 mb-3">Could not load this month.</p>
          <button onClick={() => refetch()} className="btn btn-secondary text-sm">Try again</button>
        </div>
      ) : rows.length === 0 ? (
        <div className="card text-center py-8 text-gray-500">No staff members to show for this month.</div>
      ) : (
        <div className={isPlaceholderData ? 'opacity-50 pointer-events-none' : ''}>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mb-4 text-center">
            {[
              ['School attendance', pct(data.totals.attendance_rate)],
              [data.previous_label, pct(data.totals.previous_rate)],
              ['Change', <Change key="c" value={data.totals.rate_change} />],
              ['Days not marked', data.totals.unmarked],
            ].map(([name, value]) => (
              <div key={name} className="card !p-3">
                <p className="text-lg font-bold text-gray-900">{value}</p>
                <p className="text-xs text-gray-500">{name}</p>
              </div>
            ))}
          </div>

          <div className="flex flex-wrap gap-x-4 gap-y-1 mb-3 text-xs text-gray-600">
            {LEGEND.map((key) => (
              <span key={key} className="flex items-center gap-1">
                <span className={`inline-block w-5 h-5 leading-5 text-center rounded ${CELLS[key].cls}`}>{CELLS[key].letter}</span>
                {CELLS[key].label}
              </span>
            ))}
          </div>

          <div className="hidden md:block overflow-x-auto bg-white rounded-xl shadow-sm border border-gray-200">
            <table className="min-w-full text-xs">
              <thead>
                <tr className="bg-gray-50 text-gray-500">
                  <th className="sticky left-0 z-10 bg-gray-50 px-3 py-2 text-left">Staff member</th>
                  {data.days.map((d) => (
                    <th key={d.day} className={`px-px py-2 text-center font-medium ${d.is_off ? 'bg-gray-100' : ''}`}>
                      <div>{d.day}</div><div className="text-[10px] opacity-70">{d.weekday[0]}</div>
                    </th>
                  ))}
                  {['P', 'A', 'L', 'H', 'V'].map((h) => <th key={h} className="px-1 py-2 text-center">{h}</th>)}
                  <th className="px-2 py-2 text-center">Rate</th>
                  <th className="px-2 py-2 text-center">vs last month</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {rows.map((r) => (
                  <tr key={r.staff_member}>
                    <td className="sticky left-0 z-10 bg-white px-3 py-1.5">
                      <button onClick={() => setOpenId(r.staff_member)} className="text-left font-medium text-primary-700 hover:underline whitespace-nowrap">{r.name}</button>
                    </td>
                    {r.cells.map((cell, i) => (
                      <td key={i} className="px-px py-1 text-center">
                        <span title={CELLS[cell].label} className={`inline-block w-[22px] h-6 leading-6 rounded font-semibold align-middle ${CELLS[cell].cls}`}>{CELLS[cell].letter}</span>
                      </td>
                    ))}
                    {TOTALS.slice(0, 5).map(([key, , cls]) => <td key={key} className={`px-1 text-center font-semibold ${cls}`}>{r[key]}</td>)}
                    <td className="px-2 text-center font-bold text-gray-900">{pct(r.attendance_rate)}</td>
                    <td className="px-2 text-center whitespace-nowrap"><Change value={r.rate_change} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="md:hidden">
            <CardGrid>
              {rows.map((r) => (
                <RecordCard
                  key={r.staff_member}
                  title={r.name}
                  meta={[r.employee_id, r.department_name].filter(Boolean).join(' · ')}
                  status={<span className="text-sm font-bold text-gray-900">{pct(r.attendance_rate)}</span>}
                  onClick={() => setOpenId(r.staff_member)}
                  actions={[{ label: 'View month', onClick: () => setOpenId(r.staff_member) }]}
                >
                  <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs">
                    {TOTALS.slice(0, 5).map(([key, name, cls]) => <span key={key} className={cls}>{name} {r[key]}</span>)}
                  </div>
                  <div className="text-xs text-gray-500">vs last month: <Change value={r.rate_change} /></div>
                </RecordCard>
              ))}
            </CardGrid>
          </div>
        </div>
      )}

      {open && (
        <Modal open onClose={() => setOpenId(null)} title={`${open.name} · ${data.label}`} size="2xl">
          <PersonMonth row={open} data={data} />
        </Modal>
      )}
    </>
  )
}
