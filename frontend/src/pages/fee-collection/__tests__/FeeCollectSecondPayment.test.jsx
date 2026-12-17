import { describe, it, expect, vi } from 'vitest'
import { screen, waitFor, fireEvent } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { server } from '../../../test/mocks/server'
import { renderWithProviders } from '../../../test/utils'
import FeeCollectPage from '../FeeCollectPage'
import { totalAfterPayment } from '../feeUtils'

vi.mock('../../../contexts/AuthContext', () => ({
  useAuth: () => ({
    user: { id: 2, role: 'SCHOOL_ADMIN' }, activeSchool: { id: 1, name: 'Test School' },
    effectiveRole: 'SCHOOL_ADMIN', canManageFinance: true, isSchoolAdmin: true, isPrincipal: false,
    isSuperAdmin: false, isStaffMember: false,
  }),
}))
vi.mock('../../../contexts/AcademicYearContext', () => ({
  useAcademicYear: () => ({ activeAcademicYear: { id: 1, name: '2025-2026' } }),
}))
vi.mock('../../../contexts/BackgroundTaskContext', () => ({
  useBackgroundTasks: () => ({ addTask: vi.fn(), tasks: [] }),
}))
vi.mock('../../../components/Toast', () => ({
  useToast: () => ({ addToast: vi.fn(), showSuccess: vi.fn(), showError: vi.fn(), showWarning: vi.fn() }),
}))

const payment = {
  id: 11, student: 5, student_name: 'Ali Hassan', student_roll: '1', class_name: 'Class 1A', account: 1,
  fee_type: 'MONTHLY', month: 10, year: 2026, amount_due: 6000, amount_paid: 1000, balance: 5000, status: 'PARTIAL',
}

// The API stores the total received. The window used to send only the remaining balance, so a
// second payment wiped the first (1,000 then 5,000 was saved as 5,000).
describe('Second payment on a part-paid fee', () => {
  it('adds the new amount to what was already paid', async () => {
    let body
    server.use(
      http.get('/api/finance/fee-payments/', () =>
        HttpResponse.json({ count: 1, next: null, previous: null, results: [payment] })),
      http.get('/api/finance/accounts/', () =>
        HttpResponse.json({ count: 1, next: null, previous: null, results: [{ id: 1, name: 'Main Cash', is_active: true }] })),
      http.patch('/api/finance/fee-payments/11/', async ({ request }) => {
        body = await request.json()
        return HttpResponse.json({ ...payment, ...body })
      }),
    )
    renderWithProviders(<FeeCollectPage />)
    fireEvent.click((await screen.findAllByRole('button', { name: 'Pay' }))[0])
    expect(screen.getByDisplayValue('5000')).toBeInTheDocument()
    expect(screen.getByText('6,000 received in total')).toBeInTheDocument()

    const form = screen.getByRole('button', { name: 'Save Payment' }).closest('form')
    await waitFor(() => expect(form.querySelectorAll('select')[1].options.length).toBe(2))
    fireEvent.change(form.querySelectorAll('select')[1], { target: { value: '1' } })
    fireEvent.submit(form)
    await waitFor(() => expect(body).toBeDefined())
    expect(body.amount_paid).toBe(6000)
    // Blank on this instalment: the first one's receipt number and notes stay.
    expect(body).not.toHaveProperty('receipt_number')
    expect(body).not.toHaveProperty('notes')
  })

  it('adds decimals without rounding errors', () => {
    expect(totalAfterPayment({ amount_paid: '0.10' }, '0.2')).toBe(0.3)
    expect(totalAfterPayment({ amount_paid: 0 }, '1500')).toBe(1500)
  })
})
