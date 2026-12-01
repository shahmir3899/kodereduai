// Two questions side by side (docs/PAPER_BUILDER_GAPS_PLAN.md, Gap 2): the shared rule and the editor's checkbox.
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { applyStructure, besideIds, canSitBeside, duplicateBlock, structureFromBlocks, withBeside } from '../blockDocument'
import { duplicatePartsBlock } from '../partsDocument'
import { BesideToggle } from '../BlockPaperEditor'

const q = (id, extra = {}) => ({ id, type: 'fill_blank', title: id, marks: 2, data: { items: [] }, ...extra })
const heading = { id: 'h', type: 'section_heading', title: 'Part B' }

describe('side by side rule (same as the server page_rows)', () => {
  it('pairs a beside question with the one before, two to a row', () => {
    const blocks = [q('a'), q('b', { beside: true }), q('c', { beside: true }), q('d', { beside: true })]
    expect([...besideIds(blocks, null)]).toEqual(['b', 'd'])
  })

  it('a heading ends a row and the first question cannot sit beside', () => {
    const blocks = [q('a', { beside: true }), heading, q('b', { beside: true })]
    expect(besideIds(blocks, null).size).toBe(0)
    expect(canSitBeside(blocks, 0, null)).toBe(false)
    expect(canSitBeside(blocks, 2, null)).toBe(false)
  })

  it('offers the box only when the question before is not already second in its row', () => {
    const blocks = [q('a'), q('b', { beside: true }), q('c')]
    expect(canSitBeside(blocks, 1, null)).toBe(true)
    expect(canSitBeside(blocks, 2, null)).toBe(false)
  })

  it('copies start on their own row; structures keep the pairing', () => {
    expect(duplicateBlock(q('b', { beside: true })).beside).toBeUndefined()
    expect(duplicatePartsBlock({ id: 'p', type: 'custom', beside: true, data: { parts: [] } }, 'n').beside).toBeUndefined()
    const blocks = [q('a'), q('b', { beside: true })]
    const registry = { blocks: [{ type: 'fill_blank', label: 'Fill in the blanks', kind: 'text', fields: [] }] }
    const rows = structureFromBlocks(blocks, registry)
    expect(rows.map((row) => row.beside)).toEqual([undefined, true])
    rows[1].beside = false
    expect(applyStructure(blocks, rows, registry).blocks.map((b) => b.beside)).toEqual([undefined, undefined])
    rows[1].beside = true
    expect(applyStructure(blocks, rows, registry).blocks[1].beside).toBe(true)
    expect(withBeside(q('x'), true).beside).toBe(true)
  })
})

describe('BesideToggle', () => {
  it('ticks and clears beside', () => {
    const onChange = vi.fn()
    render(<BesideToggle block={q('b')} onChange={onChange} />)
    fireEvent.click(screen.getByRole('checkbox', { name: /next to the question before/i }))
    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ id: 'b', beside: true }))
  })

  it('says which half it prints on in an Urdu paper', () => {
    render(<BesideToggle block={q('b', { beside: true })} onChange={() => {}} rtl />)
    expect(screen.getByText(/left half/)).toBeTruthy()
  })
})
