// Pure helpers for questions made of parts (Question Parts, docs/QUESTION_PARTS_PHASE2.md): finding, adding,
// moving and copying parts, numbered-part items, table rows and columns, a part's one-line summary, "still to fill",
// and a design without its content. No React here, so the phone (Phase 3) can share this file the way it shares
// blockDocument.js. The server (backend examinations/paper_blocks/parts.py) is the judge of what is valid.
//
// A part is found by its path from the block's ``data``: ['parts', 0, 'children', 1] is the second part inside the
// first part. Lists of parts sit at: children (row, frame), template (numbered parts), sections[s] (card),
// columns[c] (columns) and cells[r][c].parts (table).

export const PARTS_BLOCK = 'custom'
export const LAYOUT_KINDS = ['list', 'row', 'columns', 'table', 'card', 'frame']
export const MAX_DEPTH = 3

export function isPartsBlock(block) {
  return block?.type === PARTS_BLOCK
}

export function kindSpec(partKinds, kind) {
  return (partKinds?.kinds || []).find((spec) => spec.kind === kind) || null
}

export function contentFieldNames(partKinds, kind) {
  return (kindSpec(partKinds, kind)?.fields || []).filter((f) => f.content).map((f) => f.name)
}

// ---------------------------------------------------------------- paths

export function getAt(holder, path) {
  return path.reduce((value, step) => (value == null ? undefined : value[step]), holder)
}

/** A copy of ``holder`` with the value at ``path`` replaced (only the objects on the way are copied). */
export function setAt(holder, path, value) {
  if (!path.length) return value
  const [step, ...rest] = path
  const copy = Array.isArray(holder) ? [...holder] : { ...(holder || {}) }
  copy[step] = setAt(holder?.[step], rest, value)
  return copy
}

/** The block's data with a function applied to the value at ``path``. */
export function updateAt(block, path, fn) {
  return { ...block, data: setAt(block.data || {}, path, fn(getAt(block.data || {}, path))) }
}

/** Where the lists of parts inside a part are (relative to the part). */
export function childLists(part) {
  switch (part?.kind) {
    case 'row':
    case 'frame':
      return [{ path: ['children'], label: 'Parts' }]
    case 'list':
      return [{ path: ['template'], label: 'Design of one part' }]
    case 'card':
      return (part.sections || []).map((_s, i) => ({ path: ['sections', i], label: `Section ${i + 1}` }))
    case 'columns':
      return (part.columns || []).map((_c, i) => ({ path: ['columns', i], label: `Column ${i + 1}` }))
    case 'table':
      return (part.cells || []).flatMap((row, r) => (row || []).map((_cell, c) => ({
        path: ['cells', r, c, 'parts'], label: `Row ${r + 1}, column ${c + 1}`,
      })))
    default:
      return []
  }
}

/** Every part with its path and depth, in order (list designs once, items not expanded). */
export function outline(parts, base = ['parts'], depth = 0) {
  const rows = []
  ;(parts || []).forEach((part, index) => {
    if (!part || typeof part !== 'object') return
    const path = [...base, index]
    rows.push({ part, path, depth })
    childLists(part).forEach((list) => {
      rows.push(...outline(getAt(part, list.path), [...path, ...list.path], depth + 1))
    })
  })
  return rows
}

export function allIds(parts) {
  return new Set(outline(parts).map((row) => row.part.id).filter(Boolean))
}

export function freshId(used) {
  let n = used.size + 1
  while (used.has(`p${n}`)) n += 1
  used.add(`p${n}`)
  return `p${n}`
}

function layoutDepth(path) {
  // Each part on the way that holds parts adds one level; 'parts' and the list names are the steps between.
  return path.filter((step) => ['children', 'template', 'sections', 'columns', 'cells'].includes(step)).length
}

/** Whether a part may be put inside the list of parts at ``listPath`` (layout parts at most MAX_DEPTH deep). */
export function canPlace(kind, listPath) {
  return !LAYOUT_KINDS.includes(kind) || layoutDepth(listPath) < MAX_DEPTH
}

// ---------------------------------------------------------------- new parts

function fieldDefault(field) {
  if (field.default !== undefined) return field.default
  return undefined
}

/** A new part of ``kind`` with its defaults and a fresh id; layout parts start with something to fill. */
export function newPart(partKinds, kind, used) {
  const spec = kindSpec(partKinds, kind)
  const part = { id: freshId(used), kind }
  ;(spec?.fields || []).forEach((field) => {
    const value = fieldDefault(field)
    if (value !== undefined) part[field.name] = value
  })
  switch (kind) {
    case 'list':
      part.template = [{ id: freshId(used), kind: 'text' }]
      part.items = [{}, {}]
      break
    case 'row':
    case 'frame':
      part.children = []
      break
    case 'columns':
      part.count = 2
      part.columns = [[], []]
      break
    case 'table':
      part.rows = part.rows || 3
      part.cols = part.cols || 2
      part.cells = Array.from({ length: part.rows }, () => Array.from({ length: part.cols }, () => ({ parts: [] })))
      break
    case 'card':
      part.sections = [[], []]
      break
    case 'options':
      part.options = [{ text: '' }, { text: '' }]
      break
    case 'mark_items':
    case 'ordering':
      part.entries = [{ text: '' }, { text: '' }]
      break
    case 'sort_groups':
      part.groups = ['', '']
      part.entries = [{ text: '' }, { text: '' }]
      break
    // Wave 3 diagrams (Phase 6): start with something to type into.
    case 'venn':
      part.circles = ['', '']
      part.entries = [{ text: '' }, { text: '' }]
      break
    case 'flow':
      part.steps = [{ text: '' }, { text: '' }, { text: '' }]
      break
    case 'timeline':
      part.events = [{ date: '', text: '' }, { date: '', text: '' }, { date: '', text: '' }]
      break
    case 'mind_map':
      part.branches = [{ text: '' }, { text: '' }, { text: '' }, { text: '' }]
      break
    // Wave 3 maths (Phase 6, batch 6b)
    case 'number_bond':
      part.pieces = ['', '']
      break
    case 'bar_model':
      part.pieces = [{ value: '' }, { value: '' }]
      break
    case 'graph':
      part.rows = [{ label: '' }, { label: '' }, { label: '' }]
      break
    // Wave 3 puzzles and cut and paste (Phase 6, batch 6c)
    case 'word_search':
      part.words = ['', '', '']
      break
    case 'crossword':
      part.entries = [{ word: '', clue: '' }, { word: '', clue: '' }, { word: '', clue: '' }]
      break
    case 'cut_strip':
      part.pieces = [{ text: '' }, { text: '' }, { text: '' }]
      break
    default:
  }
  return part
}

