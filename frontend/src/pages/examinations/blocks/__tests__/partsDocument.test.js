import { describe, expect, it } from 'vitest'
import fixtures from '../../../../../../docs/paper-contract/parts-fixtures.json'
import partKinds from '../../../../../../docs/paper-contract/parts-kinds.json'
import {
  entriesMove, entriesRemove, entriesSetAnswer, addPointer, pointerNumbers, removePointer, setPointer, workedDivision, workedSum,
  allIds, canPlace, duplicatePart, getAt, insertPart, itemFields, matchOf, movePart, newPart, newPartsBlock, outline,
  partsBlockSummary, partsStillToFill, removePart, resolveItem, setColumnCount, setItemValue, setMatch, stripContent,
  tableAddColumn, tableAddRow, tableRemoveColumn, tableRemoveRow, kindSpec, partSummary, PUZZLE_KINDS, shufflePuzzle, toPartsBlocks,
} from '../partsDocument'

// The fields the server serves for the kinds these tests use (GET paper-parts/, trimmed).
const KINDS = {
  kinds: [
    { kind: 'list', label: 'Numbered parts', fields: [{ name: 'template', kind: 'parts' }, { name: 'items', kind: 'items', content: true }] },
    { kind: 'row', label: 'Side by side', fields: [{ name: 'children', kind: 'parts' }, { name: 'per_row', kind: 'choice', default: 'auto', optional: true }] },
    { kind: 'frame', label: 'Frame', fields: [{ name: 'children', kind: 'parts', optional: true }] },
    { kind: 'table', label: 'Table', fields: [{ name: 'rows', kind: 'int', default: 3 }, { name: 'cols', kind: 'int', default: 2 }, { name: 'cells', kind: 'cells', content: true }] },
    { kind: 'columns', label: 'Columns to match', fields: [{ name: 'columns', kind: 'columns', content: true }, { name: 'answer', kind: 'links', content: true, optional: true }] },
    { kind: 'text', label: 'Text', fields: [{ name: 'text', kind: 'richtext', content: true }] },
    { kind: 'options', label: 'Options', fields: [{ name: 'options', kind: 'list', content: true }, { name: 'style', kind: 'choice', default: 'plain', optional: true }, { name: 'answer', kind: 'int_list', content: true, optional: true }] },
    { kind: 'answer_box', label: 'Answer box', fields: [{ name: 'answer', kind: 'text', content: true, optional: true }] },
  ],
  designs: [{ id: 'mcq', label: 'Multiple choice', parts: [] }],
}

const fixture = (id) => JSON.parse(JSON.stringify(fixtures.questions.find((q) => q.id === id).block))

describe('finding parts', () => {
  it('lists every part with its path and depth, list designs once', () => {
    const rows = outline(fixture('TS20').data.parts)
    expect(rows.map((r) => [r.part.id, r.depth])).toEqual([['p1', 0], ['r', 1], ['q', 2], ['box', 2]])
    expect(rows[3].path).toEqual(['parts', 0, 'template', 0, 'children', 1])
  })

  it('reaches parts inside table cells and columns', () => {
    const table = outline(fixture('TS03').data.parts)
    expect(table[1].path).toEqual(['parts', 0, 'cells', 0, 0, 'parts', 0])
    expect(getAt(fixture('TS03').data, table[1].path).text).toBe('<p>501</p>')
    expect(outline(fixture('TS02').data.parts).length).toBe(9)
  })

  it('keeps layout parts at most three deep', () => {
    expect(canPlace('row', ['parts', 0, 'children', 0, 'children'])).toBe(true)
    expect(canPlace('row', ['parts', 0, 'children', 0, 'children', 0, 'children'])).toBe(false)
    expect(canPlace('text', ['parts', 0, 'children', 0, 'children', 0, 'children'])).toBe(true)
  })
})

