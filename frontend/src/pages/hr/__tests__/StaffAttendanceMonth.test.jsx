import { describe, it, expect, vi, beforeEach } from 'vitest'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { server } from '../../../test/mocks/server'
import { renderWithProviders } from '../../../test/utils'
import StaffAttendancePage from '../StaffAttendancePage'

vi.mock('../../../contexts/AuthContext', () => ({
  useAuth: () => ({ user: { id: 1, role: 'SCHOOL_ADMIN' }, activeSchool: { id: 1, name: 'Test School' } }),
}))

const person = (id, name, department, department_name) => ({
  staff_member: id, name, employee_id: `E${id}`, department, department_name,
  cells: ['PRESENT', 'OFF', 'LATE', ...Array(27).fill('UNMARKED')],
  details: [{ date: '2025-11-03', check_in: '08:40', check_out: null, notes: 'Bus broke down' }],
  present: 1, absent: 0, late: 1, half_day: 0, on_leave: 0, unmarked: 27, working_days: 29, off_days: 1,
  attendance_rate: 6.9, previous_rate: 10, rate_change: -3.1, previous: { present: 3 },
})

describe('StaffAttendancePage monthly view', () => {
  let asked
  beforeEach(async () => {
    asked = []
    server.use(http.get('/api/hr/attendance/month/', ({ request }) => {
      const q = new URL(request.url).searchParams
      asked.push(`${q.get('year')}-${q.get('month')}`)
      return HttpResponse.json({
        year: 2025, month: 11, label: 'November 2025', previous_label: 'October 2025',
        days: Array.from({ length: 30 }, (_, i) => ({ day: i + 1, weekday: 'Mon', is_off: i === 1 })),
        staff: [person(1, 'Ali Khan', 5, 'Science'), person(2, 'Sara Ahmed', 6, 'Arts')],
        totals: { attendance_rate: 6.9, previous_rate: 10, rate_change: -3.1, unmarked: 54 },
      })
    }))
    renderWithProviders(<StaffAttendancePage />)
    await userEvent.click(await screen.findByRole('button', { name: 'Monthly' }))
    await screen.findByRole('button', { name: 'Ali Khan' })
  })

  it('steps back a month and cannot go past the current one', async () => {
    expect(screen.getByRole('button', { name: 'Next month' })).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Previous month' }))
    await waitFor(() => expect(asked.length).toBe(2))
    const index = (s) => { const [y, m] = s.split('-').map(Number); return y * 12 + m }
    expect(index(asked[1])).toBe(index(asked[0]) - 1)
    expect(screen.getByRole('button', { name: 'Next month' })).toBeEnabled()
  })

  it('filters by department and by name', async () => {
    await userEvent.selectOptions(screen.getByLabelText('Department'), 'Arts')
    expect(screen.queryByRole('button', { name: 'Ali Khan' })).toBeNull()
    await userEvent.selectOptions(screen.getByLabelText('Department'), '')
    await userEvent.type(screen.getByLabelText('Search name or ID'), 'ali')
    expect(screen.queryByRole('button', { name: 'Sara Ahmed' })).toBeNull()
  })

  it('opens one person with times, notes and last month', async () => {
    await userEvent.click(screen.getByRole('button', { name: 'Ali Khan' }))
    const dialog = within(await screen.findByRole('dialog'))
    expect(dialog.getByText('Bus broke down')).toBeInTheDocument()
    expect(dialog.getByText('last month 3')).toBeInTheDocument()
  })
})