// ---------------------------------------------------------------- puzzles (Phase 6, batch 6c)

/** Parts whose words the server places; "Shuffle" asks it for a new arrangement. */
export const PUZZLE_KINDS = ['word_search', 'crossword']

/** The same puzzle with a new arrangement: the server places the words from ``seed``, so a new seed is a new grid. */
export function shufflePuzzle(part) {
  const seed = Number.isInteger(part?.seed) ? part.seed : 0
  return { ...part, seed: (seed + 1) % 100000 }
}

// ---------------------------------------------------------------- items to mark, order or sort (Phase 5)

export const ENTRY_KINDS = ['mark_items', 'ordering', 'sort_groups']

/**
 * The answer of an entries part kept in step with its items: a removed item takes its answer with it, a moved one
 * keeps its own. ``answer`` is: the right items' numbers (mark), each item's right place from 1 (order), or each
 * item's group number (sort).
 */
export function entriesRemove(part, index) {
  const entries = (part.entries || []).filter((_e, i) => i !== index)
  const answer = part.answer || []
  let next
  if (part.kind === 'mark_items') next = answer.filter((a) => a !== index).map((a) => (a > index ? a - 1 : a))
  else if (part.kind === 'ordering') {
    const gone = answer[index]
    next = answer.filter((_a, i) => i !== index).map((a) => (Number.isInteger(gone) && a > gone ? a - 1 : a))
  } else next = answer.filter((_a, i) => i !== index)
  return withAnswer({ ...part, entries }, next)
}

export function entriesMove(part, index, step) {
  const to = index + step
  const entries = [...(part.entries || [])]
  if (to < 0 || to >= entries.length) return part
  ;[entries[index], entries[to]] = [entries[to], entries[index]]
  const answer = [...(part.answer || [])]
  if (part.kind === 'mark_items') {
    const swap = (a) => (a === index ? to : a === to ? index : a)
    return withAnswer({ ...part, entries }, answer.map(swap).sort((a, b) => a - b))
  }
  if (answer.length > Math.max(index, to)) [answer[index], answer[to]] = [answer[to], answer[index]]
  return withAnswer({ ...part, entries }, answer)
}

/** Sets one item's answer: mark (true / false), order (its place from 1), sort (its group number). */
export function entriesSetAnswer(part, index, value) {
  if (part.kind === 'mark_items') {
    const answer = (part.answer || []).filter((a) => a !== index)
    return withAnswer(part, value ? [...answer, index].sort((a, b) => a - b) : answer)
  }
  // Order and sort keep one answer per item; an item not set yet is filled with the first choice.
  const fallback = part.kind === 'ordering' ? 1 : 0
  const answer = (part.entries || []).map((_e, i) => (Number.isInteger(part.answer?.[i]) ? part.answer[i] : fallback))
  answer[index] = value
  return withAnswer(part, answer)
}

function withAnswer(part, answer) {
  const next = { ...part }
  if (answer && answer.length) next.answer = answer
  else delete next.answer
  return next
}

/** A copy of parts with every id replaced, keeping list items pointing at the new ids. */
export function reId(parts, used) {
  const copy = JSON.parse(JSON.stringify(parts || []))
  const visit = (list) => (list || []).forEach((part) => {
    if (!part || typeof part !== 'object') return
    const oldIds = new Map()
    if (part.kind === 'list') {
      outline(part.template, ['template']).forEach(({ part: inner }) => {
        const fresh = freshId(used)
        oldIds.set(inner.id, fresh)
        inner.id = fresh
      })
      part.items = (part.items || []).map((item) => Object.fromEntries(
        Object.entries(item || {}).filter(([key]) => key !== 'question_id').map(([key, value]) => [oldIds.get(key) || key, value]),
      ))
    }
    part.id = freshId(used)
    if (part.kind !== 'list') childLists(part).forEach((inner) => visit(getAt(part, inner.path)))
  })
  visit(copy)
  return copy
}

// ---------------------------------------------------------------- changing the tree

function splitPath(path) {
  return { listPath: path.slice(0, -1), index: path[path.length - 1] }
}

export function insertPart(block, listPath, index, part) {
  return updateAt(block, listPath, (list) => {
    const next = [...(list || [])]
    next.splice(index ?? next.length, 0, part)
    return next
  })
}

export function removePart(block, path) {
  const { listPath, index } = splitPath(path)
  return updateAt(block, listPath, (list) => (list || []).filter((_p, i) => i !== index))
}