describe('changing the tree', () => {
  it('adds new parts with defaults and fresh ids', () => {
    const used = new Set(['p1'])
    const table = newPart(KINDS, 'table', used)
    expect(table.id).toBe('p2')
    expect(table.cells).toHaveLength(3)
    expect(table.cells[0]).toEqual([{ parts: [] }, { parts: [] }])
    const list = newPart(KINDS, 'list', used)
    expect(list.template[0].kind).toBe('text')
    expect(list.items).toEqual([{}, {}])
    expect(newPart(KINDS, 'options', used).style).toBe('plain')
  })

  it('inserts, moves and removes parts without touching the original', () => {
    const block = newPartsBlock({ id: 'q' })
    const one = insertPart(block, ['parts'], 0, { id: 'a', kind: 'text' })
    const two = insertPart(one, ['parts'], 1, { id: 'b', kind: 'answer_box' })
    expect(block.data.parts).toEqual([])
    expect(movePart(two, ['parts', 1], -1).data.parts.map((p) => p.id)).toEqual(['b', 'a'])
    expect(movePart(two, ['parts', 0], -1)).toBe(two)
    expect(removePart(two, ['parts', 0]).data.parts.map((p) => p.id)).toEqual(['b'])
  })

  it('duplicates a numbered design with new ids, its items following the new ids', () => {
    const block = fixture('TS01')
    const copy = duplicatePart(block, ['parts', 0])
    const [original, twin] = copy.data.parts
    expect(twin.template.map((p) => p.id)).not.toEqual(original.template.map((p) => p.id))
    const newTextId = twin.template[0].id
    expect(twin.items[0][newTextId].text).toBe('<p>Masjid is a word from:</p>')
    expect(new Set([...allIds([original]), ...allIds([twin])]).size).toBe(allIds([original]).size * 2)
  })
})

describe('numbered parts', () => {
  it('puts an item back into the design and asks only for content', () => {
    const list = fixture('TS01').data.parts[0]
    const resolved = resolveItem(KINDS, list.template, list.items[0])
    expect(resolved[0].text).toBe('<p>Masjid is a word from:</p>')
    expect(resolved[1].style).toBe('boxed')
    expect(itemFields(KINDS, list.template).map((e) => e.part.id)).toEqual(['p2', 'p3'])
    expect(setItemValue({}, 'p2', 'text', 'x')).toEqual({ p2: { text: 'x' } })
  })
})

describe('tables and columns', () => {
  it('adds and removes rows and columns, keeping widths in step', () => {
    let table = fixture('TS03').data.parts[0]
    table = tableAddRow(table)
    expect(table.rows).toBe(7)
    table = tableAddColumn(table, 1)
    expect(table.cols).toBe(3)
    expect(table.widths).toHaveLength(3)
    expect(table.cells[0][1]).toEqual({ parts: [] })
    table = tableRemoveColumn(tableRemoveRow(table, 6), 1)
    expect([table.rows, table.cols, table.widths]).toEqual([6, 2, [20, 80]])
  })

  it('sets matches and keeps them valid when a column goes', () => {
    let columns = fixture('TS02').data.parts[0]
    expect(matchOf(columns, 0)).toBe(2)
    columns = setMatch(columns, 0, 3)
    expect(matchOf(columns, 0)).toBe(3)
    expect(setColumnCount(setMatch(columns, 1, null), 1).answer).toEqual([])
  })
})

describe('summaries, checks and designs', () => {
  it('names a question by its design and part count', () => {
    expect(partsBlockSummary(fixture('TS01'), KINDS)).toBe('Multiple choice · 4 parts')
    expect(partsBlockSummary(fixture('TS03'), KINDS)).toBe('Own design')
  })

  it('knows when something is still to fill', () => {
    expect(partsStillToFill(fixture('TS01'), KINDS)).toBe(false)
    const half = fixture('TS01')
    half.data.parts[0].items.push({})
    expect(partsStillToFill(half, KINDS)).toBe(true)
    expect(partsStillToFill(newPartsBlock({ id: 'q' }), KINDS)).toBe(true)
  })

  it('strips content but keeps the size', () => {
    const [list] = stripContent(fixture('TS01').data.parts, KINDS)
    expect(list.items).toEqual([{}, {}, {}, {}])
    const [table] = stripContent(fixture('TS03').data.parts, KINDS)
    expect(table.cells[0][0].parts[0].text).toBeUndefined()
    expect(table.cells).toHaveLength(6)
  })
})

