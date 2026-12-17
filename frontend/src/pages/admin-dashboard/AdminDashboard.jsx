import { schoolToday } from '../../utils/schoolTime'
import { useState } from 'react'
import PageHeader from '../../components/ui/PageHeader'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { useAuth } from '../../contexts/AuthContext'
import { useAcademicYear } from '../../contexts/AcademicYearContext'
import {
  attendanceApi, tasksApi, hrApi,
  admissionsApi, libraryApi, inventoryApi, bootstrapApi,
  examinationsApi, transportApi, hostelApi,
} from '../../services/api'

import SessionHealthWidget from '../../components/SessionHealthWidget'
import AIInsightsWidget from '../../components/AIInsightsWidget'
import ModuleHealthCard from '../../components/dashboard/ModuleHealthCard'
import { buildModuleCards, buildQuickActions } from '../../components/dashboard/moduleCards'
import AcademicCalendarWidget from '../../components/dashboard/AcademicCalendarWidget'
import StatCard from '../../components/dashboard/StatCard'
import QuickActionGrid from '../../components/dashboard/QuickActionGrid'
import NotificationsFeed from '../../components/dashboard/NotificationsFeed'
import AttentionStrip, { buildAttentionItems } from '../../components/dashboard/AttentionStrip'
import AttendanceBreakdown, { expectedStudents } from '../../components/dashboard/AttendanceBreakdown'
import DateStepper, { toLocalISODate } from '../../components/dashboard/DateStepper'
import MonthlyFeeCollectionCard from '../../components/dashboard/MonthlyFeeCollectionCard'
import { useFeeMonthSummary } from '../../hooks/useFeeMonthSummary'
import { useDashboardBootstrap } from '../../hooks/useDashboardBootstrap'
import GuideProgressPanel from '../../components/dashboard/GuideProgressPanel'
import LeadershipInsightsPanels from '../../components/dashboard/LeadershipInsightsPanels'
import { icons, AIInsightsCard } from '../DashboardPage'