export function movePart(block, path, delta) {
  const { listPath, index } = splitPath(path)
  const list = getAt(block.data || {}, listPath) || []
  const to = index + delta
  if (to < 0 || to >= list.length) return block
  return updateAt(block, listPath, (current) => {
    const next = [...current]
    const [moved] = next.splice(index, 1)
    next.splice(to, 0, moved)
    return next
  })
}

/** Moves a part to another place in the same list (drag and drop). */
export function movePartTo(block, path, toIndex) {
  const { index } = splitPath(path)
  return movePart(block, path, toIndex - index)
}

export function duplicatePart(block, path) {
  const { listPath, index } = splitPath(path)
  const used = allIds(block.data?.parts)
  const [copy] = reId([getAt(block.data || {}, path)], used)
  return insertPart(block, listPath, index + 1, copy)
}

// ---------------------------------------------------------------- numbered parts (list items)

/** The template with one item's content put back in (by part id), as the server's ``resolve_item``. */
export function resolveItem(partKinds, template, item) {
  const values = item || {}
  const fill = (parts) => (parts || []).map((part) => {
    if (!part || typeof part !== 'object') return part
    let next = { ...part }
    const given = values[part.id]
    if (given && typeof given === 'object') {
      contentFieldNames(partKinds, part.kind).forEach((name) => {
        if (name in given) next[name] = given[name]
      })
    }
    childLists(next).forEach((list) => { next = setAt(next, list.path, fill(getAt(next, list.path))) })
    return next
  })
  return fill(template)
}

/** The template's parts that hold content, in order: what an item's card asks for. */
export function itemFields(partKinds, template) {
  return outline(template, ['template'])
    .map(({ part }) => ({ part, fields: (kindSpec(partKinds, part.kind)?.fields || []).filter((f) => f.content) }))
    .filter((entry) => entry.fields.length)
}

export function setItemValue(item, partId, name, value) {
  const current = { ...((item || {})[partId] || {}) }
  if (value === undefined) delete current[name]
  else current[name] = value
  return { ...(item || {}), [partId]: current }
}

export function addItem(list) {
  return { ...list, items: [...(list.items || []), {}] }
}

export function removeItem(list, index) {
  return { ...list, items: (list.items || []).filter((_i, i) => i !== index) }
}

export function moveItem(list, index, delta) {
  const items = [...(list.items || [])]
  const to = index + delta
  if (to < 0 || to >= items.length) return list
  const [moved] = items.splice(index, 1)
  items.splice(to, 0, moved)
  return { ...list, items }
}

// ---------------------------------------------------------------- tables

export function tableAddRow(table, at) {
  const cols = table.cols || 1
  const cells = [...(table.cells || [])]
  cells.splice(at ?? cells.length, 0, Array.from({ length: cols }, () => ({ parts: [] })))
  return { ...table, rows: cells.length, cells }
}

export function tableRemoveRow(table, index) {
  if ((table.cells || []).length <= 1) return table
  const cells = table.cells.filter((_r, i) => i !== index)
  return { ...table, rows: cells.length, cells }
}

export function tableAddColumn(table, at) {
  const cells = (table.cells || []).map((row) => {
    const next = [...row]
    next.splice(at ?? next.length, 0, { parts: [] })
    return next
  })
  const cols = (table.cols || 0) + 1
  const out = { ...table, cols, cells }
  if (Array.isArray(table.widths) && table.widths.length) {
    const widths = [...table.widths]
    widths.splice(at ?? widths.length, 0, Math.max(5, Math.round(100 / cols)))
    out.widths = widths
  }
  return out
}

export function tableRemoveColumn(table, index) {
  if ((table.cols || 0) <= 1) return table
  const out = { ...table, cols: table.cols - 1, cells: (table.cells || []).map((row) => row.filter((_c, i) => i !== index)) }
  if (Array.isArray(table.widths)) out.widths = table.widths.filter((_w, i) => i !== index)
  return out
}

// ---------------------------------------------------------------- columns

export function setColumnCount(part, count) {
  const columns = [...(part.columns || [])]
  while (columns.length < count) columns.push([])
  const next = { ...part, count, columns: columns.slice(0, count) }
  if (Array.isArray(part.answer)) next.answer = part.answer.filter((link) => link.every(([c]) => c < count))
  if (Array.isArray(part.headings)) next.headings = part.headings.slice(0, count)
  if (Array.isArray(part.box)) next.box = part.box.slice(0, count)
  return next
}

/** The entry of the second column matched to row ``row`` of the first (or null). */
export function matchOf(part, row) {
  const link = (part.answer || []).find(([[c, r]]) => c === 0 && r === row)
  return link ? link[1][1] : null
}

export function setMatch(part, row, target) {
  const others = (part.answer || []).filter(([[c, r]]) => !(c === 0 && r === row))
  return { ...part, answer: target == null ? others : [...others, [[0, row], [1, target]]] }
}

// ---------------------------------------------------------------- summaries and checks

const plain = (html) => String(html || '').replace(/<[^>]*>/g, ' ').replace(/&nbsp;/g, ' ').replace(/\s+/g, ' ').trim()