describe('old question types as parts (Phase 4)', () => {
  it('gives exactly what the server gives for every case', async () => {
    const { fromOldBlock } = await import('../partsDocument')
    const { cases } = (await import('../../../../../../docs/paper-contract/parts-from-old.json')).default
    expect(cases.length).toBeGreaterThan(40)
    cases.forEach(({ old, parts }) => expect(fromOldBlock(old)).toEqual(parts))
  })

  it('leaves headings and parts questions alone', async () => {
    const { fromOldBlock, toPartsBlocks } = await import('../partsDocument')
    const heading = { id: 'h', type: 'section_heading', title: 'A' }
    expect(fromOldBlock(heading)).toBe(heading)
    const parts = fixture('TS01')
    // Only the numbered parts' hidden keys are added (see "from a photo" below).
    const [sameHeading, sameParts] = toPartsBlocks([heading, parts])
    expect(sameHeading).toEqual(heading)
    expect(JSON.parse(JSON.stringify(sameParts, (name, value) => (name === 'key' ? undefined : value)))).toEqual(parts)
  })
})

describe('helpers carried over from the old forms', () => {
  it('fills a row of shapes 1 to N, every k-th empty with its number as the answer', async () => {
    const { countingShapes, isShapeRow } = await import('../partsDocument')
    const row = { id: 'r', kind: 'row', children: [{ id: 'a', kind: 'shape_label', shape: 'egg' }] }
    expect(isShapeRow(row)).toBe(true)
    const filled = countingShapes(row, 6, 3, new Set(['r', 'a']))
    expect(filled.children.map((c) => c.label ?? `(${c.answer})`)).toEqual(['1', '2', '(3)', '4', '5', '(6)'])
    expect(new Set(filled.children.map((c) => c.shape))).toEqual(new Set(['egg']))
  })

  it('makes one numbered part per picture name, replacing empty parts', async () => {
    const { fromOldBlock, itemsFromPictures } = await import('../partsDocument')
    const list = fromOldBlock({ type: 'count_write', data: { rows: [{ picture: '', count: 3 }] } }).data.parts[0]
    list.items = [{}]
    const next = itemsFromPictures(list, [{ picture: 'apple' }, { picture: 'mango', count: 4 }])
    expect(next.items).toEqual([{ pics: { picture: 'apple', count: 3 } }, { pics: { picture: 'mango', count: 4 } }])
  })

  it('replaces the row a new Count and write starts with (a count but no picture), keeping what was typed', async () => {
    const { fromOldBlock, itemsFromPictures } = await import('../partsDocument')
    const list = fromOldBlock({ type: 'count_write', data: { rows: [{ picture: '', count: 3 }, { picture: 'cat', count: 2 }] } }).data.parts[0]
    expect(list.items[0]).toEqual({ pics: { picture: '', count: 3 } })
    list.items.push({ pics: { picture: '', count: 3 }, box: { answer: '3' } })
    const next = itemsFromPictures(list, [{ picture: 'apple' }])
    expect(next.items).toEqual([{ pics: { picture: 'cat', count: 2 } },
      { pics: { picture: '', count: 3 }, box: { answer: '3' } }, { pics: { picture: 'apple', count: 3 } }])
  })

  it('puts pictures by name into a row of pictures, empty places first, with ids not used elsewhere', async () => {
    const { partWithPictures, isPictureRow, allIds } = await import('../partsDocument')
    const row = JSON.parse(JSON.stringify(partKinds.designs.find((d) => d.id === 'name_pictures').parts[0]))
    expect(isPictureRow(row)).toBe(true)
    row.children[0].children[1].answer = 'Cat'
    row.children[0].children[0].picture = 'cat'
    row.children[2].children[1].answer = 'Star'
    const used = new Set([...allIds([row]), 'p12'])
    const { part } = partWithPictures(row, ['apple', 'mango', 'star'].map((picture) => ({ picture })), used)
    expect(part.children.map((c) => c.children[0].picture)).toEqual(['cat', 'apple', 'mango', 'star'])
    expect(part.children.map((c) => c.children[1].answer)).toEqual(['Cat', undefined, 'Star', undefined])
    const ids = [...part.children, ...part.children.flatMap((c) => c.children)].map((p) => p.id)
    expect(new Set(ids).size).toBe(ids.length)
    expect(ids).not.toContain('p12')
    // Fewer pictures than empty places: the places left empty go.
    expect(partWithPictures(partKinds.designs.find((d) => d.id === 'name_pictures').parts[0], [{ picture: 'cat' }]).part.children).toHaveLength(1)
  })

  it('puts pictures by name into items to mark, keeping answers in step and at most 12 items', async () => {
    const { partWithPictures } = await import('../partsDocument')
    const mark = { id: 'm', kind: 'mark_items', entries: [{ text: '' }, { text: 'Dog' }, { text: '' }], answer: [1] }
    const next = partWithPictures(mark, [{ picture: 'cat', count: 3 }])
    expect(next.part).toMatchObject({ entries: [{ text: 'Dog' }, { text: '', picture: 'cat' }], answer: [0] })
    const many = partWithPictures(mark, Array.from({ length: 14 }, () => ({ picture: 'cat' })))
    expect([many.part.entries.length, many.left]).toEqual([12, 3])
  })

  it('knows a row of sums', async () => {
    const { isSumRow } = await import('../partsDocument')
    expect(['number_bonds', 'column_sums', 'name_pictures'].map((id) => isSumRow(partKinds.designs.find((d) => d.id === id).parts[0]))).toEqual([true, true, false])
  })

  it('turns a newly picked type into a parts question with its design', async () => {
    const { fromOldBlock } = await import('../partsDocument')
    const picked = fromOldBlock({ id: 'n', type: 'mcq', title: 'Choose the correct option.', marks: 5,
      data: { items: [{ text: '', options: [{ text: '' }, { text: '' }] }] } })
    expect([picked.type, picked.design, picked.marks]).toEqual(['custom', 'mcq', 5])
    expect(picked.data.parts[0].items).toHaveLength(1)
  })
})

