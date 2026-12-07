import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/react'
import PartsEditor from '../PartsEditor'
import partKinds from '../../../../../../docs/paper-contract/parts-kinds.json'
import fixtures from '../../../../../../docs/paper-contract/parts-fixtures.json'
import { applyStructure, structureFromBlocks } from '../blockDocument'

vi.mock('../../../../components/RichTextEditor', () => ({
  default: ({ value, onChange, placeholder }) => (
    <textarea aria-label={placeholder} value={value} onChange={(e) => onChange(e.target.value)} />
  ),
}))
vi.mock('../PicturePicker', () => ({
  default: () => null,
  describePicture: (ref) => (ref ? { label: String(ref), image: null } : null),
  usePictureLookups: () => ({ catalog: [{ name: 'apple', en: 'Apple' }, { name: 'cat', en: 'Cat' }], uploads: [], makers: [] }),
}))

const fixture = (id) => JSON.parse(JSON.stringify(fixtures.questions.find((q) => q.id === id).block))

function Harness({ start, onSave }) {
  const [block, setBlock] = useState(start)
  Harness.last = block
  return <PartsEditor block={block} partKinds={partKinds} onChange={setBlock} onSaveDesign={onSave} />
}

const last = () => Harness.last

describe('building a question from parts', () => {
  it('starts blank and adds parts from the grouped picker', () => {
    render(<Harness start={{ id: 'q', type: 'custom', title: '', marks: 5, data: { parts: [] } }} />)
    expect(screen.getByText(/No parts yet/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Add part' }))
    expect(screen.getByRole('region', { name: 'Layout' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /^Table/ }))
    expect(last().data.parts[0].kind).toBe('table')
    expect(last().data.parts[0].cells).toHaveLength(3)
    // A table is not a holder for new parts: the next part goes after it.
    fireEvent.click(screen.getByRole('button', { name: 'Add part' }))
    expect(screen.getByText(/after “Table”/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /^Answer box/ }))
    expect(last().data.parts.map((p) => p.kind)).toEqual(['table', 'answer_box'])
  })

  it('puts new parts inside a row, and moves and deletes them', () => {
    render(<Harness start={{ id: 'q', type: 'custom', title: '', marks: 5, data: { parts: [{ id: 'r', kind: 'row', children: [] }] } }} />)
    fireEvent.click(screen.getByRole('button', { name: 'Add part' }))
    expect(screen.getByText(/inside “Side by side”/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /^Text\s*Question/ }))
    fireEvent.click(screen.getByRole('button', { name: /^Side by side/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Add part' }))
    fireEvent.click(screen.getByRole('button', { name: /^Answer box/ }))
    expect(last().data.parts[0].children.map((p) => p.kind)).toEqual(['text', 'answer_box'])
    const list = screen.getByRole('list', { name: 'Parts of this question' })
    fireEvent.click(within(list).getAllByRole('button', { name: 'Move up' })[2])
    expect(last().data.parts[0].children.map((p) => p.kind)).toEqual(['answer_box', 'text'])
    fireEvent.click(within(list).getAllByRole('button', { name: 'Delete' })[1])
    expect(last().data.parts[0].children.map((p) => p.kind)).toEqual(['text'])
  })

  it('fills each numbered part and ticks the correct option', () => {
    render(<Harness start={fixture('TS01')} />)
    fireEvent.click(screen.getByRole('button', { name: /^Numbered parts \(4\)/ }))
    expect(screen.getByText('Part 4')).toBeTruthy()
    fireEvent.change(screen.getAllByRole('textbox', { name: 'Option C' })[0], { target: { value: 'Arabic language' } })
    expect(last().data.parts[0].items[0].p3.options[2].text).toBe('Arabic language')
    fireEvent.click(screen.getAllByRole('checkbox', { name: 'Correct' })[0])
    expect(last().data.parts[0].items[0].p3.answer).toEqual([0, 2])
    fireEvent.click(screen.getByRole('button', { name: 'Add a numbered part' }))
    expect(last().data.parts[0].items).toHaveLength(5)
  })

  it('grows a table and types into its cells and answers', () => {
    render(<Harness start={fixture('TS03')} />)
    fireEvent.click(screen.getByRole('button', { name: /^Table 6 × 2/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Add row' }))
    fireEvent.click(screen.getByRole('button', { name: 'Add column' }))
    expect([last().data.parts[0].rows, last().data.parts[0].cols]).toEqual([7, 3])
    fireEvent.change(screen.getByRole('textbox', { name: 'Row 7, column 1' }), { target: { value: '540' } })
    expect(last().data.parts[0].cells[6][0].parts[0]).toMatchObject({ kind: 'text', text: '540' })
    fireEvent.change(screen.getByRole('textbox', { name: 'Answer, row 7, column 2' }), { target: { value: 'five hundred forty' } })
    expect(last().data.parts[0].cells[6][1].answer).toBe('five hundred forty')
  }, 20000) // a 7 × 3 grid of boxes: slow when every test file runs at once

  it('matches entries of two columns for the answer key', () => {
    render(<Harness start={fixture('TS02')} />)
    fireEvent.click(screen.getByRole('button', { name: /^Columns to match/ }))
    const pick = screen.getAllByRole('combobox').find((el) => el.closest('label')?.textContent.startsWith('Muslims worship'))
    fireEvent.change(pick, { target: { value: '0' } })
    expect(last().data.parts[0].answer).toContainEqual([[0, 0], [1, 0]])
  })

  it('offers to save the design', () => {
    const onSave = vi.fn()
    render(<Harness start={fixture('TS01')} onSave={onSave} />)
    fireEvent.click(screen.getByRole('button', { name: 'Save this design for the school' }))
    expect(onSave).toHaveBeenCalled()
  })
})

describe('the Structure step and parts questions', () => {
  const registry = { blocks: [{ type: 'section_heading', kind: 'layout', label: 'Heading', fields: [] }] }

  it('keeps a parts question, its marks and its numbered parts', () => {
    const block = fixture('TS01')
    const rows = structureFromBlocks([block], registry)
    expect(rows[0]).toMatchObject({ type: 'custom', design: 'mcq', parts: 4, marks: 4 })
    const { blocks, removed } = applyStructure([block], [{ ...rows[0], parts: 6, marks: 6 }], registry)
    expect(removed).toEqual([])
    expect(blocks[0].marks).toBe(6)
    expect(blocks[0].data.parts[0].items).toHaveLength(6)
    const fewer = applyStructure(blocks, [{ ...rows[0], parts: 2 }], registry).blocks
    // Only the two empty parts can go: the four filled ones stay.
    expect(fewer[0].data.parts[0].items).toHaveLength(4)
  })

  it('makes a parts question for a copied row only when it is given a way to', () => {
    const row = { key: 'k', type: 'custom', design: 'mcq', marks: 2, parts: 3 }
    expect(applyStructure([], [row], registry).blocks).toEqual([])
    const made = applyStructure([], [row], registry, 'paper', {
      newPartsBlock: () => ({ id: 'n', type: 'custom', design: 'mcq', data: { parts: [{ id: 'l', kind: 'list', template: [], items: [] }] } }),
    }).blocks
    expect(made[0].data.parts[0].items).toHaveLength(3)
  })
})

describe('items to mark, order or sort (Phase 5)', () => {
  it('ticks the right items of a fixture and edits an item', () => {
    render(<Harness start={fixture('TS15')} />)
    fireEvent.click(screen.getByRole('button', { name: /Items to mark/ }))
    const items = screen.getAllByRole('textbox', { name: /^Item \d+$/ })
    expect(items).toHaveLength(8)
    const rights = screen.getAllByRole('checkbox', { name: 'Right' })
    expect(rights.filter((box) => box.checked)).toHaveLength(4)
    fireEvent.click(rights[0])
    expect(last().data.parts[0].answer).toEqual([0, 1, 3, 4, 6])
    fireEvent.click(screen.getByRole('button', { name: 'Remove item 1' }))
    expect(last().data.parts[0].entries).toHaveLength(7)
    expect(last().data.parts[0].answer).toEqual([0, 2, 3, 5])
  })

  it('sets each item’s place when putting in order', () => {
    const start = { id: 'q', type: 'custom', title: '', marks: 3, data: { parts: [
      { id: 'o', kind: 'ordering', entries: [{ text: 'Eat' }, { text: 'Wake up' }] }] } }
    render(<Harness start={start} />)
    fireEvent.click(screen.getByRole('button', { name: /Put in order/ }))
    fireEvent.change(screen.getByRole('combobox', { name: 'Right place of item 2' }), { target: { value: '1' } })
    fireEvent.change(screen.getByRole('combobox', { name: 'Right place of item 1' }), { target: { value: '2' } })
    expect(last().data.parts[0].answer).toEqual([2, 1])
  })
})

describe('label the picture and sums (Phase 5, batch 5b)', () => {
  it('lists the pointers by their printed numbers and edits a label', () => {
    render(<Harness start={fixture('TS11')} />)
    fireEvent.click(screen.getByRole('button', { name: /Label the picture/ }))
    expect(screen.getAllByRole('button', { name: /^Pointer \d$/ })).toHaveLength(4)
    fireEvent.change(screen.getByRole('textbox', { name: 'Label 1' }), { target: { value: 'leaves' } })
    expect(last().data.parts[0].pointers[1].answer).toBe('leaves')
    fireEvent.click(screen.getByRole('button', { name: 'Remove pointer 4' }))
    expect(last().data.parts[0].pointers).toHaveLength(3)
  })

  it('shows the worked answer of a column sum', () => {
    render(<Harness start={{ id: 'q', type: 'custom', title: '', marks: 2, data: { parts: [
      { id: 'c', kind: 'column_sum', numbers: ['23', '14'] }] } }} />)
    fireEvent.click(screen.getByRole('button', { name: /Column sum/ }))
    expect(screen.getByText(/Worked out:/).textContent).toContain('37')
  })
})


describe('fewer clicks (findings W7)', () => {
  const design = (id) => ({ id: 'q', type: 'custom', design: id, title: 'Q', data: { parts: JSON.parse(JSON.stringify(partKinds.designs.find((d) => d.id === id).parts)) } })

  it.each([['name_pictures', (d) => d.parts[0].children.map((c) => c.children[0].picture)], ['mark_items', (d) => d.parts[0].entries.map((e) => e.picture)]])(
    'adds pictures by name to %s', (id, pictures) => {
      render(<Harness start={design(id)} />)
      fireEvent.change(screen.getByLabelText('Add pictures by name'), { target: { value: 'apple, cat, zzz' } })
      fireEvent.click(screen.getByRole('button', { name: 'Add' }))
      expect(pictures(last().data)).toEqual(['apple', 'cat'])
      expect(screen.getByText('Not in the picture library: zzz')).toBeTruthy()
    })

  it.each(['number_bonds', 'column_sums'])('shows every sum of %s without choosing each one', (id) => {
    render(<Harness start={design(id)} />)
    const groups = screen.getAllByRole('group').filter((g) => /\d$/.test(g.getAttribute('aria-label') || ''))
    expect(groups).toHaveLength(3)
    if (id === 'number_bonds') {
      fireEvent.change(within(groups[2]).getByLabelText(/^Whole/), { target: { value: '9' } })
      expect(last().data.parts[0].children.map((c) => c.whole)).toEqual([undefined, undefined, '9'])
    }
  })
})