export function partSummary(part, partKinds) {
  const label = kindSpec(partKinds, part?.kind)?.label || part?.kind || 'Part'
  switch (part?.kind) {
    case 'text':
    case 'blanks': {
      const text = plain(part.text)
      return text ? `${label}: ${text.slice(0, 40)}${text.length > 40 ? '…' : ''}` : label
    }
    case 'list':
      return `${label} (${(part.items || []).length})`
    case 'table':
      return `${label} ${part.rows || 0} × ${part.cols || 0}`
    case 'columns':
      return `${label} (${part.count || 2})`
    case 'options':
      // A numbered design's options part has none of its own (each part brings them): no "(0)".
      return (part.options || []).length ? `${label} (${part.options.length})` : label
    case 'shape_label':
      return `${label}${part.label ? `: ${part.label}` : ''}`
    case 'word_bank':
      return `${label} (${(part.words || []).length})`
    case 'tiles':
      return `${label} (${(part.tiles || []).length})`
    case 'label_picture':
      return `${label} (${(part.pointers || []).length})`
    case 'trace':
      return part.text ? `${label}: ${part.text}` : label
    case 'column_sum':
      return (part.numbers || []).length ? `${label}: ${(part.numbers || []).join(` ${part.operation || '+'} `)}` : label
    case 'long_division':
      return part.dividend ? `${label}: ${part.dividend} ÷ ${part.divisor || '?'}` : label
    case 'mark_items':
    case 'ordering':
    case 'sort_groups':
      return (part.entries || []).length ? `${label} (${part.entries.length})` : label
    case 'legend':
      return `${label} (${(part.rows || []).length})`
    case 'venn': {
      const names = (part.circles || []).filter((c) => String(c || '').trim())
      return names.length ? `${label}: ${names.join(' / ')}` : label
    }
    case 'flow':
      return `${label} (${(part.steps || []).length})`
    case 'timeline':
      return `${label} (${(part.events || []).length})`
    case 'mind_map':
      return part.centre ? `${label}: ${part.centre}` : label
    case 'number_bond': {
      const shown = [part.whole, ...(part.pieces || [])].map((v) => String(v ?? '').trim() || '?')
      return `${label}: ${shown[0]} = ${shown.slice(1).join(' + ')}`
    }
    case 'graph':
      return part.title ? `${label}: ${part.title}` : `${label} (${(part.rows || []).length})`
    case 'word_search':
      return `${label} (${(part.words || []).filter((w) => String(w || '').trim()).length})`
    case 'crossword':
      return `${label} (${(part.entries || []).length})`
    case 'cut_strip':
      return `${label} (${(part.pieces || []).length})`
    default:
      return label
  }
}

/** What a parts question is in one line, for the question list ("Multiple choice, 4 parts"). */
export function partsBlockSummary(block, partKinds) {
  const parts = block?.data?.parts || []
  const design = (partKinds?.designs || []).find((d) => d.id === block?.design)
  const first = parts[0]
  const count = first?.kind === 'list' ? (first.items || []).length : null
  const name = design?.label || 'Own design'
  return count != null ? `${name} · ${count} part${count === 1 ? '' : 's'}` : name
}

/** A scanned parts question in the review list: its design ("Multiple choice · 4 parts"), else what it is made of. */
export function scannedLabel(block, partKinds) {
  if ((partKinds?.designs || []).some((d) => d.id === block?.design)) return partsBlockSummary(block, partKinds)
  const first = (block?.data?.parts || [])[0]
  return (first && kindSpec(partKinds, first.kind)?.label) || 'Question'
}

function emptyValue(value) {
  if (value === undefined || value === null) return true
  if (typeof value === 'string') return !value.replace(/<[^>]*>/g, '').trim()
  if (Array.isArray(value)) return value.length === 0
  return false
}

/** Whether a parts question still has an empty required value (the server decides; this only colours the list). */
export function partsStillToFill(block, partKinds) {
  const parts = block?.data?.parts
  if (!Array.isArray(parts) || !parts.length) return true
  const check = (list) => (list || []).some((part) => {
    if (!part || typeof part !== 'object') return false
    if (part.kind === 'list') {
      const items = part.items || []
      return !items.length || items.some((item) => check(resolveItem(partKinds, part.template, item)))
    }
    if (!part.optional) {
      const missing = (kindSpec(partKinds, part.kind)?.fields || []).some((field) => (
        !field.optional && field.default === undefined && field.kind !== 'bool'
        && !['template', 'children', 'sections', 'columns', 'cells'].includes(field.name) && emptyValue(part[field.name])
      ))
      if (missing) return true
      if (part.kind === 'row' && !(part.children || []).length) return true
    }
    return childLists(part).some((inner) => check(getAt(part, inner.path)))
  })
  return check(parts)
}

/** A design without its content, keeping its size (the server strips it again before saving). */
export function stripContent(parts, partKinds) {
  return (parts || []).filter((p) => p && typeof p === 'object').map((part) => {
    const next = { ...part }
    contentFieldNames(partKinds, part.kind).forEach((name) => {
      if (!['items', 'columns', 'cells'].includes(name)) delete next[name]
    })
    if (part.kind === 'list') {
      next.template = stripContent(part.template, partKinds)
      next.items = (part.items || []).map(() => ({}))
    } else if (part.kind === 'row' || part.kind === 'frame') {
      next.children = stripContent(part.children, partKinds)
    } else if (part.kind === 'card') {
      next.sections = (part.sections || []).map((s) => stripContent(s, partKinds))
    } else if (part.kind === 'columns') {
      next.columns = (part.columns || []).map((c) => stripContent(c, partKinds))
    } else if (part.kind === 'table') {
      next.cells = (part.cells || []).map((row) => row.map((cell) => ({ parts: stripContent(cell?.parts, partKinds) })))
    }
    return next
  })
}

/** A new parts question from a design (built-in or the school's), or blank. */
export function newPartsBlock({ id, title = '', marks = 0, design = null, parts = [] }) {
  const block = { id, type: PARTS_BLOCK, title, marks, data: { parts: JSON.parse(JSON.stringify(parts || [])) } }
  if (design) block.design = design
  return block
}

// ---------------------------------------------------------------- keys and bank ids

function newKey() {
  return Math.random().toString(36).slice(2, 10)
}

