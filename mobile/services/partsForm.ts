// Phone-only helpers for the parts form (docs/QUESTION_PARTS_PHASE3.md). The shared logic is in
// services/shared/partsDocument.js (the web's own file); this holds what only the phone's sheets need.
import type { Block } from './shared/blockDocument';
import { childLists, getAt, kindSpec, type Part, type PartKinds, type PartPath } from './shared/partsDocument';

const ADD_INSIDE = ['row', 'frame', 'list', 'card'];

/** Where "Add part" puts a new part: inside the chosen part when it holds parts, else just after it (as the web). */
export function addTarget(block: Block, selectedPath: PartPath | null, partKinds: PartKinds): { listPath: PartPath; index: number; where: string } {
  const parts: Part[] = block.data?.parts ?? [];
  const selected: Part | undefined = selectedPath ? getAt(block.data ?? {}, selectedPath) : undefined;
  const label = kindSpec(partKinds, selected?.kind)?.label ?? 'part';
  if (selected && selectedPath && ADD_INSIDE.includes(selected.kind)) {
    const inner = childLists(selected)[0];
    const listPath = [...selectedPath, ...inner.path];
    return { listPath, index: (getAt(block.data ?? {}, listPath) ?? []).length, where: `inside “${label}” (${inner.label.toLowerCase()})` };
  }
  if (selected && selectedPath) {
    return { listPath: selectedPath.slice(0, -1), index: Number(selectedPath[selectedPath.length - 1]) + 1, where: `after “${label}”` };
  }
  return { listPath: ['parts'], index: parts.length, where: 'at the end of the question' };
}

