import { useRef, useState } from 'react'
import Button from '../../../components/ui/Button'
import { describePicture, usePictureLookups } from './PicturePicker'
import { picturesFromNames } from './pictureRefs'
import { FieldInput } from './BlockForm'
import {
  ENTRY_KINDS, entriesMove, entriesRemove, entriesSetAnswer,
  LABEL_PICTURE_SIZES, addPointer, pointerNumbers, removePointer, setPointer, workedDivision, workedSum,
  addItem, allIds, countingShapes, freshId, itemFields, canNamePictures, partWithPictures, MAX_ENTRIES, matchOf, moveItem, removeItem, setColumnCount, setItemValue, setMatch,
  tableAddColumn, tableAddRow, tableRemoveColumn, tableRemoveRow,
} from './partsDocument'

// The editors for part fields that are more than one box: a numbered list's parts, options, columns to match,
// table cells, card sections and a writing grid's printed boxes. Plain fields use FieldInput (BlockForm.jsx).

const inputClass = 'w-full px-2 py-1.5 border border-gray-300 rounded-md text-sm focus:ring-2 focus:ring-blue-500 focus:border-transparent disabled:bg-gray-50'
const plain = (html) => String(html || '').replace(/<[^>]*>/g, ' ').replace(/&nbsp;/g, ' ').replace(/\s+/g, ' ').trim()
const KEYS = 'ABCDEF'

function SmallButton({ label, onClick, disabled, danger, children }) {
  return (
    <button type="button" aria-label={label} title={label} onClick={onClick} disabled={disabled}
      className={`w-7 h-7 shrink-0 rounded text-sm ${danger ? 'text-red-600 hover:bg-red-50' : 'text-gray-600 hover:bg-gray-100'} disabled:opacity-30`}>
      {children}
    </button>
  )
}

// ---------------------------------------------------------------- options

