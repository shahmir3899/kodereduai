import { schoolToday } from '../utils/schoolTime'
import { useEffect, useState } from 'react'
import Field from '../components/ui/Field'
import { TONE } from '../components/ui/statusTones'
import PageHeader from '../components/ui/PageHeader'
import EmptyState from '../components/ui/EmptyState'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { financeApi } from '../services/api'
import { useAuth } from '../contexts/AuthContext'
import { useToast } from '../components/Toast'
import { getErrorMessage } from '../utils/errorUtils'
import { useConfirmModal } from '../components/ConfirmModal'
import Badge from '../components/ui/Badge'
import { Skeleton, SkeletonTable } from '../components/ui/Skeleton'
import { useEscapeKey } from '../hooks/useEscapeKey'
import Button from '../components/ui/Button'
import LoadingState from '../components/ui/LoadingState'
import CopyableNumber from '../components/CopyableNumber'
import { bankSummary } from '../utils/bankDetails'

const NO_BANK = { bank_name: '', account_title: '', account_number: '', iban: '' }

const ACCOUNT_TYPES = [
  { value: 'CASH', label: 'Cash' },
  { value: 'BANK', label: 'Bank' },
  { value: 'PERSON', label: 'Person' },
]

const typeColors = {
  CASH: TONE.success,
  BANK: TONE.info,
  PERSON: TONE.accent,
}

