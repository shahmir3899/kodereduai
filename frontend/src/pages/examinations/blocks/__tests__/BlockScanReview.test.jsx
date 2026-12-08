import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import BlockScanReview from '../BlockScanReview'

vi.mock('../../../../services/api', () => ({
  questionPaperApi: {
    getBlockTypes: () => Promise.resolve({ data: { blocks: [
      { type: 'count_write', kind: 'activity', label: 'Count and write', fields: [] },
      { type: 'writing_grid', kind: 'activity', label: 'Writing grid', fields: [] },
      { type: 'section_heading', kind: 'layout', label: 'Section heading', fields: [] },
    ] } }),
    getPartKinds: () => Promise.resolve({ data: {
      kinds: [{ kind: 'table', label: 'Table', fields: [] }],
      designs: [{ id: 'mcq', label: 'Multiple choice' }, { id: 'venn_sort', label: 'Venn diagram' }],
    } }),
  },
}))
vi.mock('../PicturePicker', () => ({
  describePicture: (ref) => (typeof ref === 'string' && ref !== 'robot'
    ? { label: ref, image: `/lib/${ref}.png` }
    : ref?.url ? { label: 'Picture from the old paper', image: ref.url } : { label: String(ref), image: null }),
  usePictureLookups: () => ({ catalog: [], uploads: [], makers: [] }),
}))
vi.mock('../../PaperPageViewer', () => ({ default: ({ activePage }) => <div>photo page {activePage}</div> }))

const result = {
  scan_mode: 'blocks',
  header: { total_marks: 15 },
  notes: ['Question 3 (Draw) was left out: unknown kind of question.'],
  pictures: { library: 1, cropped: 1, missing: 1 },
  blocks: [
    { id: 'h', type: 'section_heading', title: 'Section A', page_number: 1 },
    { id: 'a', type: 'count_write', title: 'Count and write?', marks: 5, page_number: 1,
      data: { rows: [{ picture: 'apple', count: 3 }, { picture: { url: 'https://files/c.jpg' }, count: 2 }, { picture: 'robot', count: 1 }] } },
    { id: 'b', type: 'writing_grid', title: 'Write 1 to 20', marks: 10, page_number: 2, data: { rows: 4, cols: 5 } },
  ],
}
const pages = [{ page_number: 1, image_url: 'https://files/p1.jpg' }, { page_number: 2, image_url: 'https://files/p2.jpg' }]

function renderReview(props = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <BlockScanReview result={result} pages={pages} onAccept={vi.fn()} onStartOver={vi.fn()} {...props} />
    </QueryClientProvider>,
  )
}

describe('BlockScanReview', () => {
  it('shows each block with its kind, pictures, notes and the marks check', async () => {
    renderReview()
    expect(await screen.findByText(/Q1 · Count and write/)).toBeInTheDocument()
    expect(screen.getByText(/Q2 · Writing grid · page 2/)).toBeInTheDocument()
    expect(screen.getByText('Section A')).toBeInTheDocument()
    expect(screen.getByText(/1 from the library, 1 cut from the photo/)).toBeInTheDocument()
    expect(screen.getByText(/left out: unknown kind/)).toBeInTheDocument()
    expect(screen.getByAltText('apple')).toHaveAttribute('src', '/lib/apple.png')
    expect(screen.getByTitle(/Not found/)).toHaveTextContent('robot')
    expect(screen.getByText(/15 \/ 15 marks/)).toBeInTheDocument()
  })

  it('names questions made of parts by their design, or by what they are made of', async () => {
    const part = (id, design, parts) => ({ id, type: 'custom', design, title: id, marks: 1, data: { parts } })
    renderReview({ result: { blocks: [
      part('m', 'mcq', [{ id: 'l', kind: 'list', items: [{}, {}, {}, {}] }]),
      part('v', 'venn_sort', [{ id: 'v', kind: 'venn' }]),
      part('t', undefined, [{ id: 't', kind: 'table' }]),
    ] } })
    expect(await screen.findByText('Q1 · Multiple choice · 4 parts')).toBeInTheDocument()
    expect(screen.getByText('Q2 · Venn diagram')).toBeInTheDocument()
    expect(screen.getByText('Q3 · Table')).toBeInTheDocument()
  })

  it('adds only the ticked blocks', async () => {
    const onAccept = vi.fn()
    renderReview({ onAccept })
    fireEvent.click(await screen.findByLabelText('Add question 2 to the paper'))
    expect(screen.getByText(/add up to 5 marks; the paper says 15/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Add 2 to the paper' }))
    expect(onAccept.mock.calls[0][0].map((b) => b.id)).toEqual(['h', 'a'])
  })

  it('moves the photo to the page of a clicked block, and starts over', async () => {
    const onStartOver = vi.fn()
    renderReview({ onStartOver })
    fireEvent.click(await screen.findByText('Write 1 to 20'))
    expect(screen.getByText('photo page 2')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Start over' }))
    expect(onStartOver).toHaveBeenCalled()
  })

  it('cannot add nothing', async () => {
    renderReview({ result: { ...result, blocks: [result.blocks[2]], header: {} } })
    fireEvent.click(await screen.findByLabelText('Add question 1 to the paper'))
    expect(screen.getByRole('button', { name: 'Add 0 to the paper' })).toBeDisabled()
  })

  it('offers to renumber a Word paper whose numbers repeat', async () => {
    const onAccept = vi.fn()
    const word = { ...result, blocks: [result.blocks[0], { ...result.blocks[1], label: '1' }, { ...result.blocks[2], label: '1' }] }
    renderReview({ word: true, pages: [], result: word, onAccept })
    fireEvent.click(await screen.findByRole('button', { name: 'Renumber 1, 2, 3' }))
    expect(screen.queryByRole('button', { name: 'Renumber 1, 2, 3' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /Save paper/ }))
    expect(onAccept.mock.calls[0][0].map((b) => b.label)).toEqual([undefined, '1', '2'])
  })

  it('lets the number and marks of a Word paper be fixed, and checks the exam total', async () => {
    const onAccept = vi.fn()
    const word = { ...result, blocks: [
      { ...result.blocks[1], label: '1', flag: 'Read as 5 marks, but the line in the file ends with 8.' },
      { ...result.blocks[2], label: '2' },
    ] }
    renderReview({ word: true, pages: [], result: word, examTotal: '20.00', onAccept })
    expect(screen.getByText(/ends with 8/)).toBeInTheDocument()
    expect(screen.getByText(/add up to 15 marks; the exam says 20/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Marks of question 1'), { target: { value: '10' } })
    fireEvent.change(screen.getByLabelText('Printed number of question 2'), { target: { value: '3(a)' } })
    expect(screen.queryByText(/ends with 8/)).toBeNull()
    expect(screen.getByText(/20 \/ 20 marks: the questions add up to the exam total/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Save paper \(2\)/ }))
    const kept = onAccept.mock.calls[0][0]
    expect(kept.map((b) => [b.label, b.marks])).toEqual([['1', 10], ['3(a)', 10]])
  })
})
