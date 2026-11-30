import { useState } from 'react'
import { outline, partSummary } from './partsDocument'

const samePath = (a, b) => Boolean(a && b) && a.length === b.length && a.every((step, i) => step === b[i])
const parentOf = (path) => path.slice(0, -1)

/**
 * A parts question as an indented list. A row selects its part; the small buttons move it within its list, copy
 * it or delete it. Rows can also be dragged to another place in the same list (the buttons do the same without a
 * mouse, and on a touch screen).
 */
export default function PartsOutline({ parts, partKinds, selectedPath, onSelect, onMove, onMoveTo, onDuplicate, onRemove, readOnly }) {
  const rows = outline(parts)
  const [dragging, setDragging] = useState(null)
  if (!rows.length) {
    return <p className="text-sm text-gray-500 border border-dashed border-gray-300 rounded-lg px-3 py-4 text-center">No parts yet. Use “Add part” to start.</p>
  }
  return (
    <ul className="border border-gray-200 rounded-lg divide-y divide-gray-100" aria-label="Parts of this question">
      {rows.map(({ part, path, depth }) => {
        const selected = samePath(path, selectedPath)
        const index = path[path.length - 1]
        const siblings = rows.filter((row) => samePath(parentOf(row.path), parentOf(path))).length
        const canDrop = dragging && samePath(parentOf(dragging), parentOf(path)) && !samePath(dragging, path)
        return (
          <li
            key={path.join('.')}
            draggable={!readOnly}
            onDragStart={(e) => { setDragging(path); e.dataTransfer.effectAllowed = 'move' }}
            onDragEnd={() => setDragging(null)}
            onDragOver={(e) => { if (canDrop) e.preventDefault() }}
            onDrop={(e) => { e.preventDefault(); if (canDrop) onMoveTo(dragging, index); setDragging(null) }}
            className={`flex items-center gap-1 pr-1 ${selected ? 'bg-blue-50' : 'hover:bg-gray-50'} ${canDrop ? 'outline outline-1 outline-blue-300' : ''}`}
          >
            <button
              type="button"
              onClick={() => onSelect(path)}
              aria-current={selected ? 'true' : undefined}
              className={`flex-1 min-w-0 text-left text-sm py-1.5 truncate ${selected ? 'font-semibold text-blue-800' : 'text-gray-800'}`}
              style={{ paddingInlineStart: `${0.75 + depth * 1.1}rem` }}
            >
              {depth > 0 && <span className="text-gray-400 mr-1" aria-hidden="true">↳</span>}
              {partSummary(part, partKinds)}
              {part.id && <span className="ml-1.5 text-[10px] text-gray-400">{part.id}</span>}
            </button>
            {!readOnly && (
              <span className="flex items-center shrink-0">
                <IconButton label="Move up" disabled={index === 0} onClick={() => onMove(path, -1)}>↑</IconButton>
                <IconButton label="Move down" disabled={index >= siblings - 1} onClick={() => onMove(path, 1)}>↓</IconButton>
                <IconButton label="Copy" onClick={() => onDuplicate(path)}>⧉</IconButton>
                <IconButton label="Delete" onClick={() => onRemove(path)} danger>✕</IconButton>
              </span>
            )}
          </li>
        )
      })}
    </ul>
  )
}

function IconButton({ label, onClick, disabled, danger, children }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      disabled={disabled}
      onClick={onClick}
      className={`w-7 h-7 rounded text-sm ${danger ? 'text-red-600 hover:bg-red-50' : 'text-gray-600 hover:bg-gray-100'} disabled:opacity-30 disabled:hover:bg-transparent`}
    >
      {children}
    </button>
  )
}
