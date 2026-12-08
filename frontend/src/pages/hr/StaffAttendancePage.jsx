import { useState, useEffect, useMemo } from 'react'
import Badge from '../../components/ui/Badge'
import { TONE } from '../../components/ui/statusTones'
import PageHeader from '../../components/ui/PageHeader'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { hrApi, sessionsApi } from '../../services/api'
import { useToast } from '../../components/Toast'
import Spinner from '../../components/ui/Spinner'
import { useAuth } from '../../contexts/AuthContext'
import { schoolDateStr } from '../../utils/schoolTime'
import StaffAttendanceMonth from './StaffAttendanceMonth'

const STATUS_OPTIONS = [
  { value: '', label: '-- Select --' },
  { value: 'PRESENT', label: 'Present' },
  { value: 'ABSENT', label: 'Absent' },
  { value: 'LATE', label: 'Late' },
  { value: 'HALF_DAY', label: 'Half Day' },
  { value: 'ON_LEAVE', label: 'On Leave' },
]

const statusColors = {
  PRESENT: TONE.success,
  ABSENT: TONE.danger,
  LATE: TONE.warning,
  HALF_DAY: TONE.orange,
  ON_LEAVE: TONE.info,
}

function formatDate(date) {
  return schoolDateStr(date)
}

// Self-service (2026-09): Teacher/Staff get a read-only view of their own
// attendance — the admin "mark attendance for everyone" UI below makes no
// sense for them (they can't submit anyway, the backend now self-scopes
// their reads to their own record), so this is a separate, much simpler
// component rather than a trimmed version of the admin table.
function MyAttendanceView() {
  const today = formatDate(new Date())
  const [range, setRange] = useState(() => {
    const start = new Date()
    start.setDate(1)
    return { start: formatDate(start), end: today }
  })

  const { data: recordsRes, isLoading: recordsLoading } = useQuery({
    queryKey: ['myAttendanceRecords', range.start, range.end],
    queryFn: () => hrApi.getStaffAttendance({ date_from: range.start, date_to: range.end, page_size: 100 }),
  })
  const { data: summaryRes, isLoading: summaryLoading } = useQuery({
    queryKey: ['myAttendanceSummary', range.start, range.end],
    queryFn: () => hrApi.getAttendanceSummary({ date_from: range.start, date_to: range.end }),
  })

  const records = [...(recordsRes?.data?.results || recordsRes?.data || [])].sort((a, b) => b.date.localeCompare(a.date))
  const summary = (summaryRes?.data || [])[0] || null

  return (
    <div>
      <PageHeader title="My Attendance" subtitle="View your own attendance record" className="mb-6" />

      <div className="card mb-4 flex flex-col sm:flex-row items-center gap-3">
        <label className="text-sm text-gray-600">From:</label>
        <input type="date" value={range.start} onChange={e => setRange(p => ({ ...p, start: e.target.value }))} className="input w-40" />
        <label className="text-sm text-gray-600">To:</label>
        <input type="date" value={range.end} onChange={e => setRange(p => ({ ...p, end: e.target.value }))} className="input w-40" />
      </div>

      {summaryLoading ? null : summary && (
        <div className="grid grid-cols-3 sm:grid-cols-6 gap-2 mb-4">
          {[
            // hr/attendance/summary/ answers lowercase keys; reading PRESENT etc. showed 0 on every card.
            { label: 'Present', count: summary.present ?? 0, cls: 'text-green-700 bg-green-50' },
            { label: 'Absent', count: summary.absent ?? 0, cls: 'text-red-700 bg-red-50' },
            { label: 'Late', count: summary.late ?? 0, cls: 'text-yellow-700 bg-yellow-50' },
            { label: 'Half Day', count: summary.half_day ?? 0, cls: 'text-orange-700 bg-orange-50' },
            { label: 'On Leave', count: summary.on_leave ?? 0, cls: 'text-blue-700 bg-blue-50' },
            { label: 'Rate', count: summary.attendance_rate != null ? `${summary.attendance_rate}%` : '-', cls: 'text-gray-900 bg-gray-50' },
          ].map(s => (
            <div key={s.label} className={`rounded-lg p-2 text-center ${s.cls}`}>
              <p className="text-lg font-bold">{s.count}</p>
              <p className="text-xs">{s.label}</p>
            </div>
          ))}
        </div>
      )}

      {recordsLoading ? (
        <div className="text-center py-12"><Spinner size="md" className="mx-auto" /></div>
      ) : records.length === 0 ? (
        <div className="card text-center py-8 text-gray-500">No attendance records for this period.</div>
      ) : (
        <div className="card overflow-x-auto">
          <table className="min-w-full">
            <thead>
              <tr className="border-b border-gray-200 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                <th className="pb-3 pr-4">Date</th>
                <th className="pb-3 pr-4">Status</th>
                <th className="pb-3 pr-4">Check In</th>
                <th className="pb-3 pr-4">Check Out</th>
                <th className="pb-3">Notes</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {records.map(r => (
                <tr key={r.id}>
                  <td className="py-2 pr-4 text-sm text-gray-900">{r.date}</td>
                  <td className="py-2 pr-4">
                    <Badge colors={statusColors[r.status] || TONE.neutral}>
                      {r.status_display || r.status}
                    </Badge>
                  </td>
                  <td className="py-2 pr-4 text-sm text-gray-600">{r.check_in || '-'}</td>
                  <td className="py-2 pr-4 text-sm text-gray-600">{r.check_out || '-'}</td>
                  <td className="py-2 text-sm text-gray-600">{r.notes || '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

export default function StaffAttendancePage() {
  const { isTeacher, isStaffMember, isManager, isStaffLevel } = useAuth()
  // Manager joined this self-service tier 2026-09 (see LeaveManagementPage.jsx).
  // isStaffLevel also covers Finance manager/Driver, who have no sidebar link but could
  // open the URL and got the admin marking grid, whose Save All is a 403 for them.
  if (isTeacher || isStaffMember || isManager || isStaffLevel) return <MyAttendanceView />
  return <StaffAttendanceAdminView />
}

function StaffAttendanceAdminView() {
  const queryClient = useQueryClient()
  const { showSuccess, showError, showWarning } = useToast()
  const today = formatDate(new Date())
  const [selectedDate, setSelectedDate] = useState(today)
  const [attendanceData, setAttendanceData] = useState({})
  const [hasChanges, setHasChanges] = useState(false)
  const [saving, setSaving] = useState(false)
  const [saveMsg, setSaveMsg] = useState('')
  const [viewMode, setViewMode] = useState('mark') // 'mark' | 'month' | 'summary'
  const [summaryRange, setSummaryRange] = useState(() => {
    const end = new Date()
    const start = new Date()
    start.setDate(start.getDate() - 30)
    return { start: formatDate(start), end: formatDate(end) }
  })

  // Fetch active staff
  const { data: staffRes, isLoading: staffLoading } = useQuery({
    queryKey: ['hrStaffActive'],
    queryFn: () => hrApi.getStaff({ employment_status: 'ACTIVE', page_size: 500 }),
  })

  // Fetch attendance for selected date
  const { data: attendanceRes, isLoading: attLoading } = useQuery({
    queryKey: ['hrAttendance', selectedDate],
    queryFn: () => hrApi.getStaffAttendance({ date: selectedDate, page_size: 500 }),
  })

  // Fetch summary
  const { data: summaryRes, isLoading: summaryLoading } = useQuery({
    queryKey: ['hrAttendanceSummary', summaryRange.start, summaryRange.end],
    queryFn: () => hrApi.getAttendanceSummary({ date_from: summaryRange.start, date_to: summaryRange.end }),
    enabled: viewMode === 'summary',
  })

  const { data: selectedDayStatusRes } = useQuery({
    queryKey: ['hrSelectedDayStatus', selectedDate],
    queryFn: () => sessionsApi.getCalendarDayStatus({ date_from: selectedDate, date_to: selectedDate, audience: 'staff' }),
    enabled: viewMode === 'mark' && !!selectedDate,
  })

  // Memoised: a fresh `[]` on every render while loading re-ran the init effect below, which set
  // state, which rendered again, forever (the page spun until the data came; the test ran out of memory).
  const staffList = useMemo(() => staffRes?.data?.results || staffRes?.data || [], [staffRes])
  const existingAttendance = useMemo(() => attendanceRes?.data?.results || attendanceRes?.data || [], [attendanceRes])
  const summaryData = summaryRes?.data || []
  const selectedDayStatus = selectedDayStatusRes?.data?.days?.[selectedDate] || null
  const selectedDayIsOff = !!selectedDayStatus?.is_off_day
  const selectedDayOffTypes = selectedDayStatus?.off_day_types || []

  // Build map of existing attendance: staff_member_id -> record
  const existingMap = useMemo(() => {
    const map = {}
    existingAttendance.forEach(rec => {
      map[rec.staff_member] = rec
    })
    return map
  }, [existingAttendance])

  // Initialize local attendance state when data changes
  useEffect(() => {
    const data = {}
    staffList.forEach(staff => {
      const existing = existingMap[staff.id]
      data[staff.id] = {
        status: existing?.status || '',
        check_in: existing?.check_in || '',
        check_out: existing?.check_out || '',
        notes: existing?.notes || '',
      }
    })
    setAttendanceData(data)
    setHasChanges(false)
  }, [staffList, existingMap])

  const updateField = (staffId, field, value) => {
    setAttendanceData(prev => {
      const current = prev[staffId] || {}
      let updated = { ...current, [field]: value }

      // Auto-clear times when marked ABSENT or ON_LEAVE
      if (field === 'status' && (value === 'ABSENT' || value === 'ON_LEAVE')) {
        updated.check_in = ''
        updated.check_out = ''
      }

      // Auto-mark LATE if check-in is after standard time
      if (field === 'check_in' && value && standardTime) {
        const canAutoLate = !updated.status || updated.status === 'PRESENT'
        if (canAutoLate && value > standardTime) {
          updated.status = 'LATE'
        }
      }

      return { ...prev, [staffId]: updated }
    })
    setHasChanges(true)
  }

  const [bulkCheckIn, setBulkCheckIn] = useState('')
  const [bulkCheckOut, setBulkCheckOut] = useState('')
  const [standardTime, setStandardTime] = useState('08:00')

  // Quick mark all unmarked as present
  const markAllPresent = () => {
    setAttendanceData(prev => {
      const updated = { ...prev }
      Object.keys(updated).forEach(id => {
        if (!updated[id].status) {
          updated[id] = { ...updated[id], status: 'PRESENT' }
        }
      })
      return updated
    })
    setHasChanges(true)
  }

  const applyBulkCheckIn = () => {
    if (!bulkCheckIn) return
    const isLate = standardTime && bulkCheckIn > standardTime
    setAttendanceData(prev => {
      const updated = { ...prev }
      Object.keys(updated).forEach(id => {
        const row = updated[id]
        if (row.status === 'ABSENT' || row.status === 'ON_LEAVE') return
        if (!row.check_in) {
          const canAutoLate = !row.status || row.status === 'PRESENT'
          updated[id] = {
            ...row,
            check_in: bulkCheckIn,
            ...(isLate && canAutoLate ? { status: 'LATE' } : {}),
          }
        }
      })
      return updated
    })
    setHasChanges(true)
  }

  const applyBulkCheckOut = () => {
    if (!bulkCheckOut) return
    setAttendanceData(prev => {
      const updated = { ...prev }
      Object.keys(updated).forEach(id => {
        if (!updated[id].check_out) {
          updated[id] = { ...updated[id], check_out: bulkCheckOut }
        }
      })
      return updated
    })
    setHasChanges(true)
  }

  // Bulk save
  const bulkSave = async () => {
    setSaving(true)
    setSaveMsg('')
    try {
      const records = []
      Object.entries(attendanceData).forEach(([staffId, data]) => {
        if (data.status) {
          records.push({
            staff_member: parseInt(staffId),
            date: selectedDate,
            status: data.status,
            check_in: data.check_in || null,
            check_out: data.check_out || null,
            notes: data.notes || '',
          })
        }
      })
      if (records.length === 0) {
        setSaveMsg('No attendance marked to save.')
        showWarning('No attendance marked to save.')
        setSaving(false)
        return
      }
      await hrApi.bulkMarkAttendance({ records, date: selectedDate })
      queryClient.invalidateQueries({ queryKey: ['hrAttendance', selectedDate] })
      queryClient.invalidateQueries({ queryKey: ['hrAttendanceMonth'] })
      queryClient.invalidateQueries({ queryKey: ['hrDashboardStats'] })
      setSaveMsg(`Saved attendance for ${records.length} staff member(s).`)
      showSuccess(`Saved attendance for ${records.length} staff member(s).`)
      setHasChanges(false)
    } catch (err) {
      const errorMessage = err.response?.data?.detail || err.response?.data?.error || 'Failed to save attendance.'
      setSaveMsg(errorMessage)
      showError(errorMessage)
    }
    setSaving(false)
  }

  // Navigate date
  const changeDate = (delta) => {
    const d = new Date(`${selectedDate}T12:00:00`) // noon: a UTC-midnight parse would step the wrong day
    d.setDate(d.getDate() + delta)
    setSelectedDate(formatDate(d))
  }

  // Summary stats for current date
  const counts = useMemo(() => {
    const c = { PRESENT: 0, ABSENT: 0, LATE: 0, HALF_DAY: 0, ON_LEAVE: 0, unmarked: 0 }
    Object.values(attendanceData).forEach(d => {
      if (d.status && c[d.status] !== undefined) c[d.status]++
      else c.unmarked++
    })
    return c
  }, [attendanceData])

  const isLoading = staffLoading || attLoading

  const getSummaryName = (row) => {
    const fullName = `${row.staff_member__first_name || ''} ${row.staff_member__last_name || ''}`.trim()
    return fullName || row.staff_member__full_name || row.staff_name || `Staff #${row.staff_member}`
  }

  const getSummaryCount = (row, key) => {
    return row[key] ?? row[key.toLowerCase()] ?? 0
  }

  return (
    <div>
      <PageHeader title="Staff Attendance" subtitle="Mark daily attendance for staff members" className="mb-6" actions={<>
<button
            onClick={() => setViewMode('mark')}
            className={`px-3 py-1.5 text-sm rounded-lg ${viewMode === 'mark' ? 'bg-primary-600 text-white' : TONE.neutral}`}
          >
            Daily Mark
          </button>
          <button
            onClick={() => setViewMode('month')}
            className={`px-3 py-1.5 text-sm rounded-lg ${viewMode === 'month' ? 'bg-primary-600 text-white' : TONE.neutral}`}
          >
            Monthly
          </button>
          <button
            onClick={() => setViewMode('summary')}
            className={`px-3 py-1.5 text-sm rounded-lg ${viewMode === 'summary' ? 'bg-primary-600 text-white' : TONE.neutral}`}
          >
            Summary
          </button>
</>} />

      {viewMode === 'month' ? <StaffAttendanceMonth /> : viewMode === 'mark' ? (
        <>
          {/* Date Navigation */}
          <div className="card mb-4 flex flex-col sm:flex-row items-center gap-3">
            <button onClick={() => changeDate(-1)} className="px-3 py-1.5 bg-gray-100 rounded-lg hover:bg-gray-200 text-sm">
              &larr; Prev
            </button>
            <input
              type="date"
              value={selectedDate}
              onChange={e => setSelectedDate(e.target.value)}
              className="input text-center w-44"
            />
            <button onClick={() => changeDate(1)} className="px-3 py-1.5 bg-gray-100 rounded-lg hover:bg-gray-200 text-sm">
              Next &rarr;
            </button>
            <span className="text-sm text-gray-500 ml-2">
              {new Date(selectedDate + 'T00:00:00').toLocaleDateString(undefined, { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' })}
            </span>
            {selectedDayIsOff && (
              <span className={`text-xs font-semibold px-2 py-1 rounded-full ${TONE.danger} border border-rose-200`}>
                OFF Day{selectedDayOffTypes.length ? `: ${selectedDayOffTypes.join(', ')}` : ''}
              </span>
            )}
          </div>

          {/* Summary Bar */}
          <div className="grid grid-cols-3 sm:grid-cols-6 gap-2 mb-4">
            {[
              { label: 'Present', count: counts.PRESENT, cls: 'text-green-700 bg-green-50' },
              { label: 'Absent', count: counts.ABSENT, cls: 'text-red-700 bg-red-50' },
              { label: 'Late', count: counts.LATE, cls: 'text-yellow-700 bg-yellow-50' },
              { label: 'Half Day', count: counts.HALF_DAY, cls: 'text-orange-700 bg-orange-50' },
              { label: 'On Leave', count: counts.ON_LEAVE, cls: 'text-blue-700 bg-blue-50' },
              { label: 'Unmarked', count: counts.unmarked, cls: 'text-gray-700 bg-gray-50' },
            ].map(s => (
              <div key={s.label} className={`rounded-lg p-2 text-center ${s.cls}`}>
                <p className="text-lg font-bold">{s.count}</p>
                <p className="text-xs">{s.label}</p>
              </div>
            ))}
          </div>

          {/* Action Bar */}
          <div className="flex flex-wrap items-center gap-3 mb-4">
            <button onClick={markAllPresent} className="px-3 py-1.5 text-sm bg-green-100 text-green-700 rounded-lg hover:bg-green-200">
              Mark All Present
            </button>

            <div className="flex items-center gap-1.5 bg-amber-50 rounded-lg px-2 py-1">
              <label className="text-xs text-amber-700 whitespace-nowrap">Office Start:</label>
              <input
                type="time"
                value={standardTime}
                onChange={e => setStandardTime(e.target.value)}
                className="input text-sm py-0.5 w-28"
              />
            </div>

            <div className="flex items-center gap-1.5 bg-blue-50 rounded-lg px-2 py-1">
              <label className="text-xs text-blue-700 whitespace-nowrap">Check In:</label>
              <input
                type="time"
                value={bulkCheckIn}
                onChange={e => setBulkCheckIn(e.target.value)}
                className="input text-sm py-0.5 w-28"
              />
              <button
                onClick={applyBulkCheckIn}
                disabled={!bulkCheckIn}
                className="px-2 py-0.5 text-xs bg-primary-600 text-white rounded hover:bg-primary-700 disabled:opacity-50 whitespace-nowrap"
              >
                Apply All
              </button>
            </div>

            <div className="flex items-center gap-1.5 bg-purple-50 rounded-lg px-2 py-1">
              <label className="text-xs text-purple-700 whitespace-nowrap">Check Out:</label>
              <input
                type="time"
                value={bulkCheckOut}
                onChange={e => setBulkCheckOut(e.target.value)}
                className="input text-sm py-0.5 w-28"
              />
              <button
                onClick={applyBulkCheckOut}
                disabled={!bulkCheckOut}
                className="px-2 py-0.5 text-xs bg-purple-600 text-white rounded hover:bg-purple-700 disabled:opacity-50 whitespace-nowrap"
              >
                Apply All
              </button>
            </div>

            <button
              onClick={bulkSave}
              disabled={saving || !hasChanges}
              className="px-4 py-1.5 text-sm bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50"
            >
              {saving ? 'Saving...' : 'Save All'}
            </button>
            {saveMsg && (
              <span className={`text-sm ${saveMsg.includes('Failed') ? 'text-red-600' : 'text-green-600'}`}>
                {saveMsg}
              </span>
            )}
          </div>

          {isLoading ? (
            <div className="text-center py-12">
              <Spinner size="md" className="mx-auto" />
            </div>
          ) : staffList.length === 0 ? (
            <div className="card text-center py-8 text-gray-500">No active staff members found.</div>
          ) : (
            <>
              {/* Desktop Table */}
              <div className="hidden md:block overflow-x-auto">
                <table className="min-w-full bg-white rounded-xl shadow-sm border border-gray-200">
                  <thead>
                    <tr className="bg-gray-50 text-xs text-gray-500 uppercase">
                      <th className="px-4 py-3 text-left">Staff Member</th>
                      <th className="px-4 py-3 text-left">Employee ID</th>
                      <th className="px-4 py-3 text-left">Department</th>
                      <th className="px-4 py-3 text-left">Status</th>
                      <th className="px-3 py-3 text-left">Check In</th>
                      <th className="px-3 py-3 text-left">Check Out</th>
                      <th className="px-3 py-3 text-left">Notes</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {staffList.map(staff => {
                      const data = attendanceData[staff.id] || {}
                      return (
                        <tr key={staff.id} className="hover:bg-gray-50">
                          <td className="px-4 py-2 text-sm font-medium text-gray-900">{staff.full_name}</td>
                          <td className="px-4 py-2 text-sm text-gray-600">{staff.employee_id}</td>
                          <td className="px-4 py-2 text-sm text-gray-600">{staff.department_name || '-'}</td>
                          <td className="px-4 py-2">
                            <select
                              value={data.status || ''}
                              onChange={e => updateField(staff.id, 'status', e.target.value)}
                              className={`input text-sm py-1 ${data.status ? statusColors[data.status] || '' : ''}`}
                            >
                              {STATUS_OPTIONS.map(o => (
                                <option key={o.value} value={o.value}>{o.label}</option>
                              ))}
                            </select>
                          </td>
                          <td className="px-3 py-2">
                            <input
                              type="time"
                              value={data.check_in || ''}
                              onChange={e => updateField(staff.id, 'check_in', e.target.value)}
                              disabled={data.status === 'ABSENT' || data.status === 'ON_LEAVE'}
                              className={`input text-sm py-1 w-28 ${data.status === 'ABSENT' || data.status === 'ON_LEAVE' ? 'opacity-40 cursor-not-allowed bg-gray-100' : ''}`}
                            />
                          </td>
                          <td className="px-3 py-2">
                            <input
                              type="time"
                              value={data.check_out || ''}
                              onChange={e => updateField(staff.id, 'check_out', e.target.value)}
                              disabled={data.status === 'ABSENT' || data.status === 'ON_LEAVE'}
                              className={`input text-sm py-1 w-28 ${data.status === 'ABSENT' || data.status === 'ON_LEAVE' ? 'opacity-40 cursor-not-allowed bg-gray-100' : ''}`}
                            />
                          </td>
                          <td className="px-3 py-2">
                            <input
                              type="text"
                              value={data.notes || ''}
                              onChange={e => updateField(staff.id, 'notes', e.target.value)}
                              className="input text-sm py-1 w-32"
                              placeholder="Notes..."
                            />
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>

              {/* Mobile Cards */}
              <div className="md:hidden space-y-3">
                {staffList.map(staff => {
                  const data = attendanceData[staff.id] || {}
                  return (
                    <div key={staff.id} className="card">
                      <div className="flex items-center justify-between mb-2">
                        <div>
                          <p className="font-medium text-gray-900 text-sm">{staff.full_name}</p>
                          <p className="text-xs text-gray-500">{staff.employee_id} {staff.department_name ? `| ${staff.department_name}` : ''}</p>
                        </div>
                        {data.status && (
                          <Badge colors={statusColors[data.status] || TONE.neutral}>
                            {data.status}
                          </Badge>
                        )}
                      </div>
                      <div className="grid grid-cols-2 gap-2">
                        <div>
                          <label className="text-xs text-gray-500">Status</label>
                          <select
                            value={data.status || ''}
                            onChange={e => updateField(staff.id, 'status', e.target.value)}
                            className="input text-sm py-1 w-full"
                          >
                            {STATUS_OPTIONS.map(o => (
                              <option key={o.value} value={o.value}>{o.label}</option>
                            ))}
                          </select>
                        </div>
                        <div>
                          <label className="text-xs text-gray-500">Notes</label>
                          <input
                            type="text"
                            value={data.notes || ''}
                            onChange={e => updateField(staff.id, 'notes', e.target.value)}
                            className="input text-sm py-1 w-full"
                            placeholder="Notes..."
                          />
                        </div>
                        <div>
                          <label className="text-xs text-gray-500">Check In</label>
                          <input
                            type="time"
                            value={data.check_in || ''}
                            onChange={e => updateField(staff.id, 'check_in', e.target.value)}
                            disabled={data.status === 'ABSENT' || data.status === 'ON_LEAVE'}
                            className={`input text-sm py-1 w-full ${data.status === 'ABSENT' || data.status === 'ON_LEAVE' ? 'opacity-40 cursor-not-allowed bg-gray-100' : ''}`}
                          />
                        </div>
                        <div>
                          <label className="text-xs text-gray-500">Check Out</label>
                          <input
                            type="time"
                            value={data.check_out || ''}
                            onChange={e => updateField(staff.id, 'check_out', e.target.value)}
                            disabled={data.status === 'ABSENT' || data.status === 'ON_LEAVE'}
                            className={`input text-sm py-1 w-full ${data.status === 'ABSENT' || data.status === 'ON_LEAVE' ? 'opacity-40 cursor-not-allowed bg-gray-100' : ''}`}
                          />
                        </div>
                      </div>
                    </div>
                  )
                })}
              </div>
            </>
          )}
        </>
      ) : (
        /* Summary View */
        <>
          <div className="card mb-4 flex flex-col sm:flex-row items-center gap-3">
            <label className="text-sm text-gray-600">From:</label>
            <input
              type="date"
              value={summaryRange.start}
              onChange={e => setSummaryRange(p => ({ ...p, start: e.target.value }))}
              className="input w-40"
            />
            <label className="text-sm text-gray-600">To:</label>
            <input
              type="date"
              value={summaryRange.end}
              onChange={e => setSummaryRange(p => ({ ...p, end: e.target.value }))}
              className="input w-40"
            />
          </div>

          {summaryLoading ? (
            <div className="text-center py-12">
              <Spinner size="md" className="mx-auto" />
            </div>
          ) : summaryData.length === 0 ? (
            <div className="card text-center py-8 text-gray-500">No attendance data for this period.</div>
          ) : (
            <>
              {/* Desktop Table */}
              <div className="hidden md:block overflow-x-auto">
                <table className="min-w-full bg-white rounded-xl shadow-sm border border-gray-200">
                  <thead>
                    <tr className="bg-gray-50 text-xs text-gray-500 uppercase">
                      <th className="px-4 py-3 text-left">Staff Member</th>
                      <th className="px-4 py-3 text-center">Working Days</th>
                      <th className="px-4 py-3 text-center">OFF Days</th>
                      <th className="px-4 py-3 text-center">Present</th>
                      <th className="px-4 py-3 text-center">Absent</th>
                      <th className="px-4 py-3 text-center">Late</th>
                      <th className="px-4 py-3 text-center">Half Day</th>
                      <th className="px-4 py-3 text-center">On Leave</th>
                      <th className="px-4 py-3 text-center">Unmarked</th>
                      <th className="px-4 py-3 text-center">Rate %</th>
                      <th className="px-4 py-3 text-center">Total Days</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {summaryData.map((row, i) => {
                      const total = row.total ?? (
                        getSummaryCount(row, 'PRESENT') +
                        getSummaryCount(row, 'ABSENT') +
                        getSummaryCount(row, 'LATE') +
                        getSummaryCount(row, 'HALF_DAY') +
                        getSummaryCount(row, 'ON_LEAVE')
                      )
                      return (
                        <tr key={i} className="hover:bg-gray-50">
                          <td className="px-4 py-2 text-sm font-medium text-gray-900">{getSummaryName(row)}</td>
                          <td className="px-4 py-2 text-sm text-center text-indigo-700 font-semibold">{row.working_days ?? '-'}</td>
                          <td className="px-4 py-2 text-sm text-center text-purple-700 font-semibold">{row.off_days ?? '-'}</td>
                          <td className="px-4 py-2 text-sm text-center text-green-700 font-semibold">{getSummaryCount(row, 'PRESENT')}</td>
                          <td className="px-4 py-2 text-sm text-center text-red-700 font-semibold">{getSummaryCount(row, 'ABSENT')}</td>
                          <td className="px-4 py-2 text-sm text-center text-yellow-700 font-semibold">{getSummaryCount(row, 'LATE')}</td>
                          <td className="px-4 py-2 text-sm text-center text-orange-700 font-semibold">{getSummaryCount(row, 'HALF_DAY')}</td>
                          <td className="px-4 py-2 text-sm text-center text-blue-700 font-semibold">{getSummaryCount(row, 'ON_LEAVE')}</td>
                          <td className="px-4 py-2 text-sm text-center text-gray-700 font-semibold">{row.unmarked_working_days ?? 0}</td>
                          <td className="px-4 py-2 text-sm text-center font-semibold text-gray-900">{row.attendance_rate ?? '-'}{row.attendance_rate != null ? '%' : ''}</td>
                          <td className="px-4 py-2 text-sm text-center font-bold text-gray-900">{total}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>

              {/* Mobile Cards */}
              <div className="md:hidden space-y-3">
                {summaryData.map((row, i) => {
                  const total = row.total ?? (
                    getSummaryCount(row, 'PRESENT') +
                    getSummaryCount(row, 'ABSENT') +
                    getSummaryCount(row, 'LATE') +
                    getSummaryCount(row, 'HALF_DAY') +
                    getSummaryCount(row, 'ON_LEAVE')
                  )
                  return (
                    <div key={i} className="card">
                      <p className="font-medium text-gray-900 text-sm mb-2">{getSummaryName(row)}</p>
                      <div className="grid grid-cols-2 gap-2 text-xs mb-2">
                        <div className="bg-indigo-50 rounded p-1 text-center"><span className="font-bold text-indigo-700">{row.working_days ?? '-'}</span><br />Working</div>
                        <div className="bg-purple-50 rounded p-1 text-center"><span className="font-bold text-purple-700">{row.off_days ?? '-'}</span><br />OFF</div>
                      </div>
                      <div className="grid grid-cols-3 gap-2 text-center text-xs">
                        <div className="bg-green-50 rounded p-1"><span className="font-bold text-green-700">{getSummaryCount(row, 'PRESENT')}</span><br />Present</div>
                        <div className="bg-red-50 rounded p-1"><span className="font-bold text-red-700">{getSummaryCount(row, 'ABSENT')}</span><br />Absent</div>
                        <div className="bg-yellow-50 rounded p-1"><span className="font-bold text-yellow-700">{getSummaryCount(row, 'LATE')}</span><br />Late</div>
                        <div className="bg-orange-50 rounded p-1"><span className="font-bold text-orange-700">{getSummaryCount(row, 'HALF_DAY')}</span><br />Half Day</div>
                        <div className="bg-blue-50 rounded p-1"><span className="font-bold text-blue-700">{getSummaryCount(row, 'ON_LEAVE')}</span><br />On Leave</div>
                        <div className="bg-gray-50 rounded p-1"><span className="font-bold text-gray-900">{total}</span><br />Total</div>
                      </div>
                      <div className="grid grid-cols-2 gap-2 text-center text-xs mt-2">
                        <div className="bg-gray-50 rounded p-1"><span className="font-bold text-gray-900">{row.unmarked_working_days ?? 0}</span><br />Unmarked</div>
                        <div className="bg-emerald-50 rounded p-1"><span className="font-bold text-emerald-700">{row.attendance_rate ?? '-'}{row.attendance_rate != null ? '%' : ''}</span><br />Rate</div>
                      </div>
                    </div>
                  )
                })}
              </div>
            </>
          )}
        </>
      )}
    </div>
  )
}