function mapLists(parts, fn) {
  return (parts || []).map((part) => {
    if (!part || typeof part !== 'object') return part
    let next = part.kind === 'list' ? fn(part) : part
    childLists(next).forEach((list) => { next = setAt(next, list.path, mapLists(getAt(next, list.path), fn)) })
    return next
  })
}

/** Every numbered-part item gets a ``key``, so the bank ids the server gives back can be matched to it. */
export function withPartsKeys(document) {
  return {
    ...document,
    blocks: (document?.blocks || []).map((block) => (!isPartsBlock(block) ? block : {
      ...block,
      data: {
        ...block.data,
        parts: mapLists(block.data?.parts, (list) => ({
          ...list,
          items: (list.items || []).map((item) => (item && typeof item === 'object' && !item.key ? { ...item, key: newKey() } : item)),
        })),
      },
    })),
  }
}

function itemsByKey(parts, out = new Map()) {
  mapLists(parts, (list) => {
    ;(list.items || []).forEach((item) => { if (item?.key) out.set(item.key, item) })
    return list
  })
  return out
}

/** After an autosave: the server's bank ids put into the parts questions the teacher kept editing. */
export function mergePartsSavedIds(local, saved) {
  const savedById = new Map((saved?.blocks || []).filter(isPartsBlock).map((block) => [block.id, block]))
  return {
    ...local,
    blocks: (local?.blocks || []).map((block) => {
      const match = isPartsBlock(block) ? savedById.get(block.id) : null
      if (!match) return block
      const savedItems = itemsByKey(match.data?.parts)
      const parts = mapLists(block.data?.parts, (list) => ({
        ...list,
        items: (list.items || []).map((item) => {
          const found = item?.key ? savedItems.get(item.key) : null
          return found?.question_id && found.question_id !== item.question_id ? { ...item, question_id: found.question_id } : item
        }),
      }))
      const next = { ...block, data: { ...block.data, parts } }
      if (match.question_id) next.question_id = match.question_id
      return JSON.stringify(next) === JSON.stringify(block) ? block : next
    }),
  }
}

/** A copy of a parts question is a new question: no bank links, new item keys. */
export function duplicatePartsBlock(block, id) {
  const copy = JSON.parse(JSON.stringify(block))
  copy.id = id
  delete copy.question_id
  delete copy.beside // a copy starts on its own row
  copy.data = { ...copy.data, parts: mapLists(copy.data?.parts, (list) => ({
    ...list,
    items: (list.items || []).map((item) => {
      if (!item || typeof item !== 'object') return item
      const { question_id: _drop, ...rest } = item
      return { ...rest, key: newKey() }
    }),
  })) }
  return copy
}

// ---------------------------------------------------------------- old question types as parts (Phase 4)
// The twin of the server's designs.from_old_block: a question of one of the 20 old types (from the question bank, a
// photo scan or an old paper) as the same question made of parts, so the editors only ever hold parts questions.
// docs/paper-contract/parts-from-old.json pins the server's output; partsDocument.test.js checks this matches it.

const TEXT_TYPES = ['mcq', 'true_false', 'fill_blank', 'short_answer', 'long_answer', 'essay']
const WRITTEN_LINES = { short_answer: 2, long_answer: 8, essay: 15 }
const OLD_SHAPES = { cloud: 'cloud', box: 'box', train: 'train_car' }
const FRAME_STYLES = { solid: 'solid', dashed: 'dashed', none: 'none' }
const asList = (value) => (Array.isArray(value) ? value : [])
// An old draft could keep a choice question with no options yet; an options part needs two (same as the server).
const twoAtLeast = (options) => [...options, ...Array.from({ length: Math.max(0, 2 - options.length) }, () => ({ text: '' }))]
const isInt = (value) => Number.isInteger(value)

function itemKeys(item) {
  const out = {}
  ;['bloom_level', 'question_id'].forEach((key) => { if (item[key] !== undefined && item[key] !== null) out[key] = item[key] })
  return out
}

function oldTextParts(kind, data) {
  const template = [{ id: 'pic', kind: 'picture', optional: true, place: 'beside', size: 'm' }]
  template.push(kind === 'fill_blank' ? { id: 'q', kind: 'blanks' } : { id: 'q', kind: 'text' })
  if (kind === 'mcq') {
    const columns = String(data.columns || 'auto')
    template.push({ id: 'opts', kind: 'options', style: 'plain', keys: 'letter', per_row: ['1', '2', '4'].includes(columns) ? Number(columns) : 'auto' })
  } else if (kind === 'true_false') {
    template.push({ id: 'tf', kind: 'true_false' })
  } else if (WRITTEN_LINES[kind]) {
    const lines = isInt(data.lines) ? data.lines : WRITTEN_LINES[kind]
    template.push(lines ? { id: 'lines', kind: 'writing', style: 'lines', lines } : { id: 'lines', kind: 'writing', style: 'lines', lines: 1, optional: true })
  }
  const items = asList(data.items).map((raw) => {
    const item = raw && typeof raw === 'object' ? raw : { text: raw }
    const out = itemKeys(item)
    if (item.picture) out.pic = { picture: item.picture }
    out.q = { text: String(item.text || '') }
    if (kind === 'fill_blank' && Array.isArray(item.answers) && item.answers.length) out.q.answers = item.answers.map(String)
    if (kind === 'mcq') {
      const options = asList(item.options).map((o) => (o && typeof o === 'object' ? o : { text: o }))
      const opts = { options: twoAtLeast(options) }
      const answer = String(item.answer || '').trim().toUpperCase()
      if (answer && 'ABCDEF'.indexOf(answer) >= 0) opts.answer = ['ABCDEF'.indexOf(answer)]
      out.opts = opts
    } else if (kind === 'true_false' && ['TRUE', 'FALSE'].includes(item.answer)) {
      out.tf = { answer: item.answer }
    } else if (WRITTEN_LINES[kind] && item.answer) {
      out.lines = { answer: item.answer }
    }
    return out
  })
  const part = { id: 'items', kind: 'list', numbering: data.numbering || 'roman', template, items }
  if (data.or_between === true) part.or_between = true
  else if (isInt(data.attempt)) part.attempt = data.attempt
  return [part]
}