export default function AccountsPage() {
  const queryClient = useQueryClient()
  const { user, isStaffMember, isPrincipal, canManageFinance } = useAuth()
  const toast = useToast()
  const { confirm, ConfirmModalRoot } = useConfirmModal()
  const canManageAccounts = !isStaffMember
  // close_month is admin-only on the API (finance managers are read-only in finance), so the button would only end in a 403.
  const canCloseMonth = canManageAccounts && !canManageFinance
  const canRecordTransactions = true // Staff can record transfers (backend limits to staff_visible accounts)
  const hasMultipleSchools = !isStaffMember && (user?.schools?.length > 1 || user?.is_super_admin)
  const [activeTab, setActiveTab] = useState(isPrincipal ? 'accounts' : (isStaffMember ? 'manage' : 'balances'))

  // Balance filters
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')

  // Account modal
  const [showAccountModal, setShowAccountModal] = useState(false)
  const [editingAccount, setEditingAccount] = useState(null)
  const [accountForm, setAccountForm] = useState({
    name: '', account_type: 'CASH', opening_balance: '', staff_visible: true, ...NO_BANK
  })

  // Transfer modal
  const [showTransferModal, setShowTransferModal] = useState(false)
  const [transferConfirmStep, setTransferConfirmStep] = useState(false)
  const [transferForm, setTransferForm] = useState({
    from_account: '', to_account: '', amount: '', date: schoolToday(), description: ''
  })

  // Transfer filters
  const [tfrDateFrom, setTfrDateFrom] = useState('')
  const [tfrDateTo, setTfrDateTo] = useState('')

  // Ledger filters
  const [ledgerAccountId, setLedgerAccountId] = useState('')
  const [ledgerDateFrom, setLedgerDateFrom] = useState('')
  const [ledgerDateTo, setLedgerDateTo] = useState('')
  const [isDownloadingLedgerPdf, setIsDownloadingLedgerPdf] = useState(false)
  const [isDownloadingLedgerExcel, setIsDownloadingLedgerExcel] = useState(false)

  const toIsoDate = (dt) => {
    const y = dt.getFullYear()
    const m = String(dt.getMonth() + 1).padStart(2, '0')
    const d = String(dt.getDate()).padStart(2, '0')
    return `${y}-${m}-${d}`
  }

  const applyLedgerQuickRange = (days) => {
    const end = new Date()
    const start = new Date()
    start.setDate(end.getDate() - days + 1)
    setLedgerDateFrom(toIsoDate(start))
    setLedgerDateTo(toIsoDate(end))
  }

  // Close month modal
  const [showCloseMonthModal, setShowCloseMonthModal] = useState(false)
  const [closeMonthConfirmed, setCloseMonthConfirmed] = useState(false)
  const now = new Date()
  const [closeMonthForm, setCloseMonthForm] = useState({
    year: now.getMonth() === 0 ? now.getFullYear() - 1 : now.getFullYear(),
    month: now.getMonth() === 0 ? 12 : now.getMonth(),
  })

  // Queries
  const { data: balancesData, isLoading: balancesLoading } = useQuery({
    queryKey: ['accountBalances', dateFrom, dateTo],
    queryFn: () => financeApi.getAccountBalances({
      ...(dateFrom && { date_from: dateFrom }),
      ...(dateTo && { date_to: dateTo }),
    }),
    enabled: !hasMultipleSchools,
  })

  const { data: balancesAllData, isLoading: balancesAllLoading } = useQuery({
    queryKey: ['accountBalancesAll', dateFrom, dateTo],
    queryFn: () => financeApi.getAccountBalancesAll({
      ...(dateFrom && { date_from: dateFrom }),
      ...(dateTo && { date_to: dateTo }),
    }),
    enabled: hasMultipleSchools,
  })

  const { data: accountsData, isLoading: accountsLoading } = useQuery({
    queryKey: ['accounts'],
    queryFn: () => financeApi.getAccounts({ page_size: 9999 }),
  })

  const { data: transfersData, isLoading: transfersLoading } = useQuery({
    queryKey: ['transfers', tfrDateFrom, tfrDateTo],
    queryFn: () => financeApi.getTransfers({
      ...(tfrDateFrom && { date_from: tfrDateFrom }),
      ...(tfrDateTo && { date_to: tfrDateTo }),
    }),
  })

  const { data: ledgerData, isLoading: ledgerLoading, isError: ledgerError, error: ledgerErrorObj } = useQuery({
    queryKey: ['accountLedger', ledgerAccountId, ledgerDateFrom, ledgerDateTo],
    queryFn: () => financeApi.getAccountLedger({
      account_id: ledgerAccountId,
      ordering: 'desc',
      ...(ledgerDateFrom && { date_from: ledgerDateFrom }),
      ...(ledgerDateTo && { date_to: ledgerDateTo }),
    }),
    enabled: !!ledgerAccountId,
  })

  // Mutations
  const createAccountMutation = useMutation({
    mutationFn: (data) => financeApi.createAccount(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['accounts'] })
      queryClient.invalidateQueries({ queryKey: ['accountBalances'] })
      toast.showSuccess('Account created')
      closeAccountModal()
    },
  })

  const updateAccountMutation = useMutation({
    mutationFn: ({ id, data }) => financeApi.updateAccount(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['accounts'] })
      queryClient.invalidateQueries({ queryKey: ['accountBalances'] })
      toast.showSuccess('Account updated')
      closeAccountModal()
    },
  })

  const deleteAccountMutation = useMutation({
    mutationFn: (id) => financeApi.deleteAccount(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['accounts'] })
      queryClient.invalidateQueries({ queryKey: ['accountBalances'] })
    },
    onError: (err) => toast.showError(err.response?.data?.detail || 'Failed to delete account'),
  })

  const createTransferMutation = useMutation({
    mutationFn: (data) => financeApi.createTransfer(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['transfers'] })
      queryClient.invalidateQueries({ queryKey: ['accountBalances'] })
      // Balances shown on the Manage Accounts cards come from ['accounts'], not accountBalances.
      queryClient.invalidateQueries({ queryKey: ['accounts'] })
      toast.showSuccess('Transfer recorded')
      closeTransferModal()
    },
  })

  const deleteTransferMutation = useMutation({
    mutationFn: (id) => financeApi.deleteTransfer(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['transfers'] })
      queryClient.invalidateQueries({ queryKey: ['accountBalances'] })
    },
  })

  // Monthly closings
  const { data: closingsData } = useQuery({
    queryKey: ['monthlyClosings'],
    queryFn: () => financeApi.getClosings({ page_size: 9999 }),
    enabled: canManageAccounts,
  })
  const closingsList = closingsData?.data || []
  const lastClosed = closingsList.length > 0 ? closingsList[0] : null

  const closeMonthMutation = useMutation({
    mutationFn: (data) => financeApi.closeMonth(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['monthlyClosings'] })
      queryClient.invalidateQueries({ queryKey: ['accountBalances'] })
      queryClient.invalidateQueries({ queryKey: ['accountBalancesAll'] })
      toast.showSuccess('Month closed')
      setShowCloseMonthModal(false)
    },
  })

  const closeAccountModal = () => {
    setShowAccountModal(false)
    setEditingAccount(null)
    setAccountForm({ name: '', account_type: 'CASH', opening_balance: '', staff_visible: true, ...NO_BANK })
  }

  const closeTransferModal = () => {
    setShowTransferModal(false)
    setTransferConfirmStep(false)
    setTransferForm({ from_account: '', to_account: '', amount: '', date: schoolToday(), description: '' })
  }

  useEscapeKey(closeAccountModal, showAccountModal)
  useEscapeKey(closeTransferModal, showTransferModal)
  useEscapeKey(() => setShowCloseMonthModal(false), showCloseMonthModal)

  const openEditAccount = (account) => {
    setEditingAccount(account)
    setAccountForm({
      name: account.name,
      account_type: account.account_type,
      opening_balance: account.opening_balance,
      staff_visible: account.staff_visible !== false,
      bank_name: account.bank_name || '',
      account_title: account.account_title || '',
      account_number: account.account_number || '',
      iban: account.iban || '',
    })
    setShowAccountModal(true)
  }

  const handleAccountSubmit = (e) => {
    e.preventDefault()
    const data = {
      ...accountForm,
      opening_balance: parseFloat(accountForm.opening_balance || 0),
      staff_visible: accountForm.staff_visible,
      // Switching an account away from Bank clears its bank details rather than leaving them behind.
      ...(accountForm.account_type !== 'BANK' && NO_BANK),
    }
    if (editingAccount) {
      updateAccountMutation.mutate({ id: editingAccount.id, data })
    } else {
      createAccountMutation.mutate(data)
    }
  }

  const handleTransferSubmit = (e) => {
    e.preventDefault()
    createTransferMutation.mutate({
      ...transferForm,
      from_account: parseInt(transferForm.from_account),
      to_account: parseInt(transferForm.to_account),
      amount: parseFloat(transferForm.amount),
    })
  }

  const handleDownloadLedger = async () => {
    if (!ledgerAccountId) {
      toast.showWarning('Please select an account first')
      return
    }
    setIsDownloadingLedgerExcel(true)
    try {
      const response = await financeApi.exportLedger({
        account_id: ledgerAccountId,
        ...(ledgerDateFrom && { date_from: ledgerDateFrom }),
        ...(ledgerDateTo && { date_to: ledgerDateTo }),
      })
      // Create blob and trigger download
      const url = window.URL.createObjectURL(new Blob([response.data]))
      const link = document.createElement('a')
      link.href = url
      const filename = response.headers['content-disposition']
        ?.split('filename=')[1]
        ?.replace(/"/g, '') || 'ledger.xlsx'
      link.setAttribute('download', filename)
      document.body.appendChild(link)
      link.click()
      link.parentNode.removeChild(link)
      window.URL.revokeObjectURL(url)
      toast.showSuccess('Ledger downloaded successfully')
    } catch (error) {
      console.error('Error downloading ledger:', error)
      toast.showError('Failed to download ledger')
    } finally {
      setIsDownloadingLedgerExcel(false)
    }
  }

  const handleDownloadLedgerPdf = async () => {
    if (!ledgerAccountId) {
      toast.showWarning('Please select an account first')
      return
    }
    setIsDownloadingLedgerPdf(true)
    try {
      const response = await financeApi.exportLedgerPdf({
        account_id: ledgerAccountId,
        ...(ledgerDateFrom && { date_from: ledgerDateFrom }),
        ...(ledgerDateTo && { date_to: ledgerDateTo }),
      })
      const url = window.URL.createObjectURL(new Blob([response.data], { type: 'application/pdf' }))
      const link = document.createElement('a')
      link.href = url
      const filename = response.headers['content-disposition']
        ?.split('filename=')[1]
        ?.replace(/"/g, '') || 'ledger.pdf'
      link.setAttribute('download', filename)
      document.body.appendChild(link)
      link.click()
      link.parentNode.removeChild(link)
      window.URL.revokeObjectURL(url)
      toast.showSuccess('Ledger PDF downloaded successfully')
    } catch (error) {
      console.error('Error downloading ledger PDF:', error)
      toast.showError('Failed to download ledger PDF')
    } finally {
      setIsDownloadingLedgerPdf(false)
    }
  }

  const balances = balancesData?.data?.accounts || []
  const grandTotal = balancesData?.data?.grand_total || 0
  const balanceGroups = balancesAllData?.data?.groups || []
  const balanceShared = balancesAllData?.data?.shared || { accounts: [], subtotal: 0 }
  const grandTotalAll = balancesAllData?.data?.grand_total || 0
  const accountListAll = accountsData?.data?.results || accountsData?.data || []
  // Principal: only see school-owned accounts in manage tab; all accounts available for transfer "To"
  const accountList = isPrincipal ? accountListAll.filter(a => a.school !== null) : accountListAll
  const fromAccountList = isPrincipal ? accountListAll.filter(a => a.school !== null) : accountListAll
  const transferList = transfersData?.data?.results || transfersData?.data || []
  const ledgerPayload = ledgerData?.data

  useEffect(() => {
    if (!ledgerAccountId && accountListAll.length > 0) {
      setLedgerAccountId(String(accountListAll[0].id))
    }
  }, [ledgerAccountId, accountListAll])

  const tabs = isPrincipal
    ? [{ key: 'accounts', label: 'Accounts' }, { key: 'transfers', label: 'Transfers' }, { key: 'ledger', label: 'Ledger' }]
    : [
        ...(!isStaffMember ? [{ key: 'balances', label: 'Balance Summary' }] : []),
        { key: 'manage', label: 'Manage Accounts' },
        { key: 'transfers', label: 'Transfers' },
        { key: 'ledger', label: 'Ledger' },
      ]

  return (
    <div>
      <PageHeader title="Accounts" subtitle="Track where money flows" className="mb-6" actions={<>
{canCloseMonth && (activeTab === 'balances' || activeTab === 'accounts') && (
            <button
              onClick={() => setShowCloseMonthModal(true)}
              className="px-4 py-2 bg-amber-600 text-white rounded-lg hover:bg-amber-700 text-sm"
            >
              Close Month
            </button>
          )}
          {canManageAccounts && (activeTab === 'manage' || activeTab === 'accounts') && (
            <Button onClick={() => setShowAccountModal(true)}>
              Add Account
            </Button>
          )}
          {canRecordTransactions && activeTab === 'transfers' && (
            <Button onClick={() => setShowTransferModal(true)}>
              Record Transfer
            </Button>
          )}
</>} />

      {/* Tabs */}
      <div className="flex gap-1 mb-6 bg-gray-100 rounded-lg p-1 w-fit">
        {tabs.map(tab => (
          <button
            key={tab.key}
            onClick={() => setActiveTab(tab.key)}
            className={`px-4 py-2 rounded-md text-sm font-medium transition-colors ${
              activeTab === tab.key ? 'bg-white text-gray-900 shadow-sm' : 'text-gray-600 hover:text-gray-900'
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Tab: Principal merged Accounts (balances + manage) */}
      {activeTab === 'accounts' && (
        <div>
          <div className="card mb-6">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">From Date</label>
                <input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} className="input-field text-sm" />
              </div>
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">To Date</label>
                <input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} className="input-field text-sm" />
              </div>
            </div>
            {lastClosed && (
              <p className="text-xs text-gray-400 mt-3">
                Last closed: {['','Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][lastClosed.month]} {lastClosed.year}
              </p>
            )}
          </div>

          <PrincipalAccountsView
            balances={balances}
            grandTotal={grandTotal}
            isLoading={balancesLoading}
            accountList={accountList}
            onEdit={(acct) => {
              const full = accountList.find(a => a.id === acct.id)
              if (full) openEditAccount(full)
            }}
            onDelete={async (id) => { const ok = await confirm({ title: 'Delete Account', message: 'Delete this account? This cannot be undone.' }); if (ok) deleteAccountMutation.mutate(id) }}
          />
        </div>
      )}

      {/* Tab: Balance Summary */}
      {activeTab === 'balances' && (
        <div>
          <div className="card mb-6">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">From Date</label>
                <input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} className="input-field text-sm" />
              </div>
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">To Date</label>
                <input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} className="input-field text-sm" />
              </div>
            </div>
            {lastClosed && (
              <p className="text-xs text-gray-400 mt-3">
                Last closed: {['','Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][lastClosed.month]} {lastClosed.year}
              </p>
            )}
          </div>

          {hasMultipleSchools ? (
            <MultiSchoolBalances
              groups={balanceGroups}
              shared={balanceShared}
              grandTotal={grandTotalAll}
              isLoading={balancesAllLoading}
            />
          ) : (
            <SingleSchoolBalances
              balances={balances}
              grandTotal={grandTotal}
              isLoading={balancesLoading}
            />
          )}
        </div>
      )}

      {/* Tab: Manage Accounts */}
      {activeTab === 'manage' && (
        <div className="card">
          {accountsLoading ? (
            <LoadingState />
          ) : accountList.length === 0 ? (
            <div className="p-4 sm:p-6">
              <div className="flex items-center gap-3 flex-wrap">
                <div className="flex items-center gap-2 px-3 py-1.5 rounded-full text-sm bg-blue-100 text-blue-700 ring-2 ring-blue-300">
                  <span className="w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold bg-blue-500 text-white">1</span>
                  Create Accounts
                </div>
                <svg className="w-4 h-4 text-gray-300 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" /></svg>
                <div className="flex items-center gap-2 px-3 py-1.5 rounded-full text-sm bg-gray-100 text-gray-400">
                  <span className="w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold bg-gray-300 text-white">2</span>
                  Record Transactions
                </div>
                <svg className="w-4 h-4 text-gray-300 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" /></svg>
                <div className="flex items-center gap-2 px-3 py-1.5 rounded-full text-sm bg-gray-100 text-gray-400">
                  <span className="w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold bg-gray-300 text-white">3</span>
                  Track Balances
                </div>
              </div>
              <p className="text-sm text-gray-500 mt-3">No accounts yet. Click "+ Add Account" to create your first one.</p>
              <div className="bg-blue-50 border border-blue-200 rounded-lg p-3 mt-3">
                <p className="text-xs text-blue-700">
                  <span className="font-semibold">Tip:</span> Create a Cash and a Bank account to start tracking school finances.
                </p>
              </div>
            </div>
          ) : (
            <>
              {/* Mobile */}
              <div className="sm:hidden space-y-3">
                {accountList.map((account) => (
                  <div key={account.id} className="border rounded-lg p-3">
                    <div className="flex items-center justify-between mb-2">
                      <span className="font-medium text-gray-900">
                        {account.name}
                        {bankSummary(account) && <span className="block text-xs font-normal text-gray-500">{bankSummary(account)}</span>}
                      </span>
                      <div className="flex items-center gap-1">
                        {canManageAccounts && !account.staff_visible && (
                          <Badge tone="warning">Hidden</Badge>
                        )}
                        <span className={`px-2 py-0.5 rounded text-xs font-medium ${typeColors[account.account_type]}`}>
                          {account.account_type}
                        </span>
                      </div>
                    </div>
                    <p className="text-sm text-gray-600">Opening Balance: {Number(account.opening_balance).toLocaleString()}</p>
                    <p className="text-xs text-gray-500">{account.is_active ? 'Active' : 'Inactive'}</p>
                    {canManageAccounts && (
                      <div className="flex gap-2 mt-2">
                        <button onClick={() => openEditAccount(account)} className="text-xs text-primary-600 hover:underline">Edit</button>
                        <button onClick={async () => { const ok = await confirm({ title: 'Delete Account', message: 'Delete this account? This cannot be undone.' }); if (ok) deleteAccountMutation.mutate(account.id) }} className="text-xs text-red-600 hover:underline">Delete</button>
                      </div>
                    )}
                  </div>
                ))}
              </div>

              {/* Desktop */}
              <div className="hidden sm:block overflow-x-auto">
                <table className="min-w-full divide-y divide-gray-200">
                  <thead className="bg-gray-50">
                    <tr>
                      <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Name</th>
                      <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Type</th>
                      <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">Opening Balance</th>
                      <th className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">Status</th>
                      {canManageAccounts && <th className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">Staff Visible</th>}
                      {canManageAccounts && <th className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">Actions</th>}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {accountList.map((account) => (
                      <tr key={account.id}>
                        <td className="px-4 py-3 text-sm font-medium text-gray-900">
                          {account.name}
                          {bankSummary(account) && <span className="block text-xs font-normal text-gray-500">{bankSummary(account)}</span>}
                        </td>
                        <td className="px-4 py-3">
                          <span className={`px-2 py-0.5 rounded text-xs font-medium ${typeColors[account.account_type]}`}>
                            {account.account_type}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-sm text-gray-700 text-right">{Number(account.opening_balance).toLocaleString()}</td>
                        <td className="px-4 py-3 text-center">
                          <span className={`px-2 py-0.5 rounded text-xs font-medium ${account.is_active ? TONE.success : TONE.neutral}`}>
                            {account.is_active ? 'Active' : 'Inactive'}
                          </span>
                        </td>
                        {canManageAccounts && (
                          <td className="px-4 py-3 text-center">
                            <span className={`px-2 py-0.5 rounded text-xs font-medium ${account.staff_visible ? TONE.success : TONE.warning}`}>
                              {account.staff_visible ? 'Yes' : 'Hidden'}
                            </span>
                          </td>
                        )}
                        {canManageAccounts && (
                          <td className="px-4 py-3 text-center">
                            <button onClick={() => openEditAccount(account)} className="text-sm text-primary-600 hover:underline mr-3">Edit</button>
                            <button onClick={async () => { const ok = await confirm({ title: 'Delete Account', message: 'Delete this account? This cannot be undone.' }); if (ok) deleteAccountMutation.mutate(account.id) }} className="text-sm text-red-600 hover:underline">Delete</button>
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      )}

      {/* Tab: Transfers */}
      {activeTab === 'transfers' && (
        <div>
          <div className="card mb-6">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">From Date</label>
                <input type="date" value={tfrDateFrom} onChange={(e) => setTfrDateFrom(e.target.value)} className="input-field text-sm" />
              </div>
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">To Date</label>
                <input type="date" value={tfrDateTo} onChange={(e) => setTfrDateTo(e.target.value)} className="input-field text-sm" />
              </div>
            </div>
          </div>

          <div className="card">
            {transfersLoading ? (
              <LoadingState />
            ) : transferList.length === 0 ? (
              <div className="text-center py-8">
                <p className="text-gray-500 mb-2">No transfers recorded</p>
                <p className="text-sm text-gray-400">Click "Record Transfer" to move funds between accounts</p>
              </div>
            ) : (
              <>
                {/* Mobile */}
                <div className="sm:hidden space-y-3">
                  {transferList.map((tfr) => (
                    <div key={tfr.id} className="border rounded-lg p-3">
                      <div className="flex items-center justify-between mb-1">
                        <span className="text-sm font-medium text-gray-900">{tfr.from_account_name} &rarr; {tfr.to_account_name}</span>
                        <span className="font-bold text-gray-900">{Number(tfr.amount).toLocaleString()}</span>
                      </div>
                      <p className="text-xs text-gray-500">{tfr.date} {tfr.description && `— ${tfr.description}`}</p>
                      {canManageAccounts && (
                        <button
                          onClick={async () => { const ok = await confirm({ title: 'Delete Transfer', message: 'Delete this transfer? This cannot be undone.' }); if (ok) deleteTransferMutation.mutate(tfr.id) }}
                          className="mt-2 text-xs text-red-600 hover:text-red-800"
                        >
                          Delete
                        </button>
                      )}
                    </div>
                  ))}
                </div>

                {/* Desktop */}
                <div className="hidden sm:block overflow-x-auto">
                  <table className="min-w-full divide-y divide-gray-200">
                    <thead className="bg-gray-50">
                      <tr>
                        <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Date</th>
                        <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">From</th>
                        <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">To</th>
                        <th className="px-4 py-3 text-right text-xs font-medium text-gray-500 uppercase">Amount</th>
                        <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">Description</th>
                        {canManageAccounts && <th className="px-4 py-3 text-center text-xs font-medium text-gray-500 uppercase">Actions</th>}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-100">
                      {transferList.map((tfr) => (
                        <tr key={tfr.id}>
                          <td className="px-4 py-3 text-sm text-gray-500">{tfr.date}</td>
                          <td className="px-4 py-3 text-sm text-gray-900">{tfr.from_account_name}</td>
                          <td className="px-4 py-3 text-sm text-gray-900">{tfr.to_account_name}</td>
                          <td className="px-4 py-3 text-sm font-medium text-gray-900 text-right">{Number(tfr.amount).toLocaleString()}</td>
                          <td className="px-4 py-3 text-sm text-gray-600 max-w-xs truncate">{tfr.description || '—'}</td>
                          {canManageAccounts && (
                            <td className="px-4 py-3 text-center">
                              <button onClick={async () => { const ok = await confirm({ title: 'Delete Transfer', message: 'Delete this transfer? This cannot be undone.' }); if (ok) deleteTransferMutation.mutate(tfr.id) }} className="text-sm text-red-600 hover:underline">Delete</button>
                            </td>
                          )}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </div>
        </div>
      )}

      {/* Tab: Ledger */}
      {activeTab === 'ledger' && (
        <div>
          <div className="card mb-6">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-4">
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">Account</label>
                <select
                  value={ledgerAccountId}
                  onChange={(e) => setLedgerAccountId(e.target.value)}
                  className="input-field text-sm"
                >
                  <option value="">-- Select Account --</option>
                  {accountListAll.filter(a => a.is_active).map(a => (
                    <option key={a.id} value={a.id}>{a.name}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">From Date</label>
                <input
                  type="date"
                  value={ledgerDateFrom}
                  onChange={(e) => setLedgerDateFrom(e.target.value)}
                  className="input-field text-sm"
                />
                <div className="flex flex-wrap items-center gap-2 mt-2">
                  <button
                    type="button"
                    onClick={() => applyLedgerQuickRange(30)}
                    className="px-2.5 py-1 rounded-full text-xs border border-gray-300 hover:bg-gray-50"
                  >
                    Last 30 Days
                  </button>
                  <button
                    type="button"
                    onClick={() => applyLedgerQuickRange(60)}
                    className="px-2.5 py-1 rounded-full text-xs border border-gray-300 hover:bg-gray-50"
                  >
                    Last 60 Days
                  </button>
                </div>
              </div>
              <div>
                <label className="block text-xs font-medium text-gray-500 mb-1">To Date</label>
                <input
                  type="date"
                  value={ledgerDateTo}
                  onChange={(e) => setLedgerDateTo(e.target.value)}
                  className="input-field text-sm"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button
                onClick={handleDownloadLedgerPdf}
                disabled={!ledgerAccountId || isDownloadingLedgerPdf}
                className="btn btn-sm btn-outline-primary flex items-center gap-2"
              >
                {isDownloadingLedgerPdf && (
                  <svg className="animate-spin h-4 w-4" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
                    <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle>
                    <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
                  </svg>
                )}
                Download PDF
              </button>
              <button
                onClick={handleDownloadLedger}
                disabled={!ledgerAccountId || isDownloadingLedgerExcel}
                className="btn btn-sm btn-outline-primary flex items-center gap-2"
              >
                {isDownloadingLedgerExcel && (
                  <svg className="animate-spin h-4 w-4" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
                    <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"></circle>
                    <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
                  </svg>
                )}
                Download Excel
              </button>
            </div>
          </div>

          <LedgerView
            payload={ledgerPayload}
            isLoading={ledgerLoading}
            isError={ledgerError}
            error={ledgerErrorObj}
            accountSelected={!!ledgerAccountId}
          />
        </div>
      )}

      {/* Add/Edit Account Modal */}
      {showAccountModal && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/50 p-4">
          <div className="bg-white rounded-lg shadow-xl w-full max-w-md">
            <div className="p-6">
              <h3 className="text-lg font-semibold mb-4">{editingAccount ? 'Edit Account' : 'Add Account'}</h3>
              <form onSubmit={handleAccountSubmit} className="space-y-4">
                <Field label="Account Name">
<input
                    type="text"
                    value={accountForm.name}
                    onChange={(e) => setAccountForm(f => ({ ...f, name: e.target.value }))}
                    className="input-field"
                    required
                    placeholder="e.g. Principal Branch 1"
                  />
</Field>
                <Field label="Type">
<select
                    value={accountForm.account_type}
                    onChange={(e) => setAccountForm(f => ({ ...f, account_type: e.target.value }))}
                    className="input-field"
                  >
                    {ACCOUNT_TYPES.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}
                  </select>
</Field>
                {accountForm.account_type === 'BANK' && (
                  <>
                    <Field label="Bank Name">
                      <input
                        type="text"
                        value={accountForm.bank_name}
                        onChange={(e) => setAccountForm(f => ({ ...f, bank_name: e.target.value }))}
                        className="input-field"
                        maxLength={100}
                        placeholder="e.g. HBL"
                      />
                    </Field>
                    <Field label="Account Title">
                      <input
                        type="text"
                        value={accountForm.account_title}
                        onChange={(e) => setAccountForm(f => ({ ...f, account_title: e.target.value }))}
                        className="input-field"
                        maxLength={100}
                        placeholder="Name the account is held in"
                      />
                    </Field>
                    <Field label="Account Number">
                      <input
                        type="text"
                        value={accountForm.account_number}
                        onChange={(e) => setAccountForm(f => ({ ...f, account_number: e.target.value }))}
                        className="input-field"
                        maxLength={34}
                        placeholder="Letters, digits, spaces and hyphens"
                      />
                    </Field>
                    {editingAccount?.account_number && (
                      <div className="-mt-2"><CopyableNumber value={editingAccount.account_number} textClassName="text-xs" /></div>
                    )}
                    <Field label="IBAN (optional)">
                      <input
                        type="text"
                        value={accountForm.iban}
                        onChange={(e) => setAccountForm(f => ({ ...f, iban: e.target.value }))}
                        className="input-field"
                        maxLength={34}
                        placeholder="e.g. PK36 HABB 0000 0123 4567 8901"
                      />
                    </Field>
                  </>
                )}
                <Field label="Opening Balance (BBF)">
<input
                    type="number"
                    step="0.01"
                    value={accountForm.opening_balance}
                    onChange={(e) => setAccountForm(f => ({ ...f, opening_balance: e.target.value }))}
                    className="input-field"
                    placeholder="0.00"
                  />
</Field>
                {editingAccount && (
                  <div>
                    <label className="flex items-center gap-2 text-sm">
                      <input
                        type="checkbox"
                        checked={accountForm.is_active !== false}
                        onChange={(e) => setAccountForm(f => ({ ...f, is_active: e.target.checked }))}
                        className="rounded"
                      />
                      Active
                    </label>
                  </div>
                )}
                <div>
                  <label className="flex items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      checked={accountForm.staff_visible}
                      onChange={(e) => setAccountForm(f => ({ ...f, staff_visible: e.target.checked }))}
                      className="rounded"
                    />
                    Visible to Staff
                  </label>
                  <p className="text-xs text-gray-400 mt-1 ml-6">Staff members can see this account and its transactions</p>
                </div>
                <div className="flex gap-3 pt-2">
                  <Button variant="secondary" type="button" onClick={closeAccountModal} className="flex-1">
                    Cancel
                  </Button>
                  <Button
 type="submit"
 disabled={createAccountMutation.isPending || updateAccountMutation.isPending}
 className="flex-1"
 >
                    {(createAccountMutation.isPending || updateAccountMutation.isPending) ? 'Saving...' : 'Save'}
                  </Button>
                </div>
                {(createAccountMutation.isError || updateAccountMutation.isError) && (
                  <p className="text-sm text-red-600">{getErrorMessage(createAccountMutation.error || updateAccountMutation.error, 'Failed to save account')}</p>
                )}
              </form>
            </div>
          </div>
        </div>
      )}

      {/* Record Transfer Modal */}
      {/* Close Month Modal */}
      {canCloseMonth && showCloseMonthModal && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/50 p-4">
          <div className="bg-white rounded-lg shadow-xl w-full max-w-sm">
            <div className="p-6">
              <h3 className="text-lg font-semibold mb-4">Close Month</h3>
              <p className="text-sm text-gray-600 mb-4">
                Snapshot all account balances as of the last day of the selected month.
                This BBF will speed up future balance lookups.
              </p>
              <div className="space-y-4">
                <div className="grid grid-cols-2 gap-3">
                  <Field label="Month">
<select
                      value={closeMonthForm.month}
                      onChange={(e) => { setCloseMonthForm(f => ({ ...f, month: parseInt(e.target.value) })); setCloseMonthConfirmed(false) }}
                      className="input-field"
                    >
                      {['January','February','March','April','May','June','July','August','September','October','November','December'].map((name, i) => (
                        <option key={i + 1} value={i + 1}>{name}</option>
                      ))}
                    </select>
</Field>
                  <Field label="Year">
<input
                      type="number"
                      value={closeMonthForm.year}
                      onChange={(e) => { setCloseMonthForm(f => ({ ...f, year: parseInt(e.target.value) })); setCloseMonthConfirmed(false) }}
                      className="input-field"
                      min={2020} max={2100}
                    />
</Field>
                </div>
                {lastClosed && (
                  <p className="text-xs text-gray-400">
                    Last closed: {['','Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][lastClosed.month]} {lastClosed.year}
                  </p>
                )}
                <div className="p-3 bg-red-50 border border-red-200 rounded-lg">
                  <p className="text-sm text-red-800 font-medium">
                    This will lock {['January','February','March','April','May','June','July','August','September','October','November','December'][closeMonthForm.month - 1]} {closeMonthForm.year}. No transactions can be added or edited in this period after closing.
                  </p>
                  <label className="flex items-center gap-2 mt-2 cursor-pointer">
                    <input type="checkbox" checked={closeMonthConfirmed} onChange={(e) => setCloseMonthConfirmed(e.target.checked)} className="rounded border-red-300 text-red-600 focus:ring-red-500" />
                    <span className="text-sm text-red-700">I understand, close this period</span>
                  </label>
                </div>
                <div className="flex gap-3 pt-2">
                  <Button variant="secondary"
 type="button"
 onClick={() => { setShowCloseMonthModal(false); setCloseMonthConfirmed(false) }}
 className="flex-1">
                    Cancel
                  </Button>
                  <button
                    onClick={() => closeMonthMutation.mutate(closeMonthForm)}
                    disabled={closeMonthMutation.isPending || !closeMonthConfirmed}
                    className="flex-1 px-4 py-2 bg-amber-600 text-white rounded-lg hover:bg-amber-700 text-sm disabled:opacity-50"
                  >
                    {closeMonthMutation.isPending ? 'Closing...' : 'Close Month'}
                  </button>
                </div>
                {closeMonthMutation.isError && (
                  <p className="text-sm text-red-600">{getErrorMessage(closeMonthMutation.error, 'Failed to close month')}</p>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {showTransferModal && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/50 p-4">
          <div className="bg-white rounded-lg shadow-xl w-full max-w-md">
            <div className="p-6">
              <h3 className="text-lg font-semibold mb-4">Record Transfer</h3>
              {transferConfirmStep ? (
                <div className="space-y-4">
                  <div className="p-4 bg-blue-50 border border-blue-200 rounded-lg space-y-2">
                    <p className="text-sm font-medium text-blue-900">Please confirm this transfer:</p>
                    <div className="text-sm text-blue-800 space-y-1">
                      <p><span className="font-medium">From:</span> {accountListAll.find(a => String(a.id) === String(transferForm.from_account))?.name || '-'}</p>
                      <p><span className="font-medium">To:</span> {accountListAll.find(a => String(a.id) === String(transferForm.to_account))?.name || '-'}</p>
                      <p><span className="font-medium">Amount:</span> {Number(transferForm.amount).toLocaleString()}</p>
                      <p><span className="font-medium">Date:</span> {transferForm.date}</p>
                      {transferForm.description && <p><span className="font-medium">Description:</span> {transferForm.description}</p>}
                    </div>
                  </div>
                  <div className="flex gap-3">
                    <Button variant="secondary" onClick={() => setTransferConfirmStep(false)} className="flex-1">Back</Button>
                    <Button
 onClick={() => { handleTransferSubmit({ preventDefault: () => {} }); setTransferConfirmStep(false) }}
 disabled={createTransferMutation.isPending}
 className="flex-1"
 >
                      {createTransferMutation.isPending ? 'Saving...' : 'Confirm Transfer'}
                    </Button>
                  </div>
                  {createTransferMutation.isError && (
                    <p className="text-sm text-red-600">{getErrorMessage(createTransferMutation.error, 'Failed to record transfer')}</p>
                  )}
                </div>
              ) : (
                <form onSubmit={(e) => { e.preventDefault(); setTransferConfirmStep(true) }} className="space-y-4">
                  <Field label="From Account">
<select
                      value={transferForm.from_account}
                      onChange={(e) => setTransferForm(f => ({ ...f, from_account: e.target.value }))}
                      className="input-field"
                      required
                    >
                      <option value="">-- Select Account --</option>
                      {fromAccountList.filter(a => a.is_active).map(a => <option key={a.id} value={a.id}>{a.name}</option>)}
                    </select>
</Field>
                  <Field label="To Account">
<select
                      value={transferForm.to_account}
                      onChange={(e) => setTransferForm(f => ({ ...f, to_account: e.target.value }))}
                      className="input-field"
                      required
                    >
                      <option value="">-- Select Account --</option>
                      {accountListAll.filter(a => a.is_active).map(a => <option key={a.id} value={a.id}>{a.name}</option>)}
                    </select>
</Field>
                  <Field label="Amount">
<input
                      type="number"
                      step="0.01"
                      value={transferForm.amount}
                      onChange={(e) => setTransferForm(f => ({ ...f, amount: e.target.value }))}
                      className="input-field"
                      required
                    />
</Field>
                  <Field label="Date">
<input
                      type="date"
                      value={transferForm.date}
                      onChange={(e) => setTransferForm(f => ({ ...f, date: e.target.value }))}
                      className="input-field"
                      required
                    />
</Field>
                  <div>
                    <label className="label">Description (optional)</label>
                    <textarea
                      value={transferForm.description}
                      onChange={(e) => setTransferForm(f => ({ ...f, description: e.target.value }))}
                      className="input-field"
                      rows={2}
                      placeholder="Reason for transfer..."
                    />
                  </div>
                  <div className="flex gap-3 pt-2">
                    <Button variant="secondary" type="button" onClick={closeTransferModal} className="flex-1">
                      Cancel
                    </Button>
                    <Button
 type="submit"
 className="flex-1"
 >
                      Review Transfer
                    </Button>
                  </div>
                  {createTransferMutation.isError && (
                    <p className="text-sm text-red-600">{getErrorMessage(createTransferMutation.error, 'Failed to record transfer')}</p>
                  )}
                </form>
              )}
            </div>
          </div>
        </div>
      )}

      <ConfirmModalRoot />
    </div>
  )
}

// --- Sub-components for Balance Summary ---

const BALANCE_COLS = ['Account', 'Type', 'BBF', 'Receipts', 'Payments', 'Tfr In', 'Tfr Out', 'Net Balance']

function BalanceRow({ acct }) {
  return (
    <tr>
      <td className="px-3 py-2 text-sm font-medium text-gray-900">{acct.name}</td>
      <td className="px-3 py-2">
        <span className={`px-2 py-0.5 rounded text-xs font-medium ${typeColors[acct.account_type] || 'bg-gray-100'}`}>
          {acct.account_type}
        </span>
      </td>
      <td className="px-3 py-2 text-sm text-gray-700 text-right">{Number(acct.opening_balance).toLocaleString()}</td>
      <td className="px-3 py-2 text-sm text-green-700 text-right">{Number(acct.receipts).toLocaleString()}</td>
      <td className="px-3 py-2 text-sm text-red-700 text-right">{Number(acct.payments).toLocaleString()}</td>
      <td className="px-3 py-2 text-sm text-blue-700 text-right">{Number(acct.transfers_in).toLocaleString()}</td>
      <td className="px-3 py-2 text-sm text-orange-700 text-right">{Number(acct.transfers_out).toLocaleString()}</td>
      <td className="px-3 py-2 text-sm font-bold text-gray-900 text-right">{Number(acct.net_balance).toLocaleString()}</td>
    </tr>
  )
}

function BalanceCardMobile({ acct }) {
  return (
    <div className="border rounded-lg p-3">
      <div className="flex items-center justify-between mb-2">
        <span className="font-medium text-gray-900">{acct.name}</span>
        <span className={`px-2 py-0.5 rounded text-xs font-medium ${typeColors[acct.account_type] || 'bg-gray-100'}`}>
          {acct.account_type}
        </span>
      </div>
      <div className="grid grid-cols-2 gap-2 text-sm">
        <div><span className="text-gray-500">BBF:</span> <span className="font-medium">{Number(acct.opening_balance).toLocaleString()}</span></div>
        <div><span className="text-gray-500">Receipts:</span> <span className="font-medium text-green-700">{Number(acct.receipts).toLocaleString()}</span></div>
        <div><span className="text-gray-500">Payments:</span> <span className="font-medium text-red-700">{Number(acct.payments).toLocaleString()}</span></div>
        <div><span className="text-gray-500">Tfr In:</span> <span className="font-medium text-blue-700">{Number(acct.transfers_in).toLocaleString()}</span></div>
        <div><span className="text-gray-500">Tfr Out:</span> <span className="font-medium text-orange-700">{Number(acct.transfers_out).toLocaleString()}</span></div>
        <div><span className="text-gray-500">Net:</span> <span className="font-bold">{Number(acct.net_balance).toLocaleString()}</span></div>
      </div>
    </div>
  )
}

function SingleSchoolBalances({ balances, grandTotal, isLoading }) {
  if (isLoading) return <div className="card"><LoadingState /></div>
  if (balances.length === 0) return (
    <div className="card text-center py-8">
      <p className="text-gray-500 mb-2">No accounts created yet</p>
      <p className="text-sm text-gray-400">Go to "Manage Accounts" to add your first account</p>
    </div>
  )

  return (
    <div className="card">
      {/* Mobile */}
      <div className="sm:hidden space-y-3">
        {balances.map((acct, idx) => <BalanceCardMobile key={idx} acct={acct} />)}
        <div className="border-t pt-3 flex items-center justify-between">
          <span className="font-semibold text-gray-700">Grand Total</span>
          <span className="text-lg font-bold text-gray-900">{Number(grandTotal).toLocaleString()}</span>
        </div>
      </div>
      {/* Desktop */}
      <div className="hidden sm:block overflow-x-auto">
        <table className="min-w-full divide-y divide-gray-200">
          <thead className="bg-gray-50">
            <tr>{BALANCE_COLS.map(c => <th key={c} className="px-3 py-3 text-xs font-medium text-gray-500 uppercase" style={{ textAlign: c === 'Account' || c === 'Type' ? 'left' : 'right' }}>{c}</th>)}</tr>
          </thead>
          <tbody className="divide-y divide-gray-100">
            {balances.map((acct, idx) => <BalanceRow key={idx} acct={acct} />)}
          </tbody>
          <tfoot className="bg-gray-50">
            <tr>
              <td colSpan={7} className="px-3 py-3 text-sm font-semibold text-gray-700 text-right">Grand Total</td>
              <td className="px-3 py-3 text-sm font-bold text-gray-900 text-right">{Number(grandTotal).toLocaleString()}</td>
            </tr>
          </tfoot>
        </table>
      </div>
    </div>
  )
}

function PrincipalAccountsView({ balances, grandTotal, isLoading, onEdit, onDelete }) {
  if (isLoading) return <div className="card"><LoadingState /></div>
  if (balances.length === 0) return (
    <div className="card text-center py-8">
      <p className="text-gray-500 mb-2">No accounts created yet</p>
      <p className="text-sm text-gray-400">Click "Add Account" to create your first account</p>
    </div>
  )

  const COLS = ['Account', 'Type', 'BBF', 'Receipts', 'Payments', 'Tfr In', 'Tfr Out', 'Net Balance', 'Actions']

  return (
    <div className="card">
      {/* Mobile */}
      <div className="sm:hidden space-y-3">
        {balances.map((acct, idx) => (
          <div key={idx} className="border rounded-lg p-3">
            <div className="flex items-center justify-between mb-2">
              <span className="font-medium text-gray-900">{acct.name}</span>
              <span className={`px-2 py-0.5 rounded text-xs font-medium ${typeColors[acct.account_type] || 'bg-gray-100'}`}>
                {acct.account_type}
              </span>
            </div>
            <div className="grid grid-cols-2 gap-2 text-sm">
              <div><span className="text-gray-500">BBF:</span> <span className="font-medium">{Number(acct.opening_balance).toLocaleString()}</span></div>
              <div><span className="text-gray-500">Receipts:</span> <span className="font-medium text-green-700">{Number(acct.receipts).toLocaleString()}</span></div>
              <div><span className="text-gray-500">Payments:</span> <span className="font-medium text-red-700">{Number(acct.payments).toLocaleString()}</span></div>
              <div><span className="text-gray-500">Tfr In:</span> <span className="font-medium text-blue-700">{Number(acct.transfers_in).toLocaleString()}</span></div>
              <div><span className="text-gray-500">Tfr Out:</span> <span className="font-medium text-orange-700">{Number(acct.transfers_out).toLocaleString()}</span></div>
              <div><span className="text-gray-500">Net:</span> <span className="font-bold">{Number(acct.net_balance).toLocaleString()}</span></div>
            </div>
            <div className="flex gap-2 mt-2 pt-2 border-t">
              <button onClick={() => onEdit(acct)} className="text-xs text-primary-600 hover:underline">Edit</button>
              <button onClick={() => onDelete(acct.id)} className="text-xs text-red-600 hover:underline">Delete</button>
            </div>
          </div>
        ))}
        <div className="border-t pt-3 flex items-center justify-between">
          <span className="font-semibold text-gray-700">Grand Total</span>
          <span className="text-lg font-bold text-gray-900">{Number(grandTotal).toLocaleString()}</span>
        </div>
      </div>
      {/* Desktop */}
      <div className="hidden sm:block overflow-x-auto">
        <table className="min-w-full divide-y divide-gray-200">
          <thead className="bg-gray-50">
            <tr>
              {COLS.map(c => (
                <th key={c} className="px-3 py-3 text-xs font-medium text-gray-500 uppercase" style={{ textAlign: c === 'Account' || c === 'Type' || c === 'Actions' ? (c === 'Actions' ? 'center' : 'left') : 'right' }}>
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100">
            {balances.map((acct, idx) => (
              <tr key={idx}>
                <td className="px-3 py-2 text-sm font-medium text-gray-900">{acct.name}</td>
                <td className="px-3 py-2">
                  <span className={`px-2 py-0.5 rounded text-xs font-medium ${typeColors[acct.account_type] || 'bg-gray-100'}`}>
                    {acct.account_type}
                  </span>
                </td>
                <td className="px-3 py-2 text-sm text-gray-700 text-right">{Number(acct.opening_balance).toLocaleString()}</td>
                <td className="px-3 py-2 text-sm text-green-700 text-right">{Number(acct.receipts).toLocaleString()}</td>
                <td className="px-3 py-2 text-sm text-red-700 text-right">{Number(acct.payments).toLocaleString()}</td>
                <td className="px-3 py-2 text-sm text-blue-700 text-right">{Number(acct.transfers_in).toLocaleString()}</td>
                <td className="px-3 py-2 text-sm text-orange-700 text-right">{Number(acct.transfers_out).toLocaleString()}</td>
                <td className="px-3 py-2 text-sm font-bold text-gray-900 text-right">{Number(acct.net_balance).toLocaleString()}</td>
                <td className="px-3 py-2 text-center">
                  <button onClick={() => onEdit(acct)} className="text-sm text-primary-600 hover:underline mr-3">Edit</button>
                  <button onClick={() => onDelete(acct.id)} className="text-sm text-red-600 hover:underline">Delete</button>
                </td>
              </tr>
            ))}
          </tbody>
          <tfoot className="bg-gray-50">
            <tr>
              <td colSpan={8} className="px-3 py-3 text-sm font-semibold text-gray-700 text-right">Grand Total</td>
              <td className="px-3 py-3 text-sm font-bold text-gray-900 text-center">{Number(grandTotal).toLocaleString()}</td>
            </tr>
          </tfoot>
        </table>
      </div>
    </div>
  )
}

function MultiSchoolBalances({ groups, shared, grandTotal, isLoading }) {
  if (isLoading) return <div className="card"><LoadingState /></div>
  if (groups.length === 0 && shared.accounts.length === 0) return (
    <div className="card text-center py-8">
      <p className="text-gray-500 mb-2">No accounts created yet</p>
      <p className="text-sm text-gray-400">Go to "Manage Accounts" to add your first account</p>
    </div>
  )

  return (
    <div className="space-y-6">
      {groups.map((group) => (
        <div key={group.school_id} className="card">
          <h3 className="text-base font-semibold text-gray-800 mb-3 border-b pb-2">{group.school_name}</h3>
          {group.accounts.length === 0 ? (
            <p className="text-sm text-gray-400 py-2">No accounts for this school</p>
          ) : (
            <>
              {/* Mobile */}
              <div className="sm:hidden space-y-3">
                {group.accounts.map((acct, idx) => <BalanceCardMobile key={idx} acct={acct} />)}
                <div className="border-t pt-2 flex items-center justify-between">
                  <span className="text-sm font-semibold text-gray-600">Subtotal</span>
                  <span className="font-bold text-gray-900">{Number(group.subtotal).toLocaleString()}</span>
                </div>
              </div>
              {/* Desktop */}
              <div className="hidden sm:block overflow-x-auto">
                <table className="min-w-full divide-y divide-gray-200">
                  <thead className="bg-gray-50">
                    <tr>{BALANCE_COLS.map(c => <th key={c} className="px-3 py-2 text-xs font-medium text-gray-500 uppercase" style={{ textAlign: c === 'Account' || c === 'Type' ? 'left' : 'right' }}>{c}</th>)}</tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {group.accounts.map((acct, idx) => <BalanceRow key={idx} acct={acct} />)}
                  </tbody>
                  <tfoot className="bg-gray-50">
                    <tr>
                      <td colSpan={7} className="px-3 py-2 text-sm font-semibold text-gray-600 text-right">Subtotal</td>
                      <td className="px-3 py-2 text-sm font-bold text-gray-900 text-right">{Number(group.subtotal).toLocaleString()}</td>
                    </tr>
                  </tfoot>
                </table>
              </div>
            </>
          )}
        </div>
      ))}

      {shared.accounts.length > 0 && (
        <div className="card">
          <h3 className="text-base font-semibold text-purple-800 mb-3 border-b pb-2">Shared (Organization)</h3>
          {/* Mobile */}
          <div className="sm:hidden space-y-3">
            {shared.accounts.map((acct, idx) => <BalanceCardMobile key={idx} acct={acct} />)}
            <div className="border-t pt-2 flex items-center justify-between">
              <span className="text-sm font-semibold text-gray-600">Subtotal</span>
              <span className="font-bold text-gray-900">{Number(shared.subtotal).toLocaleString()}</span>
            </div>
          </div>
          {/* Desktop */}
          <div className="hidden sm:block overflow-x-auto">
            <table className="min-w-full divide-y divide-gray-200">
              <thead className="bg-gray-50">
                <tr>{BALANCE_COLS.map(c => <th key={c} className="px-3 py-2 text-xs font-medium text-gray-500 uppercase" style={{ textAlign: c === 'Account' || c === 'Type' ? 'left' : 'right' }}>{c}</th>)}</tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {shared.accounts.map((acct, idx) => <BalanceRow key={idx} acct={acct} />)}
              </tbody>
              <tfoot className="bg-gray-50">
                <tr>
                  <td colSpan={7} className="px-3 py-2 text-sm font-semibold text-gray-600 text-right">Subtotal</td>
                  <td className="px-3 py-2 text-sm font-bold text-gray-900 text-right">{Number(shared.subtotal).toLocaleString()}</td>
                </tr>
              </tfoot>
            </table>
          </div>
        </div>
      )}

      {/* Grand Total Card */}
      <div className="card bg-gray-50">
        <div className="flex items-center justify-between">
          <span className="text-lg font-semibold text-gray-700">Grand Total (All Schools)</span>
          <span className="text-2xl font-bold text-gray-900">{Number(grandTotal).toLocaleString()}</span>
        </div>
      </div>
    </div>
  )
}

function getLedgerTypeLabel(type) {
  if (type === 'fee_payment') return 'Fee Payment'
  if (type === 'other_income') return 'Other Income'
  if (type === 'expense') return 'Expense'
  if (type === 'transfer_in') return 'Transfer In'
  if (type === 'transfer_out') return 'Transfer Out'
  return type
}

function LedgerView({ payload, isLoading, isError, error, accountSelected }) {
  if (!accountSelected) {
    return (
      <div className="card text-center py-8 text-gray-500">
        Select an account to view ledger.
      </div>
    )
  }

  if (isLoading) {
    return (
      <div className="space-y-4">
        <div className="card">
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-4 text-sm">
            {['Opening Balance', 'Total Credits', 'Total Debits', 'Closing Balance'].map((label) => (
              <div key={label}>
                <p className="text-gray-500">{label}</p>
                <Skeleton className="h-5 w-24 mt-1" />
              </div>
            ))}
          </div>
        </div>
        <div className="card hidden sm:block overflow-x-auto">
          <table className="min-w-full divide-y divide-gray-200">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase">Account</th>
                <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase">Date</th>
                <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase">Type</th>
                <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase">Description</th>
                <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase">School</th>
                <th className="px-3 py-3 text-right text-xs font-medium text-gray-500 uppercase">Credit</th>
                <th className="px-3 py-3 text-right text-xs font-medium text-gray-500 uppercase">Debit</th>
                <th className="px-3 py-3 text-right text-xs font-medium text-gray-500 uppercase">Running Balance</th>
              </tr>
            </thead>
            <SkeletonTable rows={6} cols={8} />
          </table>
        </div>
      </div>
    )
  }

  if (isError) {
    return (
      <div className="card text-center py-8 text-red-600">
        {getErrorMessage(error, 'Failed to load ledger')}
      </div>
    )
  }

  const entries = payload?.entries || []

  return (
    <div className="space-y-4">
      <div className="card">
        <div className="grid grid-cols-1 sm:grid-cols-4 gap-4 text-sm">
          <div>
            <p className="text-gray-500">Opening Balance</p>
            <p className="font-semibold text-gray-900">{Number(payload?.opening_balance || 0).toLocaleString()}</p>
          </div>
          <div>
            <p className="text-gray-500">Total Credits</p>
            <p className="font-semibold text-green-700">{Number(payload?.total_credits || 0).toLocaleString()}</p>
          </div>
          <div>
            <p className="text-gray-500">Total Debits</p>
            <p className="font-semibold text-red-700">{Number(payload?.total_debits || 0).toLocaleString()}</p>
          </div>
          <div>
            <p className="text-gray-500">Closing Balance</p>
            <p className="font-semibold text-gray-900">{Number(payload?.closing_balance || 0).toLocaleString()}</p>
          </div>
        </div>
      </div>

      <div className="card">
        {entries.length === 0 ? (
          <EmptyState title="No transactions in selected range." />
        ) : (
          <>
            <div className="sm:hidden space-y-3">
              {entries.map((entry) => (
                <div key={`${entry.type}-${entry.id}`} className="border rounded-lg p-3">
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-sm font-medium text-gray-900">{getLedgerTypeLabel(entry.type)}</span>
                    <span className="text-sm font-bold text-gray-900">{Number(entry.running_balance).toLocaleString()}</span>
                  </div>
                  <p className="text-xs text-gray-500 mb-1">Account: {payload?.account?.name || '—'}</p>
                  <p className="text-xs text-gray-500 mb-1">{entry.date || 'Undated'} {entry.school_name ? `• ${entry.school_name}` : ''}</p>
                  <p className="text-sm text-gray-700 mb-2">{entry.description}</p>
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <p className="text-green-700">Cr: {Number(entry.credit).toLocaleString()}</p>
                    <p className="text-red-700">Dr: {Number(entry.debit).toLocaleString()}</p>
                  </div>
                </div>
              ))}
            </div>

            <div className="hidden sm:block overflow-x-auto">
              <table className="min-w-full divide-y divide-gray-200">
                <thead className="bg-gray-50">
                  <tr>
                    <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase">Account</th>
                    <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase">Date</th>
                    <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase">Type</th>
                    <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase">Description</th>
                    <th className="px-3 py-3 text-left text-xs font-medium text-gray-500 uppercase">School</th>
                    <th className="px-3 py-3 text-right text-xs font-medium text-gray-500 uppercase">Credit</th>
                    <th className="px-3 py-3 text-right text-xs font-medium text-gray-500 uppercase">Debit</th>
                    <th className="px-3 py-3 text-right text-xs font-medium text-gray-500 uppercase">Running Balance</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {entries.map((entry) => (
                    <tr key={`${entry.type}-${entry.id}`}>
                      <td className="px-3 py-2 text-sm text-gray-700">{payload?.account?.name || '—'}</td>
                      <td className="px-3 py-2 text-sm text-gray-600">{entry.date || '—'}</td>
                      <td className="px-3 py-2 text-sm text-gray-900">{getLedgerTypeLabel(entry.type)}</td>
                      <td className="px-3 py-2 text-sm text-gray-700 max-w-xs truncate">{entry.description}</td>
                      <td className="px-3 py-2 text-sm text-gray-600">{entry.school_name || '—'}</td>
                      <td className="px-3 py-2 text-sm text-green-700 text-right">{Number(entry.credit).toLocaleString()}</td>
                      <td className="px-3 py-2 text-sm text-red-700 text-right">{Number(entry.debit).toLocaleString()}</td>
                      <td className="px-3 py-2 text-sm font-semibold text-gray-900 text-right">{Number(entry.running_balance).toLocaleString()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
