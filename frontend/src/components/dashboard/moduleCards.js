// The "Module overview" tiles (ModuleHealthCard) of the admin and principal home, one card per module
// the school has on. Pure, so AdminDashboard and DashboardPage build the same cards from the queries
// they already make. Each input is optional: a module whose data has not come back shows "—".

const pctStatus = (value, good, ok) => (value == null ? 'gray' : value >= good ? 'green' : value >= ok ? 'yellow' : 'red')

export function buildModuleCards({
  isModuleEnabled,
  icons,
  isOffDay = false,
  attendanceRate = null,
  collectionRate = null,
  staffPresentPct = null,
  examsCount = 0,
  admissionsCount = 0,
  transport,
  library,
  hostel,
  inventory,
  // Hostel figures are admin and principal only (the API refuses everyone else).
  canSeeHostel = false,
  loading = {},
}) {
  const cards = []

  if (isModuleEnabled('attendance')) {
    cards.push({
      key: 'attendance', icon: icons.attendance, label: 'Attendance',
      metric: isOffDay ? 'N/A' : attendanceRate != null ? `${attendanceRate}%` : '—',
      metricLabel: isOffDay ? 'off day' : 'today',
      status: pctStatus(attendanceRate, 90, 75),
      href: '/attendance/register', loading: loading.attendance,
    })
  }

  if (isModuleEnabled('finance')) {
    cards.push({
      key: 'finance', icon: icons.finance, label: 'Finance',
      metric: collectionRate != null ? `${collectionRate}%` : '—',
      metricLabel: 'collected',
      status: pctStatus(collectionRate, 80, 50),
      href: '/finance', loading: loading.finance,
    })
  }

  if (isModuleEnabled('hr')) {
    cards.push({
      key: 'hr', icon: icons.staff, label: 'HR & Staff',
      metric: isOffDay ? 'N/A' : staffPresentPct != null ? `${staffPresentPct}%` : '—',
      metricLabel: isOffDay ? 'off day' : 'present',
      status: pctStatus(staffPresentPct, 90, 75),
      href: '/hr/attendance', loading: loading.hr,
    })
  }

  if (isModuleEnabled('examinations')) {
    cards.push({
      key: 'exams', icon: icons.exams, label: 'Examinations',
      metric: examsCount, metricLabel: 'upcoming',
      status: 'gray', href: '/academics/exams',
    })
  }

  if (isModuleEnabled('admissions')) {
    cards.push({
      key: 'admissions', icon: icons.admissions, label: 'Admissions',
      metric: admissionsCount, metricLabel: 'new enquiries',
      status: admissionsCount > 0 ? 'yellow' : 'green', href: '/admissions',
    })
  }

  if (isModuleEnabled('transport')) {
    cards.push({
      key: 'transport', icon: icons.transport, label: 'Transport',
      metric: transport?.total_routes || '—', metricLabel: 'routes',
      status: 'gray', href: '/transport', loading: loading.transport,
    })
  }

  if (isModuleEnabled('library')) {
    const overdue = library?.total_overdue || 0
    cards.push({
      key: 'library', icon: icons.library, label: 'Library',
      metric: overdue > 0 ? overdue : library?.total_books || '—',
      metricLabel: overdue > 0 ? 'overdue' : 'books',
      status: overdue > 0 ? 'yellow' : 'green', href: '/library', loading: loading.library,
    })
  }

  if (isModuleEnabled('hostel') && canSeeHostel) {
    const occupancy = hostel?.total_capacity > 0
      ? Math.round((hostel.current_occupancy / hostel.total_capacity) * 100) : null
    cards.push({
      key: 'hostel', icon: icons.hostel, label: 'Hostel',
      metric: occupancy != null ? `${occupancy}%` : '—',
      metricLabel: 'occupancy',
      status: 'gray', href: '/hostel', loading: loading.hostel,
    })
  }

  if (isModuleEnabled('inventory')) {
    const lowStock = inventory?.low_stock_count || 0
    cards.push({
      key: 'inventory', icon: icons.inventory, label: 'Inventory',
      metric: lowStock > 0 ? lowStock : inventory?.total_items || '—',
      metricLabel: lowStock > 0 ? 'low stock' : 'items',
      status: lowStock > 0 ? 'red' : 'green', href: '/inventory', loading: loading.inventory,
    })
  }

  return cards
}

// Quick actions of the admin and principal home. Every href is a real route (a test checks them
// against App.jsx); "Record Payment" and "Reports" used to point at /finance/fee-payments and /reports,
// which do not exist, so a click bounced back to the dashboard.
export function buildQuickActions({ isModuleEnabled, icons, isPrincipal }) {
  const actions = []
  if (isPrincipal) {
    if (isModuleEnabled('academics')) actions.push({ label: 'Lesson Plans', href: '/academics/lesson-plans', icon: icons.lessonPlan })
    if (isModuleEnabled('examinations')) actions.push({ label: 'Examinations', href: '/academics/exams', icon: icons.exams })
    actions.push({ label: 'Classes', href: '/classes', icon: icons.academics })
  } else {
    if (isModuleEnabled('finance')) actions.push({ label: 'Record Payment', href: '/finance/fees/collect', icon: icons.payment })
    actions.push({ label: 'Add Student', href: '/students', icon: icons.students })
    if (isModuleEnabled('admissions')) actions.push({ label: 'New Enquiry', href: '/admissions/new', icon: icons.admissions })
  }
  if (isModuleEnabled('hr')) actions.push({ label: 'Staff Directory', href: '/hr/staff', icon: icons.staff })
  if (isModuleEnabled('notifications')) actions.push({ label: 'Send Notification', href: '/notifications', icon: icons.notify })
  // The finance dashboard holds the period PDF report (/finance/reports already redirects there).
  if (isModuleEnabled('finance')) actions.push({ label: 'Finance Reports', href: '/finance', icon: icons.reports })
  actions.push({ label: 'School Setup', href: '/school-setup', icon: icons.setup })
  return actions
}
