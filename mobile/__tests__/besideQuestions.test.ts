// Two questions side by side (docs/PAPER_BUILDER_GAPS_PLAN.md, Gap 2): the phone uses the web's rule from the shared copy.
import { besideIds, canSitBeside, withBeside, type Block } from '../services/shared/blockDocument';

const q = (id: string, beside?: boolean): Block => ({ id, type: 'fill_blank', title: id, marks: 2, data: { items: [] }, ...(beside ? { beside } : {}) });

describe('side by side on the phone', () => {
  it('pairs two at most and never after a heading', () => {
    const blocks = [q('a'), q('b', true), q('c', true), { id: 'h', type: 'section_heading' }, q('d', true)];
    expect([...besideIds(blocks, null)]).toEqual(['b']);
    expect(canSitBeside(blocks, 1, null)).toBe(true);
    expect(canSitBeside(blocks, 2, null)).toBe(false);
    expect(canSitBeside(blocks, 4, null)).toBe(false);
  });

  it('switches beside on and off', () => {
    expect(withBeside(q('a'), true).beside).toBe(true);
    expect(withBeside(q('a', true), false).beside).toBeUndefined();
  });
});
