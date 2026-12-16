import React from 'react';
import renderer, { act } from 'react-test-renderer';
import { CommentRow } from '../components/exams/CommentTools';

jest.mock('../services/api', () => ({ examinationsApi: {} }));
jest.mock('../hooks/useScopedQuery', () => ({ useScopedQuery: jest.fn() }));

// A manager reads comments on results and report cards but cannot change them.
const row = { key: 's1', label: 'Maths', subjectId: 1, text: 'Strong work', source: null };
const draw = (readOnly: boolean) => {
  let tree: renderer.ReactTestRenderer;
  act(() => {
    tree = renderer.create(
      <CommentRow row={row} readOnly={readOnly} onSave={async () => {}} onRegenerate={async () => {}} />);
  });
  return JSON.stringify(tree!.toJSON());
};

describe('CommentRow', () => {
  it('shows the text and no buttons when read only', () => {
    const out = draw(true);
    expect(out).toContain('Strong work');
    expect(out).not.toMatch(/Edit|Regenerate/);
  });
  it('keeps the buttons for everyone else', () => {
    expect(draw(false)).toMatch(/Edit[\s\S]*Regenerate/);
  });
});