/** Options with a "correct" tick each. ``value`` is { options, answer } (answer: option numbers from 0). */
export function OptionsEditor({ value, onChange, readOnly }) {
  const options = Array.isArray(value?.options) ? value.options : []
  const answer = Array.isArray(value?.answer) ? value.answer : []
  const set = (next) => onChange({ options: next.options ?? options, answer: next.answer ?? answer })
  const setOption = (i, patch) => set({ options: options.map((o, j) => (j === i ? { ...(o || {}), ...patch } : o)) })
  const remove = (i) => set({
    options: options.filter((_o, j) => j !== i),
    answer: answer.filter((a) => a !== i).map((a) => (a > i ? a - 1 : a)),
  })
  const toggle = (i) => set({ answer: answer.includes(i) ? answer.filter((a) => a !== i) : [...answer, i].sort() })
  return (
    <div className="space-y-1.5">
      {options.map((option, i) => (
        <div key={i} className="flex items-center gap-2">
          <span className="w-5 text-xs font-semibold text-gray-500">{KEYS[i]}</span>
          <input dir="auto" aria-label={`Option ${KEYS[i]}`} value={plain(option?.text)} disabled={readOnly}
            onChange={(e) => setOption(i, { text: e.target.value })} className={inputClass} />
          <label className="flex items-center gap-1 text-xs text-gray-600 shrink-0">
            <input type="checkbox" checked={answer.includes(i)} disabled={readOnly} onChange={() => toggle(i)} />
            Correct
          </label>
          {!readOnly && <SmallButton label={`Remove option ${KEYS[i]}`} danger disabled={options.length <= 2} onClick={() => remove(i)}>✕</SmallButton>}
        </div>
      ))}
      {!readOnly && options.length < 6 && (
        <Button type="button" size="sm" variant="secondary" onClick={() => set({ options: [...options, { text: '' }] })}>Add option</Button>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- numbered parts

/** One card per numbered part, asking only for what each part of the design needs (its text, options, answers). */
export function ListItemsEditor({ part, partKinds, onChange, readOnly }) {
  const items = part.items || []
  const fields = itemFields(partKinds, part.template)
  const setItem = (index, item) => onChange({ ...part, items: items.map((it, i) => (i === index ? item : it)) })
  return (
    <div className="space-y-3">
      <p className="text-xs text-gray-500">
        Each numbered part uses the design above (its parts are in the list, indented). Here you fill in what each one says.
      </p>
      {items.map((item, index) => (
        <div key={item?.key || index} className="border border-gray-200 rounded-lg p-3 space-y-3">
          <div className="flex items-center gap-1">
            <span className="flex-1 text-sm font-semibold text-gray-700">Part {index + 1}</span>
            {!readOnly && (
              <>
                <SmallButton label="Move part up" disabled={index === 0} onClick={() => onChange(moveItem(part, index, -1))}>↑</SmallButton>
                <SmallButton label="Move part down" disabled={index === items.length - 1} onClick={() => onChange(moveItem(part, index, 1))}>↓</SmallButton>
                <SmallButton label="Remove part" danger onClick={() => onChange(removeItem(part, index))}>✕</SmallButton>
              </>
            )}
          </div>
          {fields.length === 0 && <p className="text-xs text-gray-500">This design has nothing to fill in per part.</p>}
          {fields.map(({ part: designPart, fields: contentFields }) => (
            <ItemPartFields key={designPart.id} designPart={designPart} contentFields={contentFields} partKinds={partKinds}
              value={item?.[designPart.id] || {}} readOnly={readOnly}
              onChange={(patch) => setItem(index, Object.entries(patch).reduce(
                (current, [name, value]) => setItemValue(current, designPart.id, name, value), item))} />
          ))}
        </div>
      ))}
      {!readOnly && <Button type="button" size="sm" variant="secondary" onClick={() => onChange(addItem(part))}>Add a numbered part</Button>}
    </div>
  )
}

function ItemPartFields({ designPart, contentFields, partKinds, value, onChange, readOnly }) {
  const label = (partKinds?.kinds || []).find((k) => k.kind === designPart.kind)?.label || designPart.kind
  if (designPart.kind === 'options') {
    return (
      <div>
        <span className="block text-xs font-medium text-gray-600 mb-1">{label} ({designPart.id})</span>
        <OptionsEditor value={value} readOnly={readOnly}
          onChange={(next) => onChange({ options: next.options, answer: next.answer.length ? next.answer : undefined })} />
      </div>
    )
  }
  const entries = ENTRY_KINDS.includes(designPart.kind)
  const editable = contentFields.filter((f) => !['columns', 'cells', 'links', 'items', 'cell_map'].includes(f.kind)
    && !(entries && ['entries', 'answer'].includes(f.name)))
  return (
    <div className="space-y-2">
      {entries && (
        <div>
          <span className="block text-xs font-medium text-gray-600 mb-1">{label} ({designPart.id})</span>
          <EntriesEditor part={{ ...designPart, ...value }} readOnly={readOnly}
            onChange={(next) => onChange({ entries: next.entries, answer: next.answer })} />
        </div>
      )}
      {editable.map((field) => (
        <FieldInput key={field.name} compact readOnly={readOnly}
          field={{ ...field, label: field.label === label ? `${label} (${designPart.id})` : `${label} (${designPart.id}): ${field.label}`, optional: field.optional || designPart.optional }}
          value={value[field.name]} onChange={(next) => onChange({ [field.name]: next })} />
      ))}
    </div>
  )
}

// ---------------------------------------------------------------- items to mark, order or sort (Phase 5)

const ANSWER_WORDS = { mark_items: 'Right', ordering: 'Right place', sort_groups: 'Group' }

/** The items of an "Items to mark", "Put in order" or "Sort into groups" part, each with its answer. */
export function EntriesEditor({ part, onChange, readOnly }) {
  const entries = part.entries || []
  const answer = part.answer || []
  const groups = part.groups || []
  const setEntry = (i, patch) => onChange({ ...part, entries: entries.map((e, j) => (j === i ? { ...(e || {}), ...patch } : e)) })
  const answerControl = (i) => {
    if (part.kind === 'mark_items') {
      return (
        <label className="flex items-center gap-1 text-xs text-gray-600 shrink-0">
          <input type="checkbox" checked={answer.includes(i)} disabled={readOnly}
            onChange={(e) => onChange(entriesSetAnswer(part, i, e.target.checked))} />
          Right
        </label>
      )
    }
    const choices = part.kind === 'ordering'
      ? entries.map((_e, j) => ({ value: j + 1, label: String(j + 1) }))
      : groups.map((g, j) => ({ value: j, label: g || `Group ${j + 1}` }))
    const current = Number.isInteger(answer[i]) ? answer[i] : ''
    return (
      <select aria-label={`${ANSWER_WORDS[part.kind]} of item ${i + 1}`} value={current} disabled={readOnly || !choices.length}
        onChange={(e) => onChange(entriesSetAnswer(part, i, Number(e.target.value)))}
        className="px-1.5 py-1.5 border border-gray-300 rounded-md text-xs max-w-[8rem]">
        <option value="" disabled>{ANSWER_WORDS[part.kind]}…</option>
        {choices.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
      </select>
    )
  }
  return (
    <div className="space-y-2">
      <span className="block text-sm font-medium text-gray-700">
        {part.kind === 'ordering' ? 'Items, as they are printed (mixed up)' : part.kind === 'sort_groups' ? 'Items to sort' : 'Items'}
      </span>
      {part.kind === 'sort_groups' && !groups.length && (
        <p className="text-xs text-amber-700">Add the group headings above first, then choose each item's group.</p>
      )}
      {entries.map((entry, i) => (
        <div key={i} className="border border-gray-200 rounded-md p-2 space-y-1.5">
          {/* Wraps on a phone: the item's text keeps a usable width and the answer and buttons go below it. */}
          <div className="flex flex-wrap items-center gap-2">
            <span className="w-5 text-xs font-semibold text-gray-500">{i + 1}</span>
            <input dir="auto" aria-label={`Item ${i + 1}`} value={entry?.text || ''} maxLength={120} disabled={readOnly}
              placeholder="Word or number (or a picture below)"
              onChange={(e) => setEntry(i, { text: e.target.value })} className={`${inputClass} flex-1 min-w-[10rem] w-auto`} />
            {answerControl(i)}
            {!readOnly && (
              <>
                <SmallButton label={`Move item ${i + 1} up`} disabled={i === 0} onClick={() => onChange(entriesMove(part, i, -1))}>↑</SmallButton>
                <SmallButton label={`Move item ${i + 1} down`} disabled={i === entries.length - 1} onClick={() => onChange(entriesMove(part, i, 1))}>↓</SmallButton>
                <SmallButton label={`Remove item ${i + 1}`} danger onClick={() => onChange(entriesRemove(part, i))}>✕</SmallButton>
              </>
            )}
          </div>
          <FieldInput compact readOnly={readOnly} field={{ name: 'picture', label: `Picture ${i + 1}`, kind: 'picture', optional: true }}
            value={entry?.picture} onChange={(picture) => setEntry(i, { picture: picture || undefined })} />
        </div>
      ))}
      {!readOnly && entries.length < MAX_ENTRIES && (
        <Button type="button" size="sm" variant="secondary" onClick={() => onChange({ ...part, entries: [...entries, { text: '' }] })}>Add item</Button>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- label the picture, sums (Phase 5, batch 5b)

/**
 * Click on the picture to put a pointer there, drag a numbered dot to move it, and type each label below. The box has
 * the shape of the picture's box on paper, so a pointer lands where it is placed here.
 */
export function PointerEditor({ part, onChange, readOnly }) {
  const lookups = usePictureLookups()
  const image = describePicture(part.picture, lookups)?.image
  const [w, h] = LABEL_PICTURE_SIZES[part.size || 'm'] || LABEL_PICTURE_SIZES.m
  const box = useRef(null)
  const dragging = useRef(null)
  const pointers = part.pointers || []
  const numbers = pointerNumbers(part)
  const at = (event) => {
    const rect = box.current.getBoundingClientRect()
    return [(event.clientX - rect.left) / rect.width * 100, (event.clientY - rect.top) / rect.height * 100]
  }
  if (!part.picture) return <p className="text-xs text-amber-700">Choose the picture above, then click on it to add pointers.</p>
  return (
    <div className="space-y-2">
      <span className="block text-sm font-medium text-gray-700">Pointers</span>
      <p className="text-xs text-gray-500">Click on the picture to add a pointer; drag a dot to move it. The numbers are the ones printed in the boxes.</p>
      <div ref={box} role="application" aria-label="Picture: click to add a pointer"
        className={`relative w-full max-w-sm border border-gray-200 rounded bg-white select-none touch-none ${readOnly ? '' : 'cursor-crosshair'}`}
        style={{ aspectRatio: `${w} / ${h}` }}
        onPointerDown={(event) => { if (!readOnly && (event.target === box.current || event.target.dataset?.picture)) { const [x, y] = at(event); onChange(addPointer(part, x, y)) } }}>
        {image
          ? <img data-picture="1" src={image} alt="" draggable={false} className="absolute inset-0 w-full h-full object-contain" />
          : <span data-picture="1" className="absolute inset-0 flex items-center justify-center text-xs text-gray-400">Drawn picture</span>}
        {pointers.map((pointer, i) => (
          <button key={i} type="button" aria-label={`Pointer ${numbers[i]}`} disabled={readOnly}
            className="absolute w-6 h-6 -ml-3 -mt-3 rounded-full bg-blue-600 text-white text-xs font-semibold shadow cursor-move"
            style={{ left: `${pointer?.x ?? 50}%`, top: `${pointer?.y ?? 50}%` }}
            onPointerDown={(event) => { event.stopPropagation(); dragging.current = i; event.currentTarget.setPointerCapture?.(event.pointerId) }}
            onPointerMove={(event) => { if (dragging.current === i) { const [x, y] = at(event); onChange(setPointer(part, i, { x, y })) } }}
            onPointerUp={() => { dragging.current = null }}>
            {numbers[i]}
          </button>
        ))}
      </div>
      {pointers.map((pointer, i) => (
        <div key={i} className="flex flex-wrap items-center gap-2">
          <span className="w-6 text-xs font-semibold text-blue-700">{numbers[i]}</span>
          <input dir="auto" aria-label={`Label ${numbers[i]}`} value={pointer?.answer || ''} maxLength={40} disabled={readOnly}
            placeholder="Answer (for the key)" onChange={(e) => onChange(setPointer(part, i, { answer: e.target.value }))}
            className={`${inputClass} flex-1 min-w-[8rem] w-auto`} />
          <select aria-label={`Box side of pointer ${numbers[i]}`} value={pointer?.side || 'left'} disabled={readOnly}
            onChange={(e) => onChange(setPointer(part, i, { side: e.target.value }))}
            className="px-1.5 py-1.5 border border-gray-300 rounded-md text-xs">
            <option value="left">Box on the left</option>
            <option value="right">Box on the right</option>
          </select>
          {!readOnly && <SmallButton label={`Remove pointer ${numbers[i]}`} danger onClick={() => onChange(removePointer(part, i))}>✕</SmallButton>}
        </div>
      ))}
    </div>
  )
}

/** What the answer key will show for a column sum or long division: the worked answer unless one is typed. */
export function WorkedAnswer({ part }) {
  const worked = part.kind === 'column_sum' ? workedSum(part) : workedDivision(part)
  if (!worked) return null
  const typed = String(part.answer || '').trim()
  return (
    <p className="text-xs text-gray-600 bg-gray-50 rounded px-2 py-1.5">
      Worked out: <b>{worked}</b>.{' '}
      {typed && typed !== worked ? `The answer key shows your answer (${typed}).` : 'The answer key shows this unless you type another answer.'}
    </p>
  )
}

// ---------------------------------------------------------------- columns to match

function entryLabel(entry, index) {
  if (entry?.kind === 'picture') return `Picture ${index + 1}`
  return plain(entry?.text) || `Entry ${index + 1}`
}

export function ColumnsEditor({ part, onChange, partKinds, readOnly }) {
  const columns = part.columns || []
  const count = part.count === 3 ? 3 : 2
  const used = allIds([part])
  const setColumn = (c, list) => onChange({ ...part, columns: columns.map((col, i) => (i === c ? list : col)) })
  const add = (c, kind) => setColumn(c, [...(columns[c] || []), kind === 'picture'
    ? { id: freshId(used), kind: 'picture', size: 'm' } : { id: freshId(used), kind: 'text', text: '' }])
  const setEntry = (c, r, patch) => setColumn(c, columns[c].map((e, i) => (i === r ? { ...e, ...patch } : e)))
  const removeEntry = (c, r) => onChange({
    ...part,
    columns: columns.map((col, i) => (i === c ? col.filter((_e, j) => j !== r) : col)),
    answer: (part.answer || []).filter((link) => !link.some(([lc, lr]) => lc === c && lr === r))
      .map((link) => link.map(([lc, lr]) => [lc, lc === c && lr > r ? lr - 1 : lr])),
  })
  const headings = part.headings || []
  const box = part.box || []
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <label className="text-sm text-gray-700">Columns
          <select className="ml-2 border border-gray-300 rounded-md text-sm px-2 py-1" value={count} disabled={readOnly}
            onChange={(e) => onChange(setColumnCount(part, Number(e.target.value)))}>
            <option value={2}>2</option><option value={3}>3</option>
          </select>
        </label>
      </div>
      <div className={`grid gap-3 ${count === 3 ? 'md:grid-cols-3' : 'md:grid-cols-2'}`}>
        {Array.from({ length: count }, (_x, c) => (
          <div key={c} className="border border-gray-200 rounded-lg p-2 space-y-2">
            <input dir="auto" aria-label={`Heading of column ${c + 1}`} placeholder={`Heading ${c + 1} (optional)`}
              value={headings[c] || ''} disabled={readOnly} className={inputClass}
              onChange={(e) => {
                const next = Array.from({ length: count }, (_y, i) => (i === c ? e.target.value : headings[i] || ''))
                onChange({ ...part, headings: next.some((h) => h.trim()) ? next : undefined })
              }} />
            <select aria-label={`Box around column ${c + 1}`} value={box[c] || 'none'} disabled={readOnly}
              className="w-full border border-gray-300 rounded-md text-xs px-2 py-1"
              onChange={(e) => onChange({ ...part, box: Array.from({ length: count }, (_y, i) => (i === c ? e.target.value : box[i] || 'none')) })}>
              <option value="none">No box</option><option value="solid">Solid box</option><option value="dashed">Dashed box</option>
            </select>
            {(columns[c] || []).map((entry, r) => (
              <div key={entry.id || r} className="flex items-start gap-1">
                <div className="flex-1 min-w-0">
                  {entry.kind === 'picture' ? (
                    <FieldInput compact field={{ name: 'picture', label: `Picture ${r + 1}`, kind: 'picture' }} value={entry.picture}
                      readOnly={readOnly} onChange={(value) => setEntry(c, r, { picture: value })} />
                  ) : (
                    <input dir="auto" aria-label={`Column ${c + 1}, entry ${r + 1}`} value={plain(entry.text)} disabled={readOnly}
                      className={inputClass} onChange={(e) => setEntry(c, r, { text: e.target.value })} />
                  )}
                </div>
                {!readOnly && <SmallButton label="Remove entry" danger onClick={() => removeEntry(c, r)}>✕</SmallButton>}
              </div>
            ))}
            {!readOnly && (
              <div className="flex gap-1">
                <Button type="button" size="sm" variant="secondary" onClick={() => add(c, 'text')}>+ Text</Button>
                <Button type="button" size="sm" variant="secondary" onClick={() => add(c, 'picture')}>+ Picture</Button>
              </div>
            )}
          </div>
        ))}
      </div>
      {columns[0]?.length > 0 && columns[1]?.length > 0 && (
        <div>
          <span className="block text-sm font-medium text-gray-700 mb-1">Correct matches (for the answer key)</span>
          <div className="space-y-1">
            {columns[0].map((entry, r) => (
              <label key={entry.id || r} className="flex items-center gap-2 text-sm">
                <span className="w-1/2 truncate">{entryLabel(entry, r)}</span>
                <span aria-hidden="true">→</span>
                <select className="flex-1 border border-gray-300 rounded-md text-sm px-2 py-1" disabled={readOnly}
                  value={matchOf(part, r) ?? ''} onChange={(e) => onChange(setMatch(part, r, e.target.value === '' ? null : Number(e.target.value)))}>
                  <option value="">—</option>
                  {columns[1].map((target, t) => <option key={target.id || t} value={t}>{entryLabel(target, t)}</option>)}
                </select>
              </label>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- tables

/**
 * The table's cells as a small grid. A cell holding one text (or nothing) is typed straight into; an empty cell is
 * a space to write in, and its answer (for the key) can be typed under it. Cells holding other parts show what they
 * hold; those parts are edited from the list of parts.
 */
export function TableEditor({ part, onChange, readOnly }) {
  const cells = part.cells || []
  const cols = part.cols || 1
  const used = allIds([part])
  const setCell = (r, c, cell) => onChange({ ...part, cells: cells.map((row, i) => (i === r ? row.map((x, j) => (j === c ? cell : x)) : row)) })
  const typeText = (r, c, text) => {
    const cell = cells[r][c] || { parts: [] }
    const [first] = cell.parts || []
    if (!text && first?.kind === 'text') { setCell(r, c, { ...cell, parts: [] }); return }
    const textPart = first?.kind === 'text' ? { ...first, text } : { id: freshId(used), kind: 'text', text }
    setCell(r, c, { ...cell, parts: [textPart] })
  }
  const widths = Array.isArray(part.widths) && part.widths.length === cols ? part.widths : null
  return (
    <div className="space-y-2">
      {!readOnly && (
        <div className="flex flex-wrap gap-1">
          <Button type="button" size="sm" variant="secondary" onClick={() => onChange(tableAddRow(part))}>Add row</Button>
          <Button type="button" size="sm" variant="secondary" disabled={cells.length <= 1} onClick={() => onChange(tableRemoveRow(part, cells.length - 1))}>Remove last row</Button>
          <Button type="button" size="sm" variant="secondary" disabled={cols >= 12} onClick={() => onChange(tableAddColumn(part))}>Add column</Button>
          <Button type="button" size="sm" variant="secondary" disabled={cols <= 1} onClick={() => onChange(tableRemoveColumn(part, cols - 1))}>Remove last column</Button>
        </div>
      )}
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr>
              {Array.from({ length: cols }, (_x, c) => (
                <th key={c} className="p-1 text-xs font-normal text-gray-500">
                  <label className="flex items-center gap-1 justify-center">width %
                    <input type="number" min={5} max={100} disabled={readOnly} aria-label={`Width of column ${c + 1}`}
                      value={widths ? widths[c] : ''} placeholder="auto" className="w-14 border border-gray-300 rounded px-1 py-0.5"
                      onChange={(e) => {
                        const next = widths ? [...widths] : Array.from({ length: cols }, () => Math.round(100 / cols))
                        next[c] = Number(e.target.value) || 5
                        onChange({ ...part, widths: next })
                      }} />
                  </label>
                </th>
              ))}
              {!readOnly && <th />}
            </tr>
          </thead>
          <tbody>
            {cells.map((row, r) => (
              <tr key={r}>
                {row.map((cell, c) => {
                  const parts = cell?.parts || []
                  const simple = parts.length === 0 || (parts.length === 1 && parts[0].kind === 'text')
                  return (
                    <td key={c} className="border border-gray-300 p-1 align-top">
                      {simple ? (
                        <input dir="auto" aria-label={`Row ${r + 1}, column ${c + 1}`} value={plain(parts[0]?.text)} disabled={readOnly}
                          placeholder="(space to write)" className="w-full px-1.5 py-1 text-sm border-0 focus:ring-1 focus:ring-blue-400 rounded"
                          onChange={(e) => typeText(r, c, e.target.value)} />
                      ) : (
                        <span className="block px-1.5 py-1 text-xs text-gray-600">{parts.length} part{parts.length === 1 ? '' : 's'} (in the list)</span>
                      )}
                      {parts.length === 0 && (
                        <input dir="auto" aria-label={`Answer, row ${r + 1}, column ${c + 1}`} value={cell?.answer || ''} disabled={readOnly}
                          placeholder="answer (key)" className="w-full mt-0.5 px-1.5 py-0.5 text-xs text-green-800 bg-green-50 border-0 rounded"
                          onChange={(e) => setCell(r, c, { ...cell, answer: e.target.value || undefined })} />
                      )}
                    </td>
                  )
                })}
                {!readOnly && (
                  <td className="pl-1 align-top">
                    <SmallButton label={`Remove row ${r + 1}`} danger disabled={cells.length <= 1} onClick={() => onChange(tableRemoveRow(part, r))}>✕</SmallButton>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- cards and writing grids

export function CardSections({ part, onChange, readOnly }) {
  const sections = part.sections || []
  return (
    <div className="flex items-center gap-2 text-sm text-gray-700">
      <span>{sections.length} section{sections.length === 1 ? '' : 's'} (their parts are in the list)</span>
      {!readOnly && (
        <>
          <Button type="button" size="sm" variant="secondary" disabled={sections.length >= 3} onClick={() => onChange({ ...part, sections: [...sections, []] })}>Add section</Button>
          <Button type="button" size="sm" variant="secondary" disabled={sections.length <= 1} onClick={() => onChange({ ...part, sections: sections.slice(0, -1) })}>Remove last</Button>
        </>
      )}
    </div>
  )
}

/** A writing grid's boxes: what is printed in each (681 … 700) and, below, what the answer is. */
export function GridCellsEditor({ part, onChange, readOnly }) {
  const rows = Math.min(30, part.rows || 4)
  const cols = Math.min(30, part.cols || 5)
  const set = (name, key, value) => {
    const next = { ...(part[name] || {}) }
    if (value === '') delete next[key]
    else next[key] = value
    onChange({ ...part, [name]: Object.keys(next).length ? next : undefined })
  }
  const grid = (name, label, tone) => (
    <div>
      <span className="block text-xs font-medium text-gray-600 mb-1">{label}</span>
      <div className="overflow-x-auto">
        <table className="border-collapse">
          <tbody>
            {Array.from({ length: rows }, (_r, r) => (
              <tr key={r}>
                {Array.from({ length: cols }, (_c, c) => {
                  const key = `${r + 1},${c + 1}`
                  return (
                    <td key={c} className="border border-gray-300 p-0">
                      <input aria-label={`${label}, row ${r + 1}, box ${c + 1}`} value={part[name]?.[key] ?? ''} disabled={readOnly}
                        onChange={(e) => set(name, key, e.target.value)} className={`w-12 px-1 py-0.5 text-xs text-center border-0 ${tone}`} />
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
  return (
    <div className="space-y-3">
      {grid('filled', 'Printed in the boxes', '')}
      {grid('answers', 'Answers (for the key)', 'bg-green-50 text-green-800')}
    </div>
  )
}

// ---------------------------------------------------------------- helpers carried over from the old forms (Phase 4)

/** "1 to N, leave every k-th empty" for a row of shapes (the old Missing numbers counting helper). */
export function CountingHelper({ part, onChange, readOnly }) {
  const [count, setCount] = useState(String((part.children || []).length || 10))
  const [gap, setGap] = useState('2')
  if (readOnly) return null
  return (
    <div className="border border-gray-200 rounded-lg p-2 space-y-2 bg-gray-50">
      <span className="block text-sm font-medium text-gray-700">Counting</span>
      <div className="flex flex-wrap items-center gap-2 text-sm text-gray-700">
        <span>1 to</span>
        <input type="number" min={1} max={60} value={count} onChange={(e) => setCount(e.target.value)} aria-label="Count up to"
          className="w-16 border border-gray-300 rounded px-2 py-1" />
        <span>leave every</span>
        <input type="number" min={0} max={10} value={gap} onChange={(e) => setGap(e.target.value)} aria-label="Leave every how many empty"
          className="w-14 border border-gray-300 rounded px-2 py-1" />
        <span>th empty</span>
        <Button type="button" size="sm" variant="secondary" onClick={() => onChange(countingShapes(part, count, gap, allIds([part])))}>Fill the row</Button>
      </div>
      <span className="block text-xs text-gray-500">0 or 1 leaves none empty. An empty shape gets its number as its answer, for the key.</span>
    </div>
  )
}

const NAMES_WORDS = {
  list: { title: 'Add parts by picture name', example: 'apple, mango 4, star', help: 'One part per picture; a number after a name is how many are drawn. Empty parts are replaced.' },
  row: { title: 'Add pictures by name', example: 'apple, mango, star', help: 'One picture per name. Empty places are filled first.' },
  mark_items: { title: 'Add pictures by name', example: 'apple, mango, star', help: 'One item per picture. Empty items are replaced.' },
}

/** Type picture names ("apple, mango 4, star") instead of opening the picker once per picture: numbered parts, a row
 * of pictures (Name the pictures) or items to mark. ``usedIds``: the part ids of the whole question. */
export function PictureNamesHelper({ part, onChange, readOnly, usedIds }) {
  const { catalog } = usePictureLookups()
  const [text, setText] = useState('')
  const [unknown, setUnknown] = useState([])
  const [left, setLeft] = useState(0)
  if (readOnly || !canNamePictures(part)) return null
  const words = NAMES_WORDS[part.kind]
  const apply = () => {
    const { found, unknown: missing } = picturesFromNames(text, catalog)
    setUnknown(missing)
    const next = partWithPictures(part, found, usedIds)
    setLeft(next.left)
    if (found.length) { onChange(next.part); setText('') }
  }
  return (
    <div className="border border-gray-200 rounded-lg p-2 space-y-2 bg-gray-50">
      <label className="block text-sm font-medium text-gray-700" htmlFor={`names-${part.id}`}>{words.title}</label>
      <div className="flex gap-2">
        <input id={`names-${part.id}`} value={text} onChange={(e) => setText(e.target.value)} placeholder={words.example}
          onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); apply() } }}
          className="flex-1 min-w-0 border border-gray-300 rounded px-2 py-1 text-sm" />
        <Button type="button" size="sm" variant="secondary" disabled={!text.trim()} onClick={apply}>Add</Button>
      </div>
      <span className="block text-xs text-gray-500">{words.help}</span>
      {unknown.length > 0 && <span className="block text-xs text-amber-700">Not in the picture library: {unknown.join(', ')}</span>}
      {left > 0 && <span className="block text-xs text-amber-700">{left} not added: at most {MAX_ENTRIES} items.</span>}
    </div>
  )
}
