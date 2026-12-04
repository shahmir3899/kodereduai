import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { reportsApi } from '../services/api'
import { downloadInstantReport } from '../utils/downloadReport'
import { useToast } from './Toast'

// View-only student progress report: the same data as the PDF, for every role
// (staff, parents, students). Assessments show as soon as a teacher saves them.

const pad = (n) => String(n).padStart(2, '0')

function periodOptions() {
  const now = new Date()
  const options = [{ value: 'year', label: 'Whole academic year' }]
  for (let i = 0; i < 12; i += 1) {
    const d = new Date(now.getFullYear(), now.getMonth() - i, 1)
    options.push({
      value: `${d.getFullYear()}-${pad(d.getMonth() + 1)}`,
      label: d.toLocaleString('en', { month: 'long', year: 'numeric' }),
    })
  }
  return options
}

export function periodParams(value) {
  if (!value || value === 'year') return {}
  const [y, m] = value.split('-').map(Number)
  const last = new Date(y, m, 0).getDate()
  return { date_from: `${y}-${pad(m)}-01`, date_to: `${y}-${pad(m)}-${pad(last)}` }
}

function Stars({ value }) {
  if (value == null) return <span className="text-gray-400">—</span>
  return (
    <span className="text-amber-500" aria-label={`${value} of 5`}>
      {'★'.repeat(value)}<span className="text-gray-300">{'★'.repeat(Math.max(0, 5 - value))}</span>
    </span>
  )
}

function Section({ title, children }) {
  return (
    <section className="rounded-2xl border border-gray-200 bg-white p-4 shadow-sm">
      <h3 className="mb-3 text-sm font-semibold uppercase tracking-wide text-gray-500">{title}</h3>
      {children}
    </section>
  )
}

function Ratings({ rows }) {
  return (
    <ul className="divide-y divide-gray-100 text-sm">
      {rows.map(([label, value]) => (
        <li key={label} className="flex items-center justify-between py-1.5">
          <span className="text-gray-700">{label}</span>
          <Stars value={value} />
        </li>
      ))}
    </ul>
  )
}

