import fs from 'fs';
import path from 'path';
import { addTarget } from '../services/partsForm';
import {
  addPointer, shufflePuzzle, duplicatePartsBlock, entriesRemove, pointerNumbers, workedDivision, workedSum, entriesSetAnswer, fromOldBlock, insertPart, isPartsBlock, mergePartsSavedIds, newPart, partsBlockSummary, partsStillToFill, stripContent,
  tableAddRow, withPartsKeys, type PartKinds,
} from '../services/shared/partsDocument';
import { applyStructure, structureFromBlocks, type Block } from '../services/shared/blockDocument';

// Questions made of parts on the phone (docs/QUESTION_PARTS_PHASE3.md). The phone uses the web's own helpers
// (services/shared/partsDocument.js is a generated copy), so these check the copy is the web file and that the phone's
// own pieces agree with the server's part list and the test-set fixtures.
const read = (file: string) => fs.readFileSync(path.resolve(__dirname, '../..', file), 'utf8');
const partKinds = JSON.parse(read('docs/paper-contract/parts-kinds.json')) as PartKinds;
const { questions } = JSON.parse(read('docs/paper-contract/parts-fixtures.json')) as { questions: Array<{ id: string; block: Block }> };
const fixture = (id: string): Block => JSON.parse(JSON.stringify(questions.find((q) => q.id === id)!.block));

describe('the shared helpers', () => {
  it('are the web file, unchanged', () => {
    const web = read('frontend/src/pages/examinations/blocks/partsDocument.js').replace(/\r\n/g, '\n');
    const phone = read('mobile/services/shared/partsDocument.js').replace(/\r\n/g, '\n');
    expect(phone.split('\n').slice(1).join('\n')).toBe(web);
  });

  it('read every test-set question as complete', () => {
    for (const q of questions) {
      expect(isPartsBlock(q.block)).toBe(true);
      expect(partsStillToFill(q.block, partKinds)).toBe(false);
    }
    expect(partsBlockSummary(fixture('TS01'), partKinds)).toBe('Multiple choice · 4 parts');
  });
});

describe('adding a part on the phone', () => {
  it('goes inside a part that holds parts, else after the chosen one', () => {
    const block = fixture('TS20');
    expect(addTarget(block, null, partKinds)).toMatchObject({ listPath: ['parts'], index: 1 });
    const inRow = addTarget(block, ['parts', 0, 'template', 0], partKinds);
    expect(inRow.listPath).toEqual(['parts', 0, 'template', 0, 'children']);
    expect(inRow.index).toBe(2);
    expect(inRow.where).toMatch(/^inside “Side by side”/);
    const afterBox = addTarget(block, ['parts', 0, 'template', 0, 'children', 1], partKinds);
    expect(afterBox).toMatchObject({ listPath: ['parts', 0, 'template', 0, 'children'], index: 2 });
    expect(afterBox.where).toBe('after “Answer box”');
  });

  it('makes a part from the served defaults and adds table rows', () => {
    const table = newPart(partKinds, 'table', new Set());
    expect([table.rows, table.cols, table.border]).toEqual([3, 2, 'all']);
    expect(tableAddRow(table).cells).toHaveLength(4);
    const block = insertPart({ id: 'q', type: 'custom', data: { parts: [] } }, ['parts'], 0, table);
    expect(block.data?.parts[0].kind).toBe('table');
  });
});

