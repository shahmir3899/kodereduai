import { useMemo, useState } from 'react'
import Modal from '../../../components/ui/Modal'
import { canPlace } from './partsDocument'

/**
 * "Add part": every part kind the server knows (GET paper-parts/), grouped Layout / Text and pictures / Answer
 * spaces, with its one-line hint. Layout parts that would sit more than three deep are shown but cannot be chosen.
 */
export default function PartPicker({ open, onClose, partKinds, listPath, where, onPick }) {
  const [search, setSearch] = useState('')
  const groups = useMemo(() => {
    const words = search.trim().toLowerCase()
    return (partKinds?.groups || []).map((group) => ({
      ...group,
      kinds: (partKinds?.kinds || []).filter((spec) => spec.group === group.id
        && (!words || `${spec.label} ${spec.hint}`.toLowerCase().includes(words))),
    })).filter((group) => group.kinds.length)
  }, [partKinds, search])

  if (!open) return null
  const close = () => { setSearch(''); onClose() }
  return (
    <Modal open onClose={close} title="Add a part" size="3xl">
      <div className="space-y-4">
        {where && <p className="text-sm text-gray-600">The new part goes {where}.</p>}
        <input
          type="search"
          autoFocus
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          aria-label="Search parts"
          placeholder="Search: table, options, picture…"
          className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-transparent"
        />
        {groups.length === 0 && <p className="text-sm text-gray-500">No part matches “{search}”.</p>}
        {groups.map((group) => (
          <section key={group.id} aria-label={group.label}>
            <h4 className="text-sm font-semibold text-gray-700 mb-2">{group.label}</h4>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
              {group.kinds.map((spec) => {
                const allowed = canPlace(spec.kind, listPath || ['parts'])
                return (
                  <button
                    key={spec.kind}
                    type="button"
                    disabled={!allowed}
                    title={allowed ? undefined : 'Parts can sit inside each other at most three deep.'}
                    onClick={() => { onPick(spec.kind); close() }}
                    className="text-left px-3 py-2 rounded-lg border border-gray-200 hover:border-blue-400 hover:bg-blue-50 disabled:opacity-40 disabled:hover:bg-white disabled:hover:border-gray-200"
                  >
                    <span className="block text-sm font-medium text-gray-900">{spec.label}</span>
                    <span className="block text-xs text-gray-500 mt-0.5">{spec.hint}</span>
                  </button>
                )
              })}
            </div>
          </section>
        ))}
      </div>
    </Modal>
  )
}