describe('items to mark, order or sort (Phase 5)', () => {
  const order = { id: 'o', kind: 'ordering', entries: [{ text: 'Eat' }, { text: 'Wake up' }, { text: 'Wash' }], answer: [3, 1, 2] }
  it('starts new parts with two empty items (and two groups to sort into)', () => {
    expect(newPart(partKinds, 'mark_items', new Set()).entries).toEqual([{ text: '' }, { text: '' }])
    expect(newPart(partKinds, 'sort_groups', new Set()).groups).toEqual(['', ''])
  })
  it('keeps the answer in step when items are moved or removed', () => {
    expect(entriesMove(order, 0, 1)).toMatchObject({ entries: [{ text: 'Wake up' }, { text: 'Eat' }, { text: 'Wash' }], answer: [1, 3, 2] })
    // Removing "Wake up" (place 1) moves the others up a place.
    expect(entriesRemove(order, 1).answer).toEqual([2, 1])
    const mark = { kind: 'mark_items', entries: [{}, {}, {}], answer: [0, 2] }
    expect(entriesRemove(mark, 0).answer).toEqual([1])
    expect(entriesMove(mark, 0, 1).answer).toEqual([1, 2])
  })
  it('sets one answer, filling the others for order and sort', () => {
    expect(entriesSetAnswer({ kind: 'mark_items', entries: [{}, {}], answer: [1] }, 0, true).answer).toEqual([0, 1])
    expect(entriesSetAnswer({ kind: 'mark_items', entries: [{}], answer: [0] }, 0, false).answer).toBeUndefined()
    expect(entriesSetAnswer({ kind: 'sort_groups', groups: ['A', 'B'], entries: [{}, {}, {}] }, 1, 1).answer).toEqual([0, 1, 0])
  })
  it('lists the new built-in designs as parts-only designs', () => {
    const more = partKinds.designs.filter((d) => d.new).map((d) => d.id)
    expect(more).toContain('word_bank_blanks')
    expect(more.length).toBeGreaterThanOrEqual(21)
  })
})

