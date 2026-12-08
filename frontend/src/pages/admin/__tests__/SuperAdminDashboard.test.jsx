import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { ToastProvider } from '../../../components/Toast'
import SuperAdminDashboard from '../../SuperAdminDashboard'
import { schoolsApi, usersApi, activityLogApi } from '../../../services/api'

vi.mock('../../../services/api', () => {
  const page = (results) => Promise.resolve({ data: { count: results.length, next: null, results } })
  return {
    schoolsApi: {
      getPlatformStats: vi.fn(() => Promise.resolve({ data: { active_schools: 3, total_schools: 4 } })),
      getDemoInsights: vi.fn(() => Promise.resolve({ data: {} })),
      getAllSchools: vi.fn(() => page([])),
    },
    usersApi: {
      getUsers: vi.fn(() => page([{ id: 7, username: 'ali', first_name: 'Ali', last_name: 'Khan', role: 'STAFF', is_active: true }])),
      updateUser: vi.fn(() => Promise.resolve({ data: {} })),
    },
    organizationsApi: { getAll: vi.fn(() => page([])) },
    membershipsApi: { getAll: vi.fn(() => page([])) },
    activityLogApi: { getAll: vi.fn(() => page([])) },
    questionPaperApi: {
      getPaperAiStatus: vi.fn(() => Promise.resolve({ data: { available: false } })),
      checkPaperAi: vi.fn(() => Promise.resolve({ data: { available: true, detail: 'AI reading is working.' } })),
    },
    financeApi: { getKuickpayStatus: vi.fn() },
  }
})

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <ToastProvider><SuperAdminDashboard /></ToastProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  )
}

const tab = (name) => screen.getByRole('button', { name })

describe('SuperAdminDashboard', () => {
  beforeEach(() => vi.clearAllMocks())

  it('checks the paper reading AI', async () => {
    renderPage()
    expect(await screen.findByText('Off')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Check now' }))
    expect(await screen.findByText('AI reading is working.')).toBeInTheDocument()
    expect(screen.getByText('On')).toBeInTheDocument()
  })

  it('loads a tab only when it is first opened', async () => {
    renderPage()
    expect(await screen.findByText('Active Schools')).toBeInTheDocument()
    expect(usersApi.getUsers).not.toHaveBeenCalled()
    expect(schoolsApi.getAllSchools).not.toHaveBeenCalled()
    expect(activityLogApi.getAll).not.toHaveBeenCalled()

    await userEvent.click(tab('Users'))
    expect(await screen.findAllByText('Ali Khan')).not.toHaveLength(0)
    expect(usersApi.getUsers).toHaveBeenCalledTimes(1)
  })

  it('shows an error with a retry instead of an empty list', async () => {
    schoolsApi.getAllSchools.mockRejectedValueOnce({ response: { status: 500 } })
    renderPage()
    await userEvent.click(tab('Schools'))
    expect(await screen.findByText(/Could not load schools/)).toBeInTheDocument()
    expect(screen.queryByText(/No schools yet/)).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText(/No schools yet/)).toBeInTheDocument()
  })

  it('asks before deactivating a user', async () => {
    renderPage()
    await userEvent.click(tab('Users'))
    await screen.findAllByText('Ali Khan')
    await userEvent.click(screen.getAllByRole('button', { name: 'Deactivate' })[0])
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText(/Deactivate "Ali Khan"/)).toBeInTheDocument()
    expect(usersApi.updateUser).not.toHaveBeenCalled()

    await userEvent.click(within(dialog).getByRole('button', { name: 'Deactivate' }))
    expect(usersApi.updateUser).toHaveBeenCalledWith(7, { is_active: false })
  })
})