function oldEntry(item, id) {
  const entry = item && typeof item === 'object' ? item : { text: item }
  if (entry.picture) return { id, kind: 'picture', picture: entry.picture, size: 'm' }
  return { id, kind: 'text', text: String(entry.text || '') }
}

function oldActivityParts(kind, data) {
  switch (kind) {
    case 'writing_grid':
      return [{ id: 'grid', kind: 'writing', style: 'grid', rows: data.rows, cols: data.cols }]
    case 'handwriting_lines':
      return [{ id: 'band', kind: 'writing', style: 'band', rows: data.rows, cols: data.cols, band: data.style || 'four', colour: data.colour || 'colour' }]
    case 'missing_sequence': {
      const shape = OLD_SHAPES[data.shape || 'cloud'] || 'cloud'
      const children = asList(data.items).map((label, i) => {
        const child = { id: `s${i + 1}`, kind: 'shape_label', shape }
        if (String(label ?? '').trim()) child.label = String(label)
        return child
      })
      return [{ id: 'seq', kind: 'row', per_row: data.per_row || 4, centre_last: true, children }]
    }
    case 'count_write':
      return [{ id: 'rows', kind: 'list', numbering: 'none',
        template: [{ id: 'r', kind: 'row', children: [{ id: 'pics', kind: 'picture_repeat', size: 's' }, { id: 'box', kind: 'answer_box', size: 'm', align: 'end' }] }],
        items: asList(data.rows).filter((row) => row && typeof row === 'object').map((row) => ({ pics: { picture: row.picture, count: row.count } })) }]
    case 'compare_objects': {
      const part = { id: 'cmp', kind: 'compare', mode: data.mode || 'size' }
      if (data.picture) part.picture = data.picture
      if (data.scales) part.scales = data.scales
      return [part]
    }
    case 'find_colour':
      return [{ id: 'fc', kind: 'frame', style: 'rounded', children: [
        { id: 'target', kind: 'outline', text: String(data.target || ''), size: 'xl' },
        { id: 'circles', kind: 'row', children: asList(data.items).map((item, i) => ({ id: `c${i + 1}`, kind: 'shape_label', shape: 'circle', label: String(item) })) },
      ] }]
    case 'match_columns':
      return [{ id: 'mc', kind: 'columns', count: 2, dots: Boolean(data.dots), box: [data.left_box || 'none', data.right_box || 'none'],
        columns: [asList(data.left).map((item, i) => oldEntry(item, `l${i + 1}`)), asList(data.right).map((item, i) => oldEntry(item, `r${i + 1}`))] }]
    case 'letter_grid': {
      const letters = { id: 'letters', kind: 'letter_rows', rows: asList(data.rows) }
      if (!data.picture) return [letters]
      return [{ id: 'lg', kind: 'row', children: [{ ...letters, width: 62 },
        { id: 'pf', kind: 'frame', children: [{ id: 'pic', kind: 'picture', picture: data.picture, size: 'full' }] }] }]
    }
    case 'picture_choice':
      return [{ id: 'pc', kind: 'row', per_row: data.per_row || 3, children: asList(data.items).map((raw, i) => {
        const item = raw && typeof raw === 'object' ? raw : {}
        return { id: `c${i + 1}`, kind: 'card', sections: [
          [{ id: `c${i + 1}p`, kind: 'picture', picture: item.picture, size: 'm' }],
          [{ id: `c${i + 1}o`, kind: 'options', style: 'boxed', keys: 'none', options: twoAtLeast(asList(item.options).map((o) => ({ text: String(o) }))) }],
        ] }
      }) }]
    case 'colour_picture': {
      const part = { id: 'cp', kind: 'frame', style: FRAME_STYLES[data.frame || 'solid'] || 'solid',
        children: [{ id: 'pic', kind: 'picture', picture: data.picture, size: 'full' }] }
      if (isInt(data.height)) part.height = data.height
      return [part]
    }
    case 'picture_answer': {
      const answer = data.answer || 'line'
      const frames = asList(data.items).map((raw, i) => {
        const item = raw && typeof raw === 'object' ? raw : { picture: raw }
        const children = [{ id: `a${i + 1}p`, kind: 'picture', picture: item.picture, size: 'l', align: 'center' }]
        if (answer === 'line') children.push({ id: `a${i + 1}a`, kind: 'answer_line', length: 'full' })
        else if (answer === 'box') children.push({ id: `a${i + 1}a`, kind: 'answer_box', size: 'l', align: 'center' })
        return { id: `a${i + 1}`, kind: 'frame', style: 'none', children }
      })
      return [{ id: 'pa', kind: 'row', per_row: data.per_row || 3, centre_last: true, children: frames }]
    }
    case 'oral': {
      const items = asList(data.items).map((raw) => {
        const item = raw && typeof raw === 'object' ? raw : { text: raw }
        const out = { q: { text: String(item.text || '') } }
        if (typeof item.marks === 'number') out.marks = item.marks
        return out
      })
      return [{ id: 'oral', kind: 'list', numbering: 'number', template: [{ id: 'q', kind: 'text' }], items }]
    }
    case 'matching': {
      const items = asList(data.items).filter((item) => item && typeof item === 'object')
      return [{ id: 'm', kind: 'columns', count: 2, keys: 'number_letter', shuffle: true,
        columns: [items.map((item, i) => ({ id: `l${i + 1}`, kind: 'text', text: String(item.left || '') })),
          items.map((item, i) => ({ id: `r${i + 1}`, kind: 'text', text: String(item.right || '') }))],
        answer: items.map((_item, i) => [[0, i], [1, i]]) }]
    }
    default:
      return null
  }
}

