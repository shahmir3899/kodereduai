import { describe, it, expect, vi } from 'vitest'
import { screen, fireEvent } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { server } from '../../../test/mocks/server'
import { renderWithProviders } from '../../../test/utils'
import FeeSetupPage from '../FeeSetupPage'

// The same objects on every render, as the real contexts give: new ones would re-run the page's effects for ever.
const stable = vi.hoisted(() => ({
  auth: { user: { id: 2, role: 'SCHOOL_ADMIN' }, activeSchool: { id: 1, name: 'Test School' }, isSchoolAdmin: true },
  year: { activeAcademicYear: { id: 1, name: '2025-2026' } },
  classes: { sessionClasses: [{ id: 7, class_obj: 3, display_name: 'Class 1', section: 'A', label: 'Class 1 - A' }], isLoading: false },
}))
vi.mock('../../../contexts/AuthContext', () => ({ useAuth: () => stable.auth }))
vi.mock('../../../contexts/AcademicYearContext', () => ({ useAcademicYear: () => stable.year }))
vi.mock('../../../hooks/useSessionClasses', () => ({ useSessionClasses: () => stable.classes }))
vi.mock('../../../contexts/BackgroundTaskContext', () => ({
  useBackgroundTasks: () => ({ addTask: vi.fn(), tasks: [] }),
}))
vi.mock('../../../components/Toast', () => ({
  useToast: () => ({ addToast: vi.fn(), showSuccess: vi.fn(), showError: vi.fn(), showWarning: vi.fn() }),
}))

const list = (results) => HttpResponse.json({ count: results.length, next: null, previous: null, results })

// Choosing a class here used a variable that had been deleted, so the whole page crashed.
describe('Fee Setup: Student Discounts', () => {
  it('lists the class and counts the students with a discount', async () => {
    server.use(
      http.get('/api/students/', () => list([{ id: 1, name: 'Ali Hassan', roll_number: '1' }, { id: 2, name: 'Sara Khan', roll_number: '2' }])),
      http.get('/api/finance/student-discounts/', () => list([{ id: 9, student: 2, discount: 4, scholarship: null }])),
      http.get('/api/finance/discounts/', () => list([{ id: 4, name: 'Sibling', discount_type: 'PERCENTAGE', value: '10' }])),
      http.get('/api/finance/*', () => list([])),
    )
    renderWithProviders(<FeeSetupPage />)
    fireEvent.click(screen.getByRole('button', { name: 'Student Discounts' }))
    const select = document.querySelector('select')
    fireEvent.change(select, { target: { value: [...select.options].at(-1).value } })
    expect(await screen.findByText('Sara Khan')).toBeInTheDocument()
    expect(await screen.findByText('1 with discounts')).toBeInTheDocument()
  })
})
