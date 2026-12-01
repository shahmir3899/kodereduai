import { readFileSync } from 'fs'
import { resolve } from 'path'
import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { buildModuleCards, buildQuickActions } from '../moduleCards'

const icons = new Proxy({}, { get: (_, k) => String(k) })
const allOn = () => true
const onlyOn = (...mods) => (m) => mods.includes(m)

// Every route App.jsx declares, as absolute paths (nested ones are relative to the layout at "/").
const appRoutes = (() => {
  const src = readFileSync(resolve(__dirname, '../../../App.jsx'), 'utf8')
  return new Set([...src.matchAll(/<Route\s+path="([^"]+)"/g)].map((m) => (m[1].startsWith('/') ? m[1] : `/${m[1]}`)))
})()

describe('home quick actions', () => {
  it('admin and principal each get their own list', () => {
    expect(buildQuickActions({ isModuleEnabled: allOn, icons, isPrincipal: false }).map((a) => a.label))
      .toEqual(['Record Payment', 'Add Student', 'New Enquiry', 'Staff Directory', 'Send Notification', 'Finance Reports', 'School Setup'])
    expect(buildQuickActions({ isModuleEnabled: allOn, icons, isPrincipal: true }).map((a) => a.label))
      .toEqual(['Lesson Plans', 'Examinations', 'Classes', 'Staff Directory', 'Send Notification', 'Finance Reports', 'School Setup'])
  })

  it('every link is a real route (Record Payment and Reports used to bounce back home)', () => {
    for (const isPrincipal of [false, true]) {
      for (const a of buildQuickActions({ isModuleEnabled: allOn, icons, isPrincipal })) {
        expect(appRoutes.has(a.href), `${a.label} -> ${a.href}`).toBe(true)
      }
    }
    const admin = buildQuickActions({ isModuleEnabled: allOn, icons, isPrincipal: false })
    expect(admin.find((a) => a.label === 'Record Payment').href).toBe('/finance/fees/collect')
    expect(admin.find((a) => a.label === 'Finance Reports').href).toBe('/finance')
  })

  it('follows the modules the school has on', () => {
    const labels = buildQuickActions({ isModuleEnabled: onlyOn('hr'), icons, isPrincipal: false }).map((a) => a.label)
    expect(labels).toEqual(['Add Student', 'Staff Directory', 'School Setup'])
  })
})

describe('module overview cards', () => {
  it('one card per module that is on, in a fixed order, links are real routes', () => {
    const cards = buildModuleCards({ isModuleEnabled: allOn, icons, canSeeHostel: true })
    expect(cards.map((c) => c.key)).toEqual(['attendance', 'finance', 'hr', 'exams', 'admissions', 'transport', 'library', 'hostel', 'inventory'])
    cards.forEach((c) => expect(appRoutes.has(c.href), c.href).toBe(true))
  })

  it('shows figures and their state', () => {
    const cards = buildModuleCards({
      isModuleEnabled: allOn, icons, canSeeHostel: true, attendanceRate: 92, collectionRate: 45, staffPresentPct: 80,
      examsCount: 3, admissionsCount: 2, transport: { total_routes: 4 }, library: { total_overdue: 5, total_books: 900 },
      hostel: { total_capacity: 200, current_occupancy: 150 }, inventory: { low_stock_count: 0, total_items: 40 },
    })
    const by = Object.fromEntries(cards.map((c) => [c.key, c]))
    expect(by.attendance).toMatchObject({ metric: '92%', status: 'green' })
    expect(by.finance).toMatchObject({ metric: '45%', status: 'red' })
    expect(by.hr).toMatchObject({ metric: '80%', status: 'yellow' })
    expect(by.library).toMatchObject({ metric: 5, metricLabel: 'overdue' })
    expect(by.hostel.metric).toBe('75%')
    expect(by.inventory).toMatchObject({ metric: 40, metricLabel: 'items', status: 'green' })
  })

  it('an off day shows N/A, missing data a dash, and hostel only for admin roles', () => {
    const cards = buildModuleCards({ isModuleEnabled: allOn, icons, isOffDay: true })
    const by = Object.fromEntries(cards.map((c) => [c.key, c]))
    expect(by.attendance.metric).toBe('N/A')
    expect(by.hr.metric).toBe('N/A')
    expect(by.finance.metric).toBe('—')
    expect(by.hostel).toBeUndefined()
  })
})

describe('dashboard router', () => {
  it('sends school admin and principal to the same home', async () => {
    vi.resetModules()
    let role = 'PRINCIPAL'
    vi.doMock('../../../contexts/AuthContext', () => ({ useAuth: () => ({ effectiveRole: role }) }))
    vi.doMock('../../../pages/admin-dashboard/AdminDashboard', () => ({ default: () => <p>admin home</p> }))
    vi.doMock('../../../pages/DashboardPage', () => ({ default: () => <p>old home</p> }))
    const { default: DashboardRouter } = await import('../../../pages/DashboardRouter')
    const { unmount } = render(<DashboardRouter />)
    expect(screen.getByText('admin home')).toBeInTheDocument()
    unmount()
    role = 'SCHOOL_ADMIN'
    render(<DashboardRouter />)
    expect(screen.getByText('admin home')).toBeInTheDocument()
  })
})
