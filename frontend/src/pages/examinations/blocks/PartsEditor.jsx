import { useState } from 'react'
import Button from '../../../components/ui/Button'
import { FieldInput, NumberBox } from './BlockForm'
import { withMarks } from './blockDocument'
import PartPicker from './PartPicker'
import PartsOutline from './PartsOutline'
import {
  CardSections, ColumnsEditor, CountingHelper, EntriesEditor, GridCellsEditor, ListItemsEditor, OptionsEditor, PictureNamesHelper,
  PointerEditor, TableEditor, WorkedAnswer,
} from './PartFields'
import {
  allIds, childLists, isShapeRow, duplicatePart, getAt, insertPart, kindSpec, movePart, movePartTo, newPart, removePart, updateAt,
  PUZZLE_KINDS, shufflePuzzle,
} from './partsDocument'

// The right-hand panel for a question made of parts (docs/QUESTION_PARTS_PHASE2.md): heading and marks, the parts
// as an indented list, "Add part", the settings of the chosen part, and "Save design for the school".

const inputClass = 'w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-transparent disabled:bg-gray-50'
// Fields with their own editor (PartFields.jsx) or set by buttons there, so FieldInput does not show them too.
const OWN_FIELDS = {
  list: ['template', 'items'],
  row: ['children'],
  frame: ['children'],
  card: ['sections'],
  columns: ['columns', 'answer', 'count', 'headings', 'box'],
  table: ['cells', 'rows', 'cols', 'widths'],
  options: ['options', 'answer'],
  writing: ['filled', 'answers'],
  compare: ['scales'],
  mark_items: ['entries', 'answer'],
  ordering: ['entries', 'answer'],
  sort_groups: ['entries', 'answer'],
  label_picture: ['pointers'],
  word_search: ['seed'],
  crossword: ['seed'],
}
const WRITING_FIELDS = {
  lines: ['style', 'lines', 'answer'],
  dotted_lines: ['style', 'lines', 'answer'],
  band: ['style', 'rows', 'cols', 'band', 'colour'],
  grid: ['style', 'rows', 'cols'],
}
const ADD_INSIDE = ['row', 'frame', 'list', 'card']

function coerce(field, value) {
  // Choices like "per line" mix 'auto' and numbers; a <select> hands back text, the server wants the number.
  if (field.kind !== 'choice' || value === undefined) return value
  return field.choices.find((choice) => String(choice) === String(value)) ?? value
}

function PartSettings({ part, partKinds, onChange, readOnly, inDesign }) {
  const spec = kindSpec(partKinds, part?.kind)
  if (!part || !spec) return null
  const own = OWN_FIELDS[part.kind] || []
  const writingOnly = part.kind === 'writing' ? WRITING_FIELDS[part.style || 'lines'] : null
  const COMMON = ['align', 'width', 'optional']
  const fields = spec.fields.filter((field) => !own.includes(field.name) && !COMMON.includes(field.name)
    && !(inDesign && field.content)
    && !(writingOnly && !writingOnly.includes(field.name)))
  const commons = spec.fields.filter((f) => COMMON.includes(f.name))
  const set = (name, value) => {
    const next = { ...part }
    if (value === undefined || value === '') delete next[name]
    else next[name] = value
    onChange(next)
  }
  return (
    <div className="space-y-3">
      <p className="text-xs text-gray-500">{spec.hint}</p>
      {inDesign && spec.fields.some((f) => f.content) && (
        <p className="text-xs text-blue-800 bg-blue-50 rounded px-2 py-1.5">
          This part is in the design of the numbered parts: what it says is filled in for each part under “Numbered parts”.
        </p>
      )}
      {fields.map((field) => (
        <FieldInput key={field.name} field={field} value={part[field.name]} readOnly={readOnly}
          onChange={(value) => set(field.name, coerce(field, value))} />
      ))}
      {part.kind === 'list' && <PictureNamesHelper part={part} onChange={onChange} readOnly={readOnly} />}
      {part.kind === 'list' && <ListItemsEditor part={part} partKinds={partKinds} onChange={onChange} readOnly={readOnly} />}
      {isShapeRow(part) && <CountingHelper part={part} onChange={onChange} readOnly={readOnly} />}
      {part.kind === 'options' && !inDesign && (
        <OptionsEditor value={part} readOnly={readOnly}
          onChange={(next) => onChange({ ...part, options: next.options, ...(next.answer.length ? { answer: next.answer } : { answer: undefined }) })} />
      )}
      {['mark_items', 'ordering', 'sort_groups'].includes(part.kind) && !inDesign && (
        <EntriesEditor part={part} onChange={onChange} readOnly={readOnly} />
      )}
      {part.kind === 'label_picture' && !inDesign && <PointerEditor part={part} onChange={onChange} readOnly={readOnly} />}
      {['column_sum', 'long_division'].includes(part.kind) && !inDesign && <WorkedAnswer part={part} />}
      {PUZZLE_KINDS.includes(part.kind) && !inDesign && !readOnly && (
        <div className="flex items-center gap-2">
          <Button type="button" size="sm" variant="secondary" onClick={() => onChange(shufflePuzzle(part))}>Shuffle</Button>
          <span className="text-xs text-gray-500">The app places the words; Shuffle tries a new arrangement.</span>
        </div>
      )}
      {part.kind === 'columns' && <ColumnsEditor part={part} partKinds={partKinds} onChange={onChange} readOnly={readOnly} />}
      {part.kind === 'table' && <TableEditor part={part} onChange={onChange} readOnly={readOnly} />}
      {part.kind === 'card' && <CardSections part={part} onChange={onChange} readOnly={readOnly} />}
      {part.kind === 'writing' && part.style === 'grid' && !inDesign && (
        <GridCellsEditor part={part} onChange={onChange} readOnly={readOnly} />
      )}
      {commons.length > 0 && (
        <details className="border-t border-gray-100 pt-2">
          <summary className="text-xs text-gray-600 cursor-pointer">Place and size</summary>
          <div className="mt-2 space-y-2">
            {commons.map((field) => (
              <FieldInput key={field.name} compact field={field} value={part[field.name]} readOnly={readOnly}
                onChange={(value) => set(field.name, coerce(field, value))} />
            ))}
          </div>
        </details>
      )}
    </div>
  )
}