// SCHOOL_ADMIN and PRINCIPAL dashboard (one home for both since 2026-12-01, as on the phone; the
// principal keeps their own quick actions). Other roles use DashboardPage.
// Query keys below match the ones AuthContext's login-time bootstrap prefetch seeds
// (dailyReport, hrDashboardStats; fee numbers via useFeeMonthSummary) — changing them would
// silently turn those cache hits into cold fetches.
export default function AdminDashboard() {
  const { activeSchool, isModuleEnabled, isPrincipal } = useAuth()
  // The summary tiles wait for one combined request instead of firing one call each.
  const { settled: bootstrapSettled, waiting: bootstrapWaiting, feeReady, feeWaiting } = useDashboardBootstrap()
  const { activeAcademicYear, currentTerm, hasAcademicYear, loading: academicYearLoading } = useAcademicYear()
  const [insightsOpen, setInsightsOpen] = useState(false)

  const today = schoolToday()
  // Only the student-attendance block follows this; the KPI tiles, fees and staff stay on today.
  const localToday = toLocalISODate()
  const [attendanceDate, setAttendanceDate] = useState(localToday)
  const viewingPast = attendanceDate < localToday
  const schoolReady = !!activeSchool?.id

  const attendanceOn = isModuleEnabled('attendance')
  const financeOn = isModuleEnabled('finance')
  const hrOn = isModuleEnabled('hr')

  const { data: dailyReport, isLoading: loadingAttendanceQuery } = useQuery({
    queryKey: ['dailyReport', today, activeSchool?.id, activeAcademicYear?.id],
    queryFn: () => attendanceApi.getDailyReport(today, activeSchool?.id, activeAcademicYear?.id),
    enabled: schoolReady && attendanceOn && bootstrapSettled,
  })

  // Separate from the query above so navigating back never touches the KPI tiles or attention strip.
  const { data: pastReport, isFetching: loadingPastReport } = useQuery({
    queryKey: ['dailyReport', attendanceDate, activeSchool?.id, activeAcademicYear?.id],
    queryFn: () => attendanceApi.getDailyReport(attendanceDate, activeSchool?.id, activeAcademicYear?.id),
    enabled: schoolReady && attendanceOn && bootstrapSettled && viewingPast,
  })

  const { summary: fee, isLoading: loadingFinanceQuery } = useFeeMonthSummary({ enabled: schoolReady && financeOn && feeReady })

  const { data: hrStats, isLoading: loadingHRQuery } = useQuery({
    queryKey: ['hrDashboardStats'],
    queryFn: () => hrApi.getDashboardStats(),
    enabled: schoolReady && hrOn && bootstrapSettled,
  })

  // A query held back by the bootstrap reports isLoading=false; keep the skeleton up meanwhile.
  const loadingAttendance = loadingAttendanceQuery || bootstrapWaiting
  const loadingFinance = loadingFinanceQuery || feeWaiting
  const loadingHR = loadingHRQuery || bootstrapWaiting

  const { data: admissionsData } = useQuery({
    queryKey: ['admissionsNewCount'],
    queryFn: () => admissionsApi.getEnquiries({ status: 'NEW', page_size: 1 }),
    enabled: schoolReady && isModuleEnabled('admissions') && bootstrapSettled,
  })

  const { data: libraryData } = useQuery({
    queryKey: ['libraryStats'],
    queryFn: () => libraryApi.getStats(),
    enabled: schoolReady && isModuleEnabled('library') && bootstrapSettled,
  })

  const { data: inventoryData } = useQuery({
    queryKey: ['inventoryDashboard'],
    queryFn: () => inventoryApi.getDashboard(),
    enabled: schoolReady && isModuleEnabled('inventory') && bootstrapSettled,
  })

  // Module overview figures. Same query keys as DashboardPage, so the caches are shared.
  const { data: examsData } = useQuery({
    queryKey: ['upcomingExams', activeAcademicYear?.id],
    queryFn: () => examinationsApi.getExams({ kind: 'exam', status: 'SCHEDULED', upcoming: true, page_size: 1, academic_year: activeAcademicYear?.id || undefined }),
    enabled: schoolReady && isModuleEnabled('examinations'),
  })
  const { data: transportData, isLoading: loadingTransportQuery } = useQuery({
    queryKey: ['transportDashboard'],
    queryFn: () => transportApi.getDashboardStats(),
    enabled: schoolReady && isModuleEnabled('transport') && bootstrapSettled,
  })
  const { data: hostelData, isLoading: loadingHostelQuery } = useQuery({
    queryKey: ['hostelDashboard'],
    queryFn: () => hostelApi.getDashboard(),
    enabled: schoolReady && isModuleEnabled('hostel') && bootstrapSettled,
  })

  // Same key as AIInsightsCard so the two share one request.
  const { data: aiData } = useQuery({
    queryKey: ['aiInsights'],
    queryFn: () => tasksApi.getAIInsights(),
    refetchInterval: 5 * 60 * 1000,
  })

  const leadershipRosterGate = isModuleEnabled('students') || isModuleEnabled('admissions')
  const leadershipCurriculumGate = isModuleEnabled('lms') || isModuleEnabled('examinations')
  // Heavy aggregate query — only worth running once the admin opens the section.
  const { data: leadershipApiRes, isLoading: loadingLeadership } = useQuery({
    queryKey: ['leadershipAcademicInsights', activeSchool?.id, activeAcademicYear?.id, today],
    queryFn: () => bootstrapApi.getLeadershipAcademicInsights({
      reference_date: today,
      ...(activeAcademicYear?.id && { academic_year: activeAcademicYear.id }),
    }),
    enabled: schoolReady && insightsOpen && (leadershipRosterGate || leadershipCurriculumGate),
  })

  // ─── Derived values ─────────────────────────────────────────────────────────

  const report = dailyReport?.data
  const hr = hrStats?.data
  const isOffDay = !!report?.is_off_day
  const attendanceReport = viewingPast ? pastReport?.data : report
  const attendanceOffDay = !!attendanceReport?.is_off_day

  const attendanceRate = !isOffDay && expectedStudents(report) > 0
    ? Math.min(100, Math.round((report.present_count / expectedStudents(report)) * 100)) : null
  const collectionRate = fee?.rate ?? null
  const staffPresentPct = !isOffDay && hr?.active_staff > 0
    ? Math.round(((hr.attendance_present_today || 0) / hr.active_staff) * 100) : null

  const attentionLoading = (attendanceOn && loadingAttendance) || (financeOn && loadingFinance) || (hrOn && loadingHR)
  const attentionItems = buildAttentionItems({
    isModuleEnabled,
    isOffDay,
    notMarkedStudents: report ? (report.not_marked_count ?? 0) : undefined,
    unpaidFees: fee?.unpaidCount,
    partialFees: fee?.partialCount,
    feesAllSchools: fee?.isMulti,
    pendingLeave: hr?.pending_leave_applications,
    pendingPayroll: hr?.pending_payroll_approvals,
    staffUnmarked: hr ? Math.max((hr.active_staff || 0) - (hr.attendance_marked_today || 0), 0) : undefined,
    newEnquiries: admissionsData?.data?.count,
    overdueBooks: libraryData?.data?.total_overdue,
    lowStock: inventoryData?.data?.low_stock_count,
    aiAlerts: (aiData?.data?.insights || []).filter((i) => i.type === 'alert').length,
  })

  const quickActions = buildQuickActions({ isModuleEnabled, icons, isPrincipal })

  const moduleCards = buildModuleCards({
    isModuleEnabled, icons, isOffDay, attendanceRate, collectionRate, staffPresentPct,
    examsCount: examsData?.data?.count || 0, admissionsCount: admissionsData?.data?.count || 0,
    transport: transportData?.data, library: libraryData?.data, hostel: hostelData?.data, inventory: inventoryData?.data,
    canSeeHostel: true,
    loading: {
      attendance: attendanceOn && loadingAttendance, finance: financeOn && loadingFinance, hr: hrOn && loadingHR,
      transport: loadingTransportQuery || bootstrapWaiting, hostel: loadingHostelQuery || bootstrapWaiting,
      library: bootstrapWaiting, inventory: bootstrapWaiting,
    },
  })

  const showToday = (attendanceOn && report) || (financeOn && fee) || (hrOn && hr)

  return (
    <div>
      {/* Header */}
      <PageHeader title="Dashboard" subtitle={<>{activeSchool?.name || 'Welcome back'}
            {activeAcademicYear && <span className="text-gray-400"> — {activeAcademicYear.name}</span>}
            {currentTerm && <span className="text-gray-400"> | {currentTerm.name}</span>}</>} className="mb-6" actions={<>
<span className="text-gray-500">
            {new Date().toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'short', year: 'numeric' })}
          </span>
          {isOffDay && (
            <span className="px-2 py-1 rounded-full bg-gray-100 text-gray-700 font-semibold">
              OFF day{report?.off_day_types?.length ? `: ${report.off_day_types.join(', ')}` : ''}
            </span>
          )}
</>} />

      {!academicYearLoading && !hasAcademicYear && (
        <div className="mb-6 flex items-center gap-3 px-4 py-3 bg-amber-50 border border-amber-200 rounded-lg">
          <svg className="w-5 h-5 text-amber-600 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-2.5L13.732 4c-.77-.833-1.964-.833-2.732 0L4.082 16.5c-.77.833.192 2.5 1.732 2.5z" />
          </svg>
          <div className="flex-1">
            <p className="text-sm font-medium text-amber-800">No Academic Session Set</p>
            <p className="text-xs text-amber-600">Create an academic year and set it as current to enable session-aware features.</p>
          </div>
          <Link to="/academics/sessions" className="btn-primary text-xs px-3 py-1.5">Setup Now</Link>
        </div>
      )}

      <AttentionStrip items={attentionItems} loading={attentionLoading} />

      {/* KPI row */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-6">
        <StatCard
          label="Total Students"
          value={report?.total_students ?? '—'}
          subtitle={report ? (isOffDay ? 'OFF day' : `${report.present_count} present today`) : undefined}
          icon={icons.students}
          color="blue"
          href="/students"
          loading={attendanceOn && loadingAttendance}
        />
        <StatCard
          label="Attendance Rate"
          value={isOffDay ? 'N/A' : attendanceRate != null ? `${attendanceRate}%` : '—'}
          subtitle={isOffDay ? 'OFF day' : report ? `${report.absent_count} absent` : undefined}
          icon={icons.attendance}
          color={isOffDay || attendanceRate == null ? 'gray' : attendanceRate >= 90 ? 'green' : attendanceRate >= 75 ? 'amber' : 'red'}
          href="/attendance/register"
          loading={attendanceOn && loadingAttendance}
        />
        <StatCard
          label="Monthly Fee Collection"
          value={collectionRate != null ? `${collectionRate}%` : '—'}
          subtitle={fee ? `Monthly fees · Rs. ${fee.totalPending.toLocaleString()} pending${fee.isMulti ? ' · all schools' : ''}` : undefined}
          icon={icons.finance}
          color={collectionRate == null ? 'gray' : collectionRate >= 80 ? 'green' : collectionRate >= 50 ? 'amber' : 'orange'}
          href="/finance"
          loading={financeOn && loadingFinance}
        />
        <StatCard
          label="Staff Present"
          value={isOffDay ? 'N/A' : staffPresentPct != null ? `${staffPresentPct}%` : hr ? `${hr.total_staff}` : '—'}
          subtitle={hr ? (isOffDay ? 'OFF day' : (staffPresentPct != null ? `${hr.staff_on_leave_today || 0} on leave` : 'total staff')) : undefined}
          icon={icons.staff}
          color={isOffDay ? 'gray' : 'purple'}
          href="/hr/attendance"
          loading={hrOn && loadingHR}
        />
      </div>

      <div className="mb-6"><AcademicCalendarWidget /></div>

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">
        {/* Left column */}
        <div className="lg:col-span-3 space-y-6">
          {moduleCards.length > 0 && (
            <div>
              <h2 className="text-sm font-semibold text-gray-900 mb-3">Module Overview</h2>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
                {moduleCards.map(({ key, ...props }) => (
                  <ModuleHealthCard key={key} {...props} />
                ))}
              </div>
            </div>
          )}
          {showToday && (
            <div className="card space-y-5">
              <h2 className="text-sm font-semibold text-gray-900">Today at a glance</h2>

              {attendanceOn && report && (
                <div>
                  <div className="flex items-center justify-between mb-2">
                    <p className="text-xs font-medium text-gray-500 uppercase tracking-wide">Student attendance</p>
                    <DateStepper date={attendanceDate} today={localToday} onChange={setAttendanceDate} />
                    <Link to="/attendance/register" className="text-xs text-sky-600 hover:text-sky-700 font-medium">View details</Link>
                  </div>
                  {viewingPast && !attendanceReport ? (
                    <p className="text-sm text-gray-500">{loadingPastReport ? 'Loading…' : 'No data for this day.'}</p>
                  ) : attendanceOffDay ? (
                    <p className="text-sm text-gray-600">Attendance is not applicable {viewingPast ? 'on this day' : 'today'}.</p>
                  ) : (
                    <AttendanceBreakdown report={attendanceReport} />
                  )}
                </div>
              )}

              {financeOn && fee && (
                <div className="pt-4 border-t border-gray-100">
                  <MonthlyFeeCollectionCard fee={fee} detailsHref="/finance/fees" />
                </div>
              )}

              {hrOn && hr && (
                <div className="pt-4 border-t border-gray-100">
                  <div className="flex items-center justify-between mb-1">
                    <p className="text-xs font-medium text-gray-500 uppercase tracking-wide">Staff</p>
                    <Link to="/hr" className="text-xs text-sky-600 hover:text-sky-700 font-medium">View details</Link>
                  </div>
                  <p className="text-sm text-gray-700">
                    {isOffDay
                      ? 'Staff attendance is not applicable today.'
                      : `${hr.attendance_present_today || 0} of ${hr.active_staff || 0} present · ${hr.staff_on_leave_today || 0} on leave`}
                  </p>
                </div>
              )}
            </div>
          )}

          {/* id is the in-page target of the "AI alerts" attention chip */}
          <div id="ai-insights" className="scroll-mt-4">
            <AIInsightsCard />
          </div>

          <SessionHealthWidget />
          {/* Students and staff the risk scans flag (was on the principal's old home only). */}
          <AIInsightsWidget />
        </div>

        {/* Right column */}
        <div className="lg:col-span-2 space-y-6">
          <div>
            <h2 className="text-sm font-semibold text-gray-900 mb-3">Quick Actions</h2>
            <QuickActionGrid actions={quickActions} />
          </div>

          <div className="card">
            <h2 className="text-sm font-semibold text-gray-900 mb-3">Recent Notifications</h2>
            <NotificationsFeed limit={5} />
          </div>
        </div>
      </div>

      {(leadershipRosterGate || leadershipCurriculumGate) && (
        <div className="mt-8">
          <button
            type="button"
            onClick={() => setInsightsOpen((o) => !o)}
            aria-expanded={insightsOpen}
            className="w-full flex items-center justify-between px-4 py-3 rounded-xl border border-gray-200 bg-white hover:bg-gray-50 text-left"
          >
            <span>
              <span className="block text-sm font-semibold text-gray-900">Academic insights</span>
              <span className="block text-xs text-gray-500">Admissions &amp; departures, curriculum and lesson-plan coverage</span>
            </span>
            <svg className={`w-4 h-4 text-gray-500 transition-transform ${insightsOpen ? 'rotate-180' : ''}`} fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
            </svg>
          </button>
          {insightsOpen && (
            <div className="mt-4">
              <LeadershipInsightsPanels
                data={leadershipApiRes?.data}
                loading={loadingLeadership}
                showRoster={leadershipRosterGate}
                showCurriculum={leadershipCurriculumGate}
              />
            </div>
          )}
        </div>
      )}

      <GuideProgressPanel />
    </div>
  )
}