export default function StudentReportView({ studentId, studentName, academicYearId }) {
  const { showError } = useToast()
  const options = useMemo(periodOptions, [])
  const [period, setPeriod] = useState(options[1].value)
  const [downloading, setDownloading] = useState(false)
  const params = {
    student_id: studentId,
    ...(academicYearId ? { academic_year: academicYearId } : {}),
    ...periodParams(period),
  }

  const { data, isLoading, error } = useQuery({
    queryKey: ['studentReportView', studentId, academicYearId, period],
    queryFn: () => reportsApi.getStudentReport(params).then((r) => r.data),
    enabled: !!studentId,
  })

  const download = async () => {
    setDownloading(true)
    try {
      const { student_id, ...rest } = params
      await downloadInstantReport(
        { report_type: 'STUDENT_COMPREHENSIVE', format: 'PDF', parameters: { student_id, ...rest } },
        `${(studentName || data?.student_name || 'student').replace(/\s+/g, '_')}_report.pdf`,
      )
    } catch {
      showError('Could not download the report.')
    } finally {
      setDownloading(false)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <label className="mb-1 block text-xs font-semibold uppercase tracking-wide text-gray-500">Period</label>
          <select value={period} onChange={(e) => setPeriod(e.target.value)}
            className="rounded-xl border border-gray-300 px-3 py-2 text-sm">
            {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </div>
        <button type="button" onClick={download} disabled={downloading || !data}
          className="rounded-xl bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50">
          {downloading ? 'Preparing PDF...' : 'Download PDF'}
        </button>
      </div>

      {isLoading ? (
        <div className="py-10 text-center text-sm text-gray-500">Loading report...</div>
      ) : error ? (
        <div className="rounded-2xl border border-red-200 bg-red-50 p-6 text-center text-sm text-red-700">
          {error?.response?.data?.detail || 'Could not load the report.'}
        </div>
      ) : data ? (
        <>
          <Section title="Student">
            <div className="flex flex-col gap-4 sm:flex-row">
              {data.photo_url ? (
                <img src={data.photo_url} alt="" className="h-20 w-20 rounded-xl object-cover" />
              ) : null}
              <dl className="grid flex-1 grid-cols-1 gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
                {(data.student_info_rows || []).map(([label, value]) => (
                  <div key={label} className="flex justify-between gap-3 border-b border-gray-50 py-1">
                    <dt className="text-gray-500">{label}</dt>
                    <dd className="text-right font-medium text-gray-900">{value}</dd>
                  </div>
                ))}
              </dl>
            </div>
            <p className="mt-2 text-xs text-gray-500">{data.report_period_label}</p>
          </Section>

          <Section title="Attendance">
            <div className="grid grid-cols-2 gap-3 text-center sm:grid-cols-4">
              {[
                ['Present', data.present_count, 'text-green-700'],
                ['Absent', data.absent_count, 'text-red-700'],
                ['Leave', data.leave_count, 'text-amber-700'],
                ['Attendance', `${data.attendance_rate ?? 0}%`, 'text-slate-900'],
              ].map(([label, value, color]) => (
                <div key={label} className="rounded-xl bg-gray-50 p-3">
                  <div className={`text-xl font-semibold ${color}`}>{value ?? 0}</div>
                  <div className="text-xs text-gray-500">{label}</div>
                </div>
              ))}
            </div>
          </Section>

          <Section title={`Skills & Behaviour${data.assessment_label ? ` (${data.assessment_label})` : ''}`}>
            {data.assessment_exists ? (
              <div className="grid gap-4 md:grid-cols-2">
                <div>
                  <p className="mb-1 text-sm font-medium text-gray-900">
                    Skills{data.skills_avg != null ? ` · average ${data.skills_avg}/5` : ''}
                  </p>
                  <Ratings rows={data.skills_ratings || []} />
                </div>
                <div>
                  <p className="mb-1 text-sm font-medium text-gray-900">Behaviour</p>
                  <Ratings rows={data.behaviour_ratings || []} />
                </div>
              </div>
            ) : (
              <p className="text-sm text-gray-500">No assessment has been saved for this period yet.</p>
            )}
          </Section>

          <Section title="Lessons Taught">
            {Object.keys(data.lessons_by_subject || {}).length === 0 ? (
              <p className="text-sm text-gray-500">No lessons recorded for this period.</p>
            ) : (
              <div className="grid gap-4 md:grid-cols-2">
                {Object.entries(data.lessons_by_subject).map(([subject, info]) => (
                  <div key={subject} className="rounded-xl bg-gray-50 p-3">
                    <p className="text-sm font-semibold text-gray-900">{subject} <span className="font-normal text-gray-500">({info.total})</span></p>
                    {(info.groups || []).map(([label, topics], i) => (
                      <div key={label || i} className="mt-1">
                        {label ? <p className="text-xs font-medium text-gray-500">{label}</p> : null}
                        <ul className="list-disc pl-5 text-sm text-gray-700">
                          {topics.map((t, j) => <li key={j}>{t}</li>)}
                        </ul>
                      </div>
                    ))}
                  </div>
                ))}
              </div>
            )}
          </Section>

          <Section title="Remarks">
            <div className="grid gap-3 md:grid-cols-2 text-sm">
              <div>
                <p className="font-medium text-gray-900">Teacher</p>
                <p className="mt-1 whitespace-pre-line text-gray-700" dir="auto">{data.teacher_remark || '—'}</p>
              </div>
              <div>
                <p className="font-medium text-gray-900">Principal</p>
                <p className="mt-1 whitespace-pre-line text-gray-700" dir="auto">{data.principal_remark || '—'}</p>
              </div>
            </div>
          </Section>
        </>
      ) : null}
    </div>
  )
}
