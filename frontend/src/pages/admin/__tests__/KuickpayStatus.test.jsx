import { describe, expect, it, vi } from 'vitest'
import { screen } from '@testing-library/react'
import { renderWithProviders } from '../../../test/utils'
import KuickpayTab from '../KuickpayTab'
import ActivityTab from '../ActivityTab'
import { activityLogApi, financeApi } from '../../../services/api'

vi.mock('../../../services/api', () => ({
  financeApi: { getKuickpayStatus: vi.fn() }, schoolsApi: {}, activityLogApi: { getAll: vi.fn() },
}))

const mapping = (id, school, over) => ({
  id, school_id: id, school, biller_id: 1, biller: 'K', settlement_account: 'S', settlement_account_id: 9, due_day: 10,
  is_enabled: true, ...over,
})

describe('Kuickpay tab: school status', () => {
  it('shows one status per school', async () => {
    financeApi.getKuickpayStatus.mockResolvedValue({ data: {
      settings: {}, endpoints: [], summary: {}, recent_transactions: [], recent_callbacks: [],
      billers: [{ id: 1, name: 'K', prefix: '1', mode: 'PROD', is_enabled: false }],
      mappings: [
        mapping(1, 'Alpha', { status: 'BILLER_OFF' }),
        mapping(2, 'Beta', { status: 'LIVE' }),
      ],
    } })
    renderWithProviders(<KuickpayTab />)
    // Cards (phone) and table (desktop) are both in the page.
    expect(await screen.findAllByText('Biller off')).toHaveLength(2)
    expect(screen.getAllByText('Live')).toHaveLength(2)
  })
})

describe('Activity tab: what changed', () => {
  it('lists old and new values, and ignores other shapes', async () => {
    const entry = (id, action, changes) => ({ id, action, target_type: 'School', target_repr: `S${id}`, created_at: '2026-12-17T10:00:00Z', metadata: { changes } })
    activityLogApi.getAll.mockResolvedValue({ data: { count: 2, results: [
      entry(1, 'voucher_settings_update', { 'voucher_show.logo': [true, false], voucher_bank_account_ids: [null, 'HBL (#3)'] }),
      entry(2, 'roll_renumber', [{ student_id: 4 }]),
    ] } })
    renderWithProviders(<ActivityTab />)
    expect(await screen.findByText('Logo: on → off')).toBeInTheDocument()
    expect(screen.getByText('Accounts printed: none → HBL (#3)')).toBeInTheDocument()
    expect(screen.getByText('S2', { exact: false })).toBeInTheDocument()
  })
})