describe('Wave 3 diagrams (Phase 6, batch 6a)', () => {
  it('starts each new diagram with something to type into', () => {
    const used = new Set()
    expect(newPart(partKinds, 'venn', used)).toMatchObject({ circles: ['', ''], entries: [{ text: '' }, { text: '' }] })
    expect(newPart(partKinds, 'flow', used).steps).toHaveLength(3)
    expect(newPart(partKinds, 'flow', used).layout).toBe('line')
    expect(newPart(partKinds, 'timeline', used).events).toHaveLength(3)
    expect(newPart(partKinds, 'mind_map', used).branches).toHaveLength(4)
    expect(newPart(partKinds, 'legend', used).style).toBe('solid')
  })

  it('names each diagram in the parts list', () => {
    expect(partSummary({ kind: 'venn', circles: ['Can fly', 'Lays eggs'] }, partKinds)).toBe('Venn diagram: Can fly / Lays eggs')
    expect(partSummary({ kind: 'mind_map', centre: 'Water' }, partKinds)).toBe('Mind map: Water')
    expect(partSummary({ kind: 'flow', steps: [{}, {}] }, partKinds)).toBe('Flow or cycle (2)')
  })

  it('starts the maths parts ready to type into and names them (batch 6b)', () => {
    const used = new Set()
    expect(newPart(partKinds, 'number_bond', used)).toMatchObject({ pieces: ['', ''], missing: 'whole', layout: 'down' })
    expect(newPart(partKinds, 'bar_model', used).pieces).toHaveLength(2)
    expect(newPart(partKinds, 'graph', used)).toMatchObject({ style: 'bar', per_picture: 1 })
    expect(newPart(partKinds, 'graph', used).rows.some((r) => r.child)).toBe(false)
    expect(partSummary({ kind: 'number_bond', whole: '10', pieces: ['', '6'] }, partKinds)).toBe('Number bond: 10 = ? + 6')
    expect(partSummary({ kind: 'graph', title: 'Pets', rows: [] }, partKinds)).toBe('Graph: Pets')
  })

  it('starts puzzles and cut and paste ready to type into, and Shuffle changes only the seed (batch 6c)', () => {
    const used = new Set()
    expect(newPart(partKinds, 'word_search', used)).toMatchObject({ words: ['', '', ''], size: 10, level: 'easy' })
    expect(newPart(partKinds, 'crossword', used).entries).toHaveLength(3)
    expect(newPart(partKinds, 'cut_strip', used)).toMatchObject({ shuffle: true })
    expect(PUZZLE_KINDS).toEqual(['word_search', 'crossword'])
    const part = { id: 'w', kind: 'word_search', words: ['CAT'] }
    expect(shufflePuzzle(part)).toEqual({ ...part, seed: 1 })
    expect(shufflePuzzle(shufflePuzzle(part)).seed).toBe(2)
    expect(partSummary({ kind: 'word_search', words: ['CAT', '', 'DOG'] }, partKinds)).toBe('Word search (2)')
    expect(partKinds.groups.map((g) => g.id)).toContain('puzzles')
  })

  it('serves the diagram fields so the plain form can edit them', () => {
    const venn = kindSpec(partKinds, 'venn')
    const entries = venn.fields.find((f) => f.name === 'entries')
    expect(entries.kind).toBe('list')
    expect(entries.fields.map((f) => f.name)).toEqual(['text', 'region', 'given'])
    expect(kindSpec(partKinds, 'mind_map').fields.find((f) => f.name === 'branches').fields.map((f) => f.kind))
      .toEqual(['text', 'bool', 'text_list'])
  })
})

describe('label the picture and sums (Phase 5, batch 5b)', () => {
  it('numbers pointers left side first, top to bottom, as the paper does', () => {
    const lp = fixture('TS11').data.parts[0]
    expect(pointerNumbers(lp)).toEqual([3, 1, 4, 2])
    const added = addPointer(lp, 80.4, 120)
    expect(added.pointers[4]).toEqual({ x: 80, y: 100, side: 'right' })
    expect(setPointer(added, 4, { answer: '' }).pointers[4].answer).toBeUndefined()
    expect(removePointer(added, 0).pointers).toHaveLength(4)
  })
  it('works sums out the way the server does', () => {
    expect(workedSum({ numbers: ['23', '14'] })).toBe('37')
    expect(workedSum({ numbers: ['352', '128'], operation: '-' })).toBe('224')
    expect(workedSum({ numbers: ['12', '3'], operation: '×' })).toBe('36')
    expect(workedSum({ numbers: ['12'] })).toBe('')
    expect(workedDivision({ dividend: '157', divisor: '4' })).toBe('39 r 1')
    expect(workedDivision({ dividend: '84', divisor: '0' })).toBe('')
  })
})


describe('questions made of parts from a photo (Phase 7)', () => {
  it('gives numbered parts keys, so a save can match their bank questions', () => {
    const scanned = [{ id: 's', type: 'custom', title: 'Q', data: { parts: [
      { id: 'l', kind: 'list', template: [{ id: 'q', kind: 'text' }], items: [{ q: { text: 'a' } }, { q: { text: 'b' } }] }] } }]
    const keys = toPartsBlocks(scanned)[0].data.parts[0].items.map((item) => item.key)
    expect(keys.every(Boolean)).toBe(true)
    expect(new Set(keys).size).toBe(2)
  })
})
