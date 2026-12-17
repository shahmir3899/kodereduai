import { describe, it, expect, vi, beforeEach } from 'vitest'
import { screen, waitFor, fireEvent } from '@testing-library/react'
import { renderWithProviders } from '../../../test/utils'
import { MappingFormModal } from '../KuickpayForms'
import { financeApi, schoolsApi } from '../../../services/api'

vi.mock('../../../services/api', () => ({
  financeApi: {
    createKuickpayMapping: vi.fn(),
    updateKuickpayMapping: vi.fn(),
    getKuickpayBankAccounts: vi.fn(),
    getKuickpaySwitchPreview: vi.fn(),
  },
  schoolsApi: { getAllSchools: vi.fn() },
}))

const mapping = {
  id: 4, school_id: 2, school: 'Branch 2', biller_id: 1, settlement_account_id: 24,
  due_day: 10, is_enabled: true,
}

describe('MappingFormModal', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    financeApi.getKuickpayBankAccounts.mockResolvedValue({ data: [{ id: 24, name: 'Kuickpay Settlement' }] })
    financeApi.updateKuickpayMapping.mockResolvedValue({ data: {} })
  })

  it('says the account is for Kuickpay money and asks nothing about vouchers', async () => {
    renderWithProviders(
      <MappingFormModal mapping={mapping} billers={[{ id: 1, name: 'K', prefix: '12345', mode: 'UAT' }]}
        mappedSchoolIds={new Set([2])} confirm={vi.fn()} onClose={vi.fn()} />,
    )
    expect(screen.getByText(/Account for Kuickpay money/)).toBeInTheDocument()
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    await waitFor(() => expect(financeApi.updateKuickpayMapping).toHaveBeenCalledWith(4, { biller: 1, settlement_account: 24, due_day: 10 }))
  })

  it('leaves the due day out of a new mapping when blank, so the school keeps its own', async () => {
    schoolsApi.getAllSchools.mockResolvedValue({ data: { results: [{ id: 3, name: 'Branch 3' }] } })
    financeApi.createKuickpayMapping.mockResolvedValue({ data: {} })
    renderWithProviders(
      <MappingFormModal mapping={null} billers={[{ id: 1, name: 'K', prefix: '12345', mode: 'UAT' }]}
        mappedSchoolIds={new Set()} confirm={vi.fn()} onClose={vi.fn()} />,
    )
    await screen.findByRole('option', { name: 'Branch 3' })
    const [school, biller, account] = screen.getAllByRole('combobox')
    fireEvent.change(school, { target: { value: '3' } })
    fireEvent.change(biller, { target: { value: '1' } })
    await screen.findByRole('option', { name: 'Kuickpay Settlement' })
    fireEvent.change(account, { target: { value: '24' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add mapping' }))
    await waitFor(() => expect(financeApi.createKuickpayMapping).toHaveBeenCalled())
    const sent = financeApi.createKuickpayMapping.mock.calls[0][0]
    expect(sent.school).toBe(3)
    expect(sent).not.toHaveProperty('due_day')
  })
})