/** An old-type question as a parts question (headings and parts questions come back unchanged; unknown types too). */
export function fromOldBlock(block) {
  if (!block || typeof block !== 'object' || block.type === 'section_heading' || block.type === PARTS_BLOCK) return block
  const data = block.data && typeof block.data === 'object' ? block.data : {}
  const parts = TEXT_TYPES.includes(block.type) ? oldTextParts(block.type, data) : oldActivityParts(block.type, data)
  if (!parts) return block
  const out = {}
  ;['id', 'title', 'marks', 'question_id', 'key', 'page_number'].forEach((key) => { if (key in block) out[key] = JSON.parse(JSON.stringify(block[key])) })
  return { ...out, type: PARTS_BLOCK, design: block.type, data: { parts: JSON.parse(JSON.stringify(parts)) } }
}

/** Every question of a list as parts (what the bank picker, the scan and a captured paper give the editors). */
export function toPartsBlocks(blocks) {
  // A scan sends questions made of parts (Phase 7) whose numbered parts have no keys yet; without them a save could
  // not match each part to its bank question and would add it to the bank again.
  return withPartsKeys({ blocks: (blocks || []).map(fromOldBlock) }).blocks
}

// ---------------------------------------------------------------- helpers carried over from the old forms (Phase 4)

/** Whether a row holds only shapes (missing numbers): the counting helper is offered for it. */
export function isShapeRow(part) {
  const children = part?.children || []
  return part?.kind === 'row' && children.every((child) => child?.kind === 'shape_label')
}

/**
 * "1 to N, leave every k-th empty" for a row of shapes (the old Missing numbers form's counting helper). The
 * shapes keep the row's shape; an empty one gets its number as its answer, for the answer key.
 */
export function countingShapes(row, count, gap, used) {
  const n = Math.min(Math.max(Math.trunc(Number(count)) || 0, 0), 60)
  const k = Math.trunc(Number(gap)) || 0
  const shape = row.children?.[0]?.shape || 'cloud'
  const size = row.children?.[0]?.size
  const children = Array.from({ length: n }, (_x, i) => {
    const child = { id: freshId(used), kind: 'shape_label', shape }
    if (size) child.size = size
    if (k >= 2 && (i + 1) % k === 0) child.answer = String(i + 1)
    else child.label = String(i + 1)
    return child
  })
  return { ...row, children }
}

/** The design part of a numbered list that holds each part's picture (a repeated picture or a picture), if any. */
export function itemPicturePart(list) {
  return outline(list?.template || [], ['template']).map((row) => row.part)
    .find((part) => part.kind === 'picture_repeat' || (part.kind === 'picture' && !part.optional)) || null
}

/**
 * The old "picture names" box: one numbered part per picture found (``found`` from pictureRefs.picturesFromNames),
 * replacing the parts that are still empty. A count typed with a name ("apple 4") sets how many are drawn.
 */
export function itemsFromPictures(list, found) {
  const holder = itemPicturePart(list)
  if (!holder) return list
  // A new part starts with a count and no picture ({ picture: '', count: 3 }); that alone is not filled in, and
  // keeping it left an empty first part that stopped the worksheet being set to Ready.
  const hasContent = (value) => {
    if (Array.isArray(value)) return value.some(hasContent)
    if (value && typeof value === 'object') return Object.values(value).some(hasContent)
    return typeof value === 'number' || (typeof value === 'string' && value.trim() !== '')
  }
  const filled = (list.items || []).filter((item) => Object.entries(item || {}).some(([key, value]) => {
    if (['key', 'question_id'].includes(key) || !value || typeof value !== 'object') return false
    if (key !== holder.id) return hasContent(value)
    const { count: _count, ...rest } = value
    return hasContent(rest)
  }))
  const added = (found || []).map(({ picture, count }) => {
    const value = { picture }
    if (holder.kind === 'picture_repeat') value.count = Number.isInteger(count) ? Math.min(12, Math.max(1, count)) : 3
    return { [holder.id]: value }
  })
  return { ...list, items: [...filled, ...added] }
}

/** The picture of one child of a picture row: the child itself, or the only picture in its frame. */
function childPicture(child) {
  if (child?.kind === 'picture') return child
  if (child?.kind !== 'frame') return null
  const pictures = (child.children || []).filter((part) => part?.kind === 'picture')
  return pictures.length === 1 ? pictures[0] : null
}

/** A row of pictures (Name the pictures, Pictures with an answer space): each child is one picture, framed or not. */
export function isPictureRow(part) {
  return part?.kind === 'row' && (part.children || []).length > 0 && part.children.every((child) => childPicture(child))
}

/** Whether the "type the picture names" box is offered for a part. */
export function canNamePictures(part) {
  return part?.kind === 'mark_items' || isPictureRow(part) || (part?.kind === 'list' && Boolean(itemPicturePart(part)))
}

/** Most items the server takes in an "Items to mark" part. */
export const MAX_ENTRIES = 12

function withChildPicture(child, picture) {
  if (child.kind === 'picture') return { ...child, picture }
  return { ...child, children: child.children.map((part) => (part?.kind === 'picture' ? { ...part, picture } : part)) }
}