describe('saving and copying', () => {
  it('keys numbered parts and takes the bank ids back after an autosave', () => {
    const local = withPartsKeys({ blocks: [fixture('TS01')] });
    const key = local.blocks[0].data?.parts[0].items[0].key;
    expect(key).toBeTruthy();
    const saved = JSON.parse(JSON.stringify(local));
    saved.blocks[0].data.parts[0].items[0].question_id = 42;
    const merged = mergePartsSavedIds(local, saved);
    expect(merged.blocks[0].data?.parts[0].items[0].question_id).toBe(42);
    const copy = duplicatePartsBlock(merged.blocks[0], 'copy');
    expect(copy.data?.parts[0].items[0].question_id).toBeUndefined();
  });

  it('saves a design without its content but with its size', () => {
    const [list] = stripContent(fixture('TS01').data?.parts, partKinds);
    expect(list.items).toEqual([{}, {}, {}, {}]);
    expect(list.template[1].style).toBe('boxed');
  });

  it('keeps parts questions through the Structure step', () => {
    const registry = { blocks: [] };
    const rows = structureFromBlocks([fixture('TS01')], registry);
    expect(rows[0]).toMatchObject({ type: 'custom', design: 'mcq', parts: 4 });
    const { blocks } = applyStructure([fixture('TS01')], [{ ...rows[0], parts: 5 }], registry);
    expect(blocks[0].data?.parts[0].items).toHaveLength(5);
  });
});

describe('old question types as parts on the phone (Phase 4)', () => {
  it('turns every contract case into what the server gives', () => {
    const { cases } = JSON.parse(read('docs/paper-contract/parts-from-old.json')) as { cases: Array<{ old: Block; parts: Block }> };
    expect(cases.length).toBeGreaterThan(40);
    for (const c of cases) expect(fromOldBlock(c.old)).toEqual(c.parts);
  });
});

describe('items to mark, order or sort on the phone (Phase 5)', () => {
  it('reads the new test-set questions as complete and keeps answers in step', () => {
    for (const id of ['TS15', 'TS17', 'TS27', 'TS32']) expect(partsStillToFill(fixture(id), partKinds)).toBe(false);
    const mark = fixture('TS15').data?.parts[0];
    expect(entriesRemove(mark, 0).answer).toEqual([0, 2, 3, 5]);
    expect(entriesSetAnswer({ kind: 'ordering', entries: [{}, {}] }, 1, 1).answer).toEqual([1, 1]);
  });

  it('offers the new built-in designs', () => {
    expect(partKinds.designs.filter((d) => d.new).map((d) => d.id)).toEqual(expect.arrayContaining(['join_letters', 'sort_groups']));
  });
});

describe('label the picture and sums on the phone (Phase 5, batch 5b)', () => {
  it('reads the 5b test-set questions as complete, numbers pointers and works sums', () => {
    for (const id of ['TS07', 'TS09', 'TS11', 'TS14', 'TS35']) expect(partsStillToFill(fixture(id), partKinds)).toBe(false);
    const lp = fixture('TS11').data?.parts[0];
    expect(pointerNumbers(addPointer(lp, 10, 0))).toEqual([4, 2, 5, 3, 1]);
    expect(workedSum({ kind: 'column_sum', numbers: ['67', '25'] })).toBe('92');
    expect(workedDivision({ kind: 'long_division', dividend: '84', divisor: '4' })).toBe('21');
  });
});


describe('Wave 3 diagrams on the phone (Phase 6, batch 6a)', () => {
  it('reads the samples as complete and starts new diagrams with boxes to type into', () => {
    for (const id of ['TW01', 'TW02', 'TW03', 'TW04', 'TW05', 'TW06', 'TW07', 'TW08', 'TW09', 'TW10', 'TW11',
      'TW12', 'TW13', 'TW14', 'TW15', 'TW16']) {
      expect(partsStillToFill(fixture(id), partKinds)).toBe(false);
    }
    expect(newPart(partKinds, 'number_bond', new Set<string>()).pieces).toEqual(['', '']);
    expect(partKinds.designs.map((d) => d.id)).toEqual(expect.arrayContaining(['number_bonds', 'bar_model', 'pictograph',
      'word_search', 'crossword', 'cut_paste']));
    expect(shufflePuzzle({ id: 'c', kind: 'crossword', seed: 4 }).seed).toBe(5);
    const used = new Set<string>();
    expect(newPart(partKinds, 'venn', used).circles).toEqual(['', '']);
    expect(newPart(partKinds, 'mind_map', used).branches).toHaveLength(4);
    expect(partKinds.designs.filter((d) => d.new).map((d) => d.id)).toEqual(
      expect.arrayContaining(['venn_sort', 'flow_cycle', 'timeline', 'mind_map']));
  });
});