export default function PartsEditor({ block, partKinds, onChange, readOnly = false, problems = [], optionalMarks = false, onSaveDesign }) {
  const parts = block?.data?.parts || []
  const [selectedPath, setSelectedPath] = useState(parts.length ? ['parts', 0] : null)
  const [pickerOpen, setPickerOpen] = useState(false)
  const selected = selectedPath ? getAt(block.data || {}, selectedPath) : null
  const selectedSpec = kindSpec(partKinds, selected?.kind)
  const design = (partKinds?.designs || []).find((d) => d.id === block.design)

  // Where "Add part" puts the new part: inside the chosen part when it holds parts, else just after it.
  let target = { listPath: ['parts'], index: parts.length, where: 'at the end of the question' }
  if (selected && ADD_INSIDE.includes(selected.kind)) {
    const inner = childLists(selected)[0]
    const listPath = [...selectedPath, ...inner.path]
    target = { listPath, index: (getAt(block.data || {}, listPath) || []).length, where: `inside “${selectedSpec?.label}” (${inner.label.toLowerCase()})` }
  } else if (selected) {
    target = { listPath: selectedPath.slice(0, -1), index: selectedPath[selectedPath.length - 1] + 1, where: `after “${selectedSpec?.label}”` }
  }

  const add = (kind) => {
    const part = newPart(partKinds, kind, allIds(parts))
    onChange(insertPart(block, target.listPath, target.index, part))
    setSelectedPath([...target.listPath, target.index])
  }
  const remove = (path) => {
    onChange(removePart(block, path))
    setSelectedPath(null)
  }
  const move = (path, delta) => {
    const next = movePart(block, path, delta)
    onChange(next)
    if (next !== block) setSelectedPath([...path.slice(0, -1), path[path.length - 1] + delta])
  }

  return (
    <div className="space-y-4">
      <div>
        <p className="text-xs uppercase tracking-wide text-gray-500">{design ? `${design.label} (made of parts)` : 'Your own design'}</p>
        {problems.length > 0 && (
          <ul className="mt-2 text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2 list-disc pl-6">
            {problems.map((problem) => <li key={problem}>{problem}</li>)}
          </ul>
        )}
      </div>
      <div className="grid grid-cols-[1fr_auto] gap-3">
        <label className="block">
          <span className="block text-sm font-medium text-gray-700 mb-1">Question heading</span>
          <input dir="auto" value={block.title || ''} onChange={(e) => onChange({ ...block, title: e.target.value })} disabled={readOnly} className={inputClass} />
        </label>
        <label className="block">
          <span className="block text-sm font-medium text-gray-700 mb-1">{optionalMarks ? 'Marks (optional)' : 'Marks'}</span>
          <NumberBox value={block.marks} onCommit={(next) => onChange(withMarks(block, next ?? '', optionalMarks))}
            limits={{ min: 0, optional: optionalMarks, fallback: 0 }} placeholder={optionalMarks ? 'none' : undefined}
            readOnly={readOnly} className={`${inputClass} w-24`} />
        </label>
      </div>

      <div className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <span className="text-sm font-medium text-gray-700">Parts</span>
          {!readOnly && <Button type="button" size="sm" onClick={() => setPickerOpen(true)}>Add part</Button>}
        </div>
        <PartsOutline
          parts={parts}
          partKinds={partKinds}
          selectedPath={selectedPath}
          readOnly={readOnly}
          onSelect={setSelectedPath}
          onMove={move}
          onMoveTo={(path, index) => { onChange(movePartTo(block, path, index)); setSelectedPath([...path.slice(0, -1), index]) }}
          onDuplicate={(path) => onChange(duplicatePart(block, path))}
          onRemove={remove}
        />
      </div>

      {selected && (
        <div className="border-t border-gray-200 pt-3">
          <p className="text-sm font-semibold text-gray-800 mb-2">{selectedSpec?.label || selected.kind} <span className="font-normal text-xs text-gray-400">{selected.id}</span></p>
          <PartSettings
            key={selectedPath.join('.')}
            part={selected}
            partKinds={partKinds}
            readOnly={readOnly}
            inDesign={selectedPath.includes('template')}
            onChange={(next) => onChange(updateAt(block, selectedPath, () => next))}
          />
        </div>
      )}

      {!readOnly && onSaveDesign && parts.length > 0 && (
        <div className="border-t border-gray-200 pt-3">
          <Button type="button" size="sm" variant="secondary" onClick={onSaveDesign}>Save this design for the school</Button>
          <p className="text-xs text-gray-500 mt-1">Saves the parts and their size, not what they say, so any teacher here can start from it.</p>
        </div>
      )}

      <PartPicker open={pickerOpen} onClose={() => setPickerOpen(false)} partKinds={partKinds}
        listPath={target.listPath} where={target.where} onPick={add} />
    </div>
  )
}