/** A copy of a row's child with the same look and nothing filled in. */
function blankChild(child, used) {
  const [copy] = reId([JSON.parse(JSON.stringify(child))], used)
  const clear = (part) => {
    const next = { ...part }
    ;['answer', 'caption', 'picture'].forEach((name) => delete next[name])
    if (next.kind === 'text') next.text = ''
    if (Array.isArray(next.children)) next.children = next.children.map(clear)
    return next
  }
  return clear(copy)
}

/**
 * Pictures found by name put into a part: numbered parts of a list, pictures of a row, or items to mark. Places with no
 * picture yet are used first and any left over go. Returns the part and how many pictures did not fit.
 * ``used``: every part id of the question, so a new picture never takes one that is in use elsewhere.
 */
export function partWithPictures(part, found, used = allIds([part])) {
  const pictures = found || []
  if (!pictures.length) return { part, left: 0 }
  if (part.kind === 'mark_items') {
    const empty = (entry) => !entry?.picture && !String(entry?.text || '').trim()
    let next = part
    for (let i = (part.entries || []).length - 1; i >= 0; i -= 1) if (empty(part.entries[i])) next = entriesRemove(next, i)
    const room = Math.max(0, MAX_ENTRIES - (next.entries || []).length)
    const added = pictures.slice(0, room).map(({ picture }) => ({ text: '', picture }))
    return { part: { ...next, entries: [...(next.entries || []), ...added] }, left: pictures.length - added.length }
  }
  if (isPictureRow(part)) {
    const ids = new Set(used)
    const waiting = pictures.map(({ picture }) => picture)
    const last = part.children[part.children.length - 1]
    const children = part.children.map((child) => (
      childPicture(child).picture || !waiting.length ? child : withChildPicture(child, waiting.shift())))
      .filter((child) => childPicture(child).picture)
    waiting.forEach((picture) => children.push(withChildPicture(blankChild(last, ids), picture)))
    return { part: { ...part, children }, left: 0 }
  }
  return { part: itemsFromPictures(part, pictures), left: 0 }
}

/** The sums whose boxes are shown together when their row is chosen, not one click each. */
const ROW_FILL_KINDS = ['number_bond', 'column_sum', 'long_division']
export function isSumRow(part) {
  return part?.kind === 'row' && (part.children || []).length > 0 && part.children.every((child) => ROW_FILL_KINDS.includes(child?.kind))
}

// ---------------------------------------------------------------- label the picture, sums (Phase 5, batch 5b)

/** The picture's box in the drawing, by size (the server's parts_scenes.LABEL_PICTURE): pointers are % of this box. */
export const LABEL_PICTURE_SIZES = { s: [300, 200], m: [330, 280], l: [360, 380] }

const percent = (value, fallback = 50) => {
  const n = Math.round(Number(value))
  return Number.isFinite(n) ? Math.min(100, Math.max(0, n)) : fallback
}

/** Pointer indexes in the order their boxes are numbered on paper: left side top to bottom, then the right side. */
export function pointerOrder(part) {
  const pointers = part?.pointers || []
  return pointers.map((_p, i) => i).sort((a, b) => {
    const pa = pointers[a] || {}
    const pb = pointers[b] || {}
    const side = (pa.side === 'right' ? 1 : 0) - (pb.side === 'right' ? 1 : 0)
    if (side) return side
    return percent(pa.y) - percent(pb.y) || a - b
  })
}

/** The number printed in each pointer's box, by pointer index. */
export function pointerNumbers(part) {
  const numbers = []
  pointerOrder(part).forEach((index, n) => { numbers[index] = n + 1 })
  return numbers
}

/** A new pointer at (x, y) % of the picture; its box goes on the nearer side. */
export function addPointer(part, x, y) {
  const pointer = { x: percent(x), y: percent(y), side: percent(x) < 50 ? 'left' : 'right' }
  return { ...part, pointers: [...(part.pointers || []), pointer] }
}

export function setPointer(part, index, patch) {
  const next = { ...(part.pointers || [])[index], ...patch }
  if ('x' in patch) next.x = percent(patch.x)
  if ('y' in patch) next.y = percent(patch.y)
  if (next.answer === '' || next.answer === undefined) delete next.answer
  return { ...part, pointers: (part.pointers || []).map((p, i) => (i === index ? next : p)) }
}

export function removePointer(part, index) {
  return { ...part, pointers: (part.pointers || []).filter((_p, i) => i !== index) }
}

const digitsOf = (value) => String(value ?? '').replace(/\D/g, '')

/** A column sum's answer, worked out as the server does for the key ('' while a number is missing). */
export function workedSum(part) {
  const numbers = (part?.numbers || []).map(digitsOf)
  if (numbers.length < 2 || numbers.some((n) => !n)) return ''
  const values = numbers.map((n) => BigInt(n))
  const op = part.operation || '+'
  if (op === '-') return String(values.slice(1).reduce((left, v) => left - v, values[0]))
  if (op === '×') return String(values.reduce((product, v) => product * v, BigInt(1)))
  return String(values.reduce((sum, v) => sum + v, BigInt(0)))
}

/** A long division's answer: "39 r 1", or "39" with nothing left over ('' while a number is missing). */
export function workedDivision(part) {
  const dividend = digitsOf(part?.dividend)
  const divisor = digitsOf(part?.divisor)
  if (!dividend || !divisor || Number(divisor) === 0) return ''
  const q = Math.floor(Number(dividend) / Number(divisor))
  const r = Number(dividend) % Number(divisor)
  return r ? `${q} r ${r}` : String(q)
}
