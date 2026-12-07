import { schoolToday } from '../utils/schoolTime'
import { useState, useEffect, useMemo } from 'react'
import LoadingState from '../components/ui/LoadingState'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useSearchParams } from 'react-router-dom'
import { attendanceApi, sessionsApi } from '../services/api'
import { useAcademicYear } from '../contexts/AcademicYearContext'
import ClassSelector from '../components/ClassSelector'
import useTeacherScopedClasses from '../hooks/useTeacherScopedClasses'
import { useSessionClasses } from '../hooks/useSessionClasses'
import { buildSessionOrMasterClassParams } from '../utils/classScope'
import PageHeader from '../components/ui/PageHeader'

export default function ManualEntryPage() {
  const queryClient = useQueryClient()
  const { activeAcademicYear } = useAcademicYear()
  // ?class=<id> lets dashboards deep-link to one section. If the id isn't in the
  // teacher's options, useTeacherScopedClasses falls back to the first allowed class.
  const [searchParams] = useSearchParams()
  const [classId, setClassId] = useState(() => searchParams.get('class') || '')
  const [date, setDate] = useState(schoolToday())
  const [attendanceData, setAttendanceData] = useState([])
  const [saveMsg, setSaveMsg] = useState('')

  const { sessionClasses, isLoading: sessionClassesLoading } = useSessionClasses(activeAcademicYear?.id)

  const {
    isTeacher,
    showAllOption,
    classOptions,
    isLoadingTeacherClasses: classesLoading,
  } = useTeacherScopedClasses({
    academicYearId: activeAcademicYear?.id,
    selectedClass: classId,
    setSelectedClass: setClassId,
    autoSelectFirst: true,
    queryKey: 'myAttendanceClasses',
  })

  const effectiveClassOptions = classOptions ?? []
  // Admins/principals: session-scoped list only when this AY has SessionClass rows (classOptions is undefined for them).
  // Teachers: session API params only when the scoped dropdown uses session rows (options carry class_obj); master fallback keeps master ids.
  const useSessionClassFilter = !!activeAcademicYear?.id && (
    (!isTeacher && sessionClasses.length > 0) ||
    (isTeacher && effectiveClassOptions.some((opt) => opt.class_obj))
  )

  const classFilterParams = buildSessionOrMasterClassParams({
    classId,
    activeAcademicYearId: useSessionClassFilter ? activeAcademicYear?.id : null,
    sessionClasses: useSessionClassFilter ? sessionClasses : [],
  })

  const selectedMasterClassId = useMemo(() => {
    if (!classId) return ''
    if (!useSessionClassFilter) return classId
    const selectedSessionClass = sessionClasses.find(sc => String(sc.id) === String(classId))
    return selectedSessionClass?.class_obj || ''
  }, [classId, useSessionClassFilter, sessionClasses])

  const { data: selectedDayStatusRes } = useQuery({
    queryKey: ['manualEntryDayStatus', date, classId, selectedMasterClassId, activeAcademicYear?.id],
    queryFn: () => sessionsApi.getCalendarDayStatus({
      date_from: date,
      date_to: date,
      class_id: selectedMasterClassId || undefined,
      // One section of a class can be off (an exam break) while the other is not.
      session_class_id: useSessionClassFilter ? classId : undefined,
      academic_year: activeAcademicYear?.id || undefined,
    }),
    enabled: !!classId && !!date,
  })

  // Fetch enrolled students for selected class + academic year
  const { data: studentsRes, isLoading: studentsLoading } = useQuery({
    queryKey: ['studentsForAttendance', classId, activeAcademicYear?.id, useSessionClassFilter, date],
    queryFn: () => sessionsApi.getEnrollments({
      ...classFilterParams,
      academic_year: activeAcademicYear?.id,
      // Only students still enrolled on the chosen date; someone who left
      // before it can't have attendance marked.
      active_on: date,
      page_size: 500,
    }),
    enabled: !!classId && !!activeAcademicYear?.id,
  })
  const students = (studentsRes?.data?.results || studentsRes?.data || []).map(e => ({
    id: e.student,
    name: e.student_name,
    roll_number: e.roll_number || '',
  }))

  // Fetch existing records for this class+date
  const { data: existingRes, isLoading: existingLoading } = useQuery({
    queryKey: ['existingAttendance', classId, date, activeAcademicYear?.id, useSessionClassFilter],
    queryFn: () => attendanceApi.getRecords({
      ...classFilterParams,
      date,
      academic_year: activeAcademicYear?.id,
      page_size: 500,
    }),
    enabled: !!classId && !!date,
  })
  const existingRecords = existingRes?.data?.results || existingRes?.data || []
  const selectedDayStatus = selectedDayStatusRes?.data?.days?.[date] || null
  const selectedDayIsOff = !!selectedDayStatus?.is_off_day
  const selectedDayOffTypes = selectedDayStatus?.off_day_types || []
  const isAttendanceApplicable = !selectedDayIsOff

  // Merge students + existing records into grid
  useEffect(() => {
    if (!classId || !date || studentsLoading || existingLoading) return

    const existingMap = {}
    for (const r of existingRecords) {
      existingMap[r.student || r.student_id] = r.status
    }

    setAttendanceData(
      students
        .slice()
        .sort((a, b) => (parseInt(a.roll_number) || 0) - (parseInt(b.roll_number) || 0))
        .map(s => ({
          student_id: s.id,
          student_name: s.name,
          student_roll: s.roll_number || '',
          status: existingMap[s.id] || 'NOT_SET',
        }))
    )
  }, [classId, date, students.length, existingRecords.length, studentsLoading, existingLoading])

  // Bulk save mutation
  const bulkSaveMut = useMutation({
    mutationFn: (data) => attendanceApi.bulkEntryAttendance(data),
    onSuccess: (res) => {
      const d = res.data
      setSaveMsg(`Saved! ${d.created} created, ${d.updated} updated.${d.errors?.length ? ` ${d.errors.length} errors.` : ''}`)
      queryClient.invalidateQueries({ queryKey: ['attendanceRecords'] })
      queryClient.invalidateQueries({ queryKey: ['existingAttendance'] })
      setTimeout(() => setSaveMsg(''), 5000)
    },
    onError: (err) => {
      setSaveMsg(`Error: ${err.response?.data?.detail || 'Failed to save attendance.'}`)
    },
  })

  const STATUS_CYCLE = ['NOT_SET', 'PRESENT', 'ABSENT', 'LEAVE']

  const toggleStatus = (idx) => {
    if (!isAttendanceApplicable) return
    setAttendanceData(prev => prev.map((item, i) => {
      if (i !== idx) return item
      const next = STATUS_CYCLE[(STATUS_CYCLE.indexOf(item.status) + 1) % STATUS_CYCLE.length]
      return { ...item, status: next }
    }))
  }

  const markAll = (status) => {
    if (!isAttendanceApplicable) return
    setAttendanceData(prev => prev.map(item => ({ ...item, status })))
  }

  const handleSave = () => {
    if (!isAttendanceApplicable) {
      setSaveMsg('Attendance is not applicable on OFF day.')
      setTimeout(() => setSaveMsg(''), 4000)
      return
    }
    const entries = attendanceData
      .filter(a => a.status !== 'NOT_SET')
      .map(a => ({ student_id: a.student_id, status: a.status }))
    if (entries.length === 0) {
      setSaveMsg('No attendance marked. Set status for at least one student.')
      setTimeout(() => setSaveMsg(''), 4000)
      return
    }
    bulkSaveMut.mutate({
      ...classFilterParams,
      academic_year: activeAcademicYear?.id,
      date,
      entries,
    })
  }

  const presentCount = attendanceData.filter(a => a.status === 'PRESENT').length
  const absentCount = attendanceData.filter(a => a.status === 'ABSENT').length
  const leaveCount = attendanceData.filter(a => a.status === 'LEAVE').length
  const notSetCount = attendanceData.filter(a => a.status === 'NOT_SET').length
  const hasExisting = existingRecords.length > 0

  const isDataLoading = studentsLoading || existingLoading

  return (
    <div className="max-w-5xl mx-auto space-y-4">
      <PageHeader title="Manual Attendance Entry" />

      {/* Selectors */}
      <div className="card">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-medium text-gray-500 mb-1">Class</label>
            <ClassSelector
              value={classId}
              onChange={e => { setClassId(e.target.value); setAttendanceData([]); setSaveMsg('') }}
              className="input w-full"
              disabled={
                classesLoading
                || (classOptions === undefined && !!activeAcademicYear?.id && sessionClassesLoading)
              }
              classes={classOptions}
              showAllOption={showAllOption}
              placeholder={
                classesLoading || (classOptions === undefined && !!activeAcademicYear?.id && sessionClassesLoading)
                  ? 'Loading classes...'
                  : 'Select Class'
              }
              scope={useSessionClassFilter ? 'session' : 'master'}
              academicYearId={activeAcademicYear?.id}
            />
            {useSessionClassFilter && (
              <p className="text-[11px] text-blue-600 mt-1">Using session classes for {activeAcademicYear?.name}</p>
            )}
          </div>
          <div>
            <label className="block text-xs font-medium text-gray-500 mb-1">Date</label>
            <input
              type="date"
              value={date}
              onChange={e => { setDate(e.target.value); setAttendanceData([]); setSaveMsg('') }}
              className="input w-full"
            />
            {selectedDayIsOff && (
              <p className="mt-1 text-[11px] font-semibold text-rose-700">
                OFF Day{selectedDayOffTypes.length ? `: ${selectedDayOffTypes.join(', ')}` : ''}
              </p>
            )}
          </div>
        </div>
      </div>

      {/* Empty state */}
      {!classId ? (
        <div className="card text-center py-12">
          <svg className="mx-auto h-12 w-12 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-6 9l2 2 4-4" />
          </svg>
          <p className="mt-4 text-gray-500 font-medium">Select a class and date to mark attendance</p>
        </div>
      ) : isDataLoading ? (
        <div className="card text-center py-12">
          <LoadingState label="Loading students..." compact />
        </div>
      ) : attendanceData.length === 0 ? (
        <div className="card text-center py-12">
          <p className="text-gray-500">No active students found in this class.</p>
        </div>
      ) : (
        <>
          {selectedDayIsOff && (
            <div className="flex items-start gap-2 p-3 bg-rose-50 text-rose-800 rounded-lg text-sm">
              <svg className="w-5 h-5 flex-shrink-0 mt-0.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586A1 1 0 0113.293 3.293l5.414 5.414A1 1 0 0119 9.414V19a2 2 0 01-2 2z" />
              </svg>
              <span>
                Selected date is marked as OFF day{selectedDayOffTypes.length ? ` (${selectedDayOffTypes.join(', ')})` : ''}. Manual save may be blocked by backend policy.
              </span>
            </div>
          )}

          {/* Existing records info */}
          {hasExisting && (
            <div className="flex items-start gap-2 p-3 bg-blue-50 text-blue-800 rounded-lg text-sm">
              <svg className="w-5 h-5 flex-shrink-0 mt-0.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
              </svg>
              <span>Attendance records already exist for this date ({existingRecords.length} records). Saving will update them.</span>
            </div>
          )}

          {/* Quick actions + summary */}
          <div className="card">
            <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
              <div className="flex gap-2 flex-wrap">
                <button onClick={() => markAll('PRESENT')} disabled={!isAttendanceApplicable} className="px-3 py-1.5 text-xs font-medium rounded-lg bg-green-100 text-green-700 hover:bg-green-200 disabled:opacity-40 disabled:cursor-not-allowed">Mark All Present</button>
                <button onClick={() => markAll('ABSENT')} disabled={!isAttendanceApplicable} className="px-3 py-1.5 text-xs font-medium rounded-lg bg-red-100 text-red-700 hover:bg-red-200 disabled:opacity-40 disabled:cursor-not-allowed">Mark All Absent</button>
                <button onClick={() => markAll('LEAVE')} disabled={!isAttendanceApplicable} className="px-3 py-1.5 text-xs font-medium rounded-lg bg-purple-100 text-purple-700 hover:bg-purple-200 disabled:opacity-40 disabled:cursor-not-allowed">Mark All Leave</button>
                <button onClick={() => markAll('NOT_SET')} disabled={!isAttendanceApplicable} className="px-3 py-1.5 text-xs font-medium rounded-lg bg-gray-100 text-gray-600 hover:bg-gray-200 disabled:opacity-40 disabled:cursor-not-allowed">Reset All</button>
              </div>
              <div className="flex gap-4 text-sm">
                <span className="text-green-600 font-semibold">{presentCount} Present</span>
                <span className="text-red-600 font-semibold">{absentCount} Absent</span>
                <span className="text-purple-600 font-semibold">{leaveCount} Leave</span>
                {notSetCount > 0 && <span className="text-gray-400">{notSetCount} Not Set</span>}
                <span className="text-gray-500">{attendanceData.length} Total</span>
              </div>
            </div>
          </div>

          {/* Desktop table */}
          <div className="hidden md:block card p-0 overflow-hidden">
            <table className="min-w-full border-collapse">
              <thead>
                <tr className="bg-gray-50">
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase border-b w-12">#</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase border-b w-20">Roll</th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase border-b">Student Name</th>
                  <th className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase border-b w-32">Status</th>
                </tr>
              </thead>
              <tbody>
                {attendanceData.map((item, idx) => (
                  <tr key={item.student_id} className={idx % 2 === 0 ? 'bg-white' : 'bg-gray-50/50'}>
                    <td className="px-4 py-2.5 text-sm text-gray-500">{idx + 1}</td>
                    <td className="px-4 py-2.5 text-sm text-gray-600 font-medium">{item.student_roll}</td>
                    <td className="px-4 py-2.5 text-sm text-gray-900">{item.student_name}</td>
                    <td className="px-4 py-2.5 text-center">
                      <button
                        onClick={() => toggleStatus(idx)}
                        disabled={!isAttendanceApplicable}
                        className={`px-4 py-1.5 rounded-lg text-sm font-semibold transition-colors min-w-[80px] ${
                          !isAttendanceApplicable
                            ? 'bg-gray-100 text-gray-500 cursor-not-allowed'
                            : item.status === 'PRESENT'
                            ? 'bg-green-100 text-green-700 hover:bg-green-200'
                            : item.status === 'ABSENT'
                              ? 'bg-red-100 text-red-700 hover:bg-red-200'
                              : item.status === 'LEAVE'
                                ? 'bg-purple-100 text-purple-700 hover:bg-purple-200'
                                : 'bg-gray-100 text-gray-500 hover:bg-gray-200'
                        }`}
                      >
                        {!isAttendanceApplicable ? 'N/A' : item.status === 'PRESENT' ? 'Present' : item.status === 'ABSENT' ? 'Absent' : item.status === 'LEAVE' ? 'Leave' : 'Not Set'}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Mobile card view */}
          <div className="md:hidden space-y-2">
            {/* The phone card shows one letter per status; without this key P/A/L/— are guesswork. */}
            <p className="text-xs text-gray-500" data-testid="status-legend">
              Tap to change: P Present · A Absent · L Leave · — Not set
            </p>
            {attendanceData.map((item, idx) => (
              <div key={item.student_id} className="card py-3 flex items-center justify-between">
                <div>
                  <p className="text-sm font-medium text-gray-900">{item.student_name}</p>
                  <p className="text-xs text-gray-500">Roll #{item.student_roll}</p>
                </div>
                <button
                  onClick={() => toggleStatus(idx)}
                  disabled={!isAttendanceApplicable}
                  className={`px-4 py-1.5 rounded-lg text-sm font-semibold transition-colors ${
                    !isAttendanceApplicable
                      ? 'bg-gray-100 text-gray-500 cursor-not-allowed'
                      : item.status === 'PRESENT'
                      ? 'bg-green-100 text-green-700 hover:bg-green-200'
                      : item.status === 'ABSENT'
                        ? 'bg-red-100 text-red-700 hover:bg-red-200'
                        : item.status === 'LEAVE'
                          ? 'bg-purple-100 text-purple-700 hover:bg-purple-200'
                          : 'bg-gray-100 text-gray-500 hover:bg-gray-200'
                  }`}
                >
                  {!isAttendanceApplicable ? 'N/A' : item.status === 'PRESENT' ? 'P' : item.status === 'ABSENT' ? 'A' : item.status === 'LEAVE' ? 'L' : '—'}
                </button>
              </div>
            ))}
          </div>

          {/* Save button + messages */}
          <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
            <div className="text-sm">
              {saveMsg && (
                <p className={saveMsg.startsWith('Error') ? 'text-red-600' : 'text-green-600'}>{saveMsg}</p>
              )}
            </div>
            <button
              onClick={handleSave}
              disabled={bulkSaveMut.isPending || (isAttendanceApplicable && (presentCount + absentCount + leaveCount) === 0)}
              className="btn btn-primary min-w-[180px]"
            >
              {!isAttendanceApplicable ? 'Attendance Not Applicable (OFF Day)' : bulkSaveMut.isPending ? 'Saving...' : `Save Attendance (${presentCount + absentCount + leaveCount})`}
            </button>
          </div>
        </>
      )}
    </div>
  )
}
