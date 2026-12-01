import { render, screen, fireEvent, within } from '@testing-library/react'
import { describe, it, expect, beforeEach } from 'vitest'
import KuickpayPayGuide from '../KuickpayPayGuide'

beforeEach(() => localStorage.clear())

const guide = () => screen.getByTestId('kuickpay-pay-guide')
const pick = (name) => fireEvent.click(screen.getByRole('button', { name }))

describe('KuickpayPayGuide', () => {
  it('asks for a bank first, then shows its steps with the real number and amount', () => {
    render(<KuickpayPayGuide consumerNumber="015203268489" amount="PKR 2,150" />)
    expect(guide().textContent).toContain('Pick your bank to see the steps.')
    pick('HBL')
    expect(screen.getByRole('heading', { name: 'HBL' })).toBeTruthy()
    const text = guide().textContent
    expect(text).toContain('KuickPay')
    expect(text).toContain('015203268489')
    expect(text).toContain('PKR 2,150')
    expect(screen.getByLabelText('Copy 015203268489')).toBeTruthy()
  })

  it('shows a masked sample number, with no copy button, when there is no bill', () => {
    render(<KuickpayPayGuide />)
    pick('Meezan Bank')
    expect(guide().textContent).toContain('33690xxxxxxx')
    expect(guide().textContent).toContain('printed on the fee voucher')
    expect(screen.queryByLabelText(/^Copy /)).toBeNull()
  })

  it('flips between mobile app and internet banking, and flags banks that need the bill added first', () => {
    render(<KuickpayPayGuide consumerNumber="1" />)
    pick('Meezan Bank')
    expect(screen.getByTestId('setup-note')).toBeTruthy()
    expect(guide().textContent).toContain('Bills & Top up')
    fireEvent.click(screen.getByRole('tab', { name: 'Internet banking' }))
    expect(guide().textContent).toContain('Add Bills & Mobile No')
    pick('HBL')
    expect(screen.queryByTestId('setup-note')).toBeNull()
  })

  it('each tab lists only partners that work that way, and keeps the bank when it can', () => {
    render(<KuickpayPayGuide />)
    expect(screen.queryByRole('button', { name: 'Standard Chartered' })).toBeNull()
    pick('UBL')
    fireEvent.click(screen.getByRole('tab', { name: 'ATM' }))
    expect(screen.getByRole('heading', { name: 'UBL' })).toBeTruthy()
    expect(guide().textContent).toContain('New Bill')
    expect(screen.getByRole('button', { name: 'Standard Chartered' })).toBeTruthy()

    fireEvent.click(screen.getByRole('tab', { name: 'Cash at a counter' }))
    expect(screen.getByRole('heading', { name: 'UBL Omni agent' })).toBeTruthy()
    fireEvent.click(screen.getByRole('tab', { name: 'Wallet app' }))
    expect(screen.queryByRole('heading')).toBeNull()
    pick('JazzCash')
    expect(guide().textContent).toContain('Corporate Payments')
  })

  it('filters the list by search', () => {
    render(<KuickpayPayGuide />)
    fireEvent.change(screen.getByLabelText('Search'), { target: { value: 'islami' } })
    const names = screen.getAllByRole('button', { pressed: false }).map((b) => b.textContent)
    expect(names).toEqual(expect.arrayContaining(['BankIslami', 'MCB Islamic Bank', 'Dubai Islamic Bank']))
    expect(names).not.toContain('HBL')
    fireEvent.change(screen.getByLabelText('Search'), { target: { value: 'zzz' } })
    expect(guide().textContent).toContain('Nothing matches')
  })

  it('remembers the last bank for next time', () => {
    const { unmount } = render(<KuickpayPayGuide />)
    fireEvent.click(screen.getByRole('tab', { name: 'Wallet app' }))
    pick('Easypaisa')
    unmount()
    render(<KuickpayPayGuide />)
    expect(screen.getByRole('heading', { name: 'Easypaisa' })).toBeTruthy()
  })

  it('reads right to left in Urdu, with the number kept left to right', () => {
    render(<KuickpayPayGuide lang="ur" consumerNumber="015203268489" />)
    expect(guide().getAttribute('dir')).toBe('rtl')
    pick('HBL')
    const numberStep = within(guide()).getAllByText('015203268489')[0]
    expect(numberStep.closest('[dir="ltr"]')).toBeTruthy()
    expect(guide().textContent).toContain('کنزیومر نمبر')
  })
})
