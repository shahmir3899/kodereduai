import { useState } from 'react'

const BULK_PAYMENT_METHODS = [
  { value: 'CASH', label: 'Cash' },
  { value: 'BANK_TRANSFER', label: 'Bank Transfer' },
  { value: 'ONLINE', label: 'Online' },
  { value: 'OTHER', label: 'Other' },
]

export default function BulkActionsBar({ selectedCount, onBulkUpdate, onPayFull, onBulkDelete, isPending, accountsList, showWarning }) {
  const [bulkAmount, setBulkAmount] = useState('')
  const [bulkAccount, setBulkAccount] = useState('')
  const [bulkMethod, setBulkMethod] = useState('CASH')
  const [showUpdateConfirm, setShowUpdateConfirm] = useState(false)

  if (selectedCount === 0) return null

  const selectedAccountName = (accountsList || []).find(a => String(a.id) === String(bulkAccount))?.name
  const selectedMethodLabel = BULK_PAYMENT_METHODS.find(m => m.value === bulkMethod)?.label || bulkMethod

  return (
    <div className="fixed bottom-4 left-1/2 -translate-x-1/2 z-40 w-[calc(100%-1.5rem)] sm:w-auto bg-white rounded-xl shadow-2xl border border-gray-200 px-4 sm:px-6 py-3 flex flex-wrap items-center justify-center gap-3 max-w-3xl">
      <span className="text-sm font-medium text-gray-700">{selectedCount} selected</span>

      <div className="w-px h-8 bg-gray-200 hidden sm:block" />

      {/* Bulk set paid amount + account + method */}
      <div className="flex items-center gap-2 flex-wrap">
        {showUpdateConfirm ? (
          <>
            <span className="text-xs text-blue-700">
              Set total received to {Number(bulkAmount).toLocaleString()} via {selectedMethodLabel} to {selectedAccountName}?
            </span>
            <button
              onClick={() => {
                onBulkUpdate(parseFloat(bulkAmount), parseInt(bulkAccount), bulkMethod)
                setBulkAmount('')
                setShowUpdateConfirm(false)
              }}
              disabled={isPending}
              className="px-3 py-1.5 bg-primary-600 text-white rounded-lg text-xs disabled:opacity-50"
            >
              Yes
            </button>
            <button
              onClick={() => setShowUpdateConfirm(false)}
              className="px-3 py-1.5 border border-gray-300 rounded-lg text-xs"
            >
              No
            </button>
          </>
        ) : (
          <>
            <input
              type="number"
              step="0.01"
              placeholder="Total received"
              title="The total received on each selected fee, including earlier payments"
              value={bulkAmount}
              onChange={(e) => setBulkAmount(e.target.value)}
              className="input-field text-sm w-28 py-1"
            />
            <select
              value={bulkAccount}
              onChange={(e) => setBulkAccount(e.target.value)}
              className="input-field text-sm w-36 py-1"
            >
              <option value="">-- Account --</option>
              {(accountsList || []).filter(a => a.is_active).map(a => (
                <option key={a.id} value={a.id}>{a.name}</option>
              ))}
            </select>
            <select
              value={bulkMethod}
              onChange={(e) => setBulkMethod(e.target.value)}
              className="input-field text-sm w-28 py-1"
            >
              {BULK_PAYMENT_METHODS.map(m => (
                <option key={m.value} value={m.value}>{m.label}</option>
              ))}
            </select>
            <button
              onClick={() => {
                if (!bulkAccount) {
                  showWarning?.('Please select an account first')
                  return
                }
                if (bulkAmount) {
                  setShowUpdateConfirm(true)
                }
              }}
              disabled={!bulkAmount || !bulkAccount || isPending}
              className="px-3 py-1.5 bg-primary-600 text-white rounded-lg text-sm hover:bg-primary-700 disabled:opacity-50"
            >
              Update
            </button>
            <button
              onClick={() => {
                if (!bulkAccount) {
                  showWarning?.('Please select an account first')
                  return
                }
                onPayFull(parseInt(bulkAccount), bulkMethod)
              }}
              disabled={!bulkAccount || isPending}
              className="px-3 py-1.5 bg-green-600 text-white rounded-lg text-sm hover:bg-green-700 disabled:opacity-50"
            >
              Pay Full
            </button>
          </>
        )}
      </div>

      <div className="w-px h-8 bg-gray-200 hidden sm:block" />

      {/* Bulk delete — parent handles confirmation via useConfirmModal */}
      <button
        onClick={onBulkDelete}
        disabled={isPending}
        className="px-3 py-1.5 text-red-600 border border-red-300 rounded-lg text-sm hover:bg-red-50 disabled:opacity-50"
      >
        Delete
      </button>
    </div>
  )
}
