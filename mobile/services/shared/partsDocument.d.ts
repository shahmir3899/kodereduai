// Types for partsDocument.js, a generated copy of the web's frontend/src/pages/examinations/blocks/partsDocument.js
// (scripts/build-rich-editor.mjs). Hand-written: keep in step when an exported function changes.
import type { Block, BlockDocument, FieldSpec } from './blockDocument';

/** One part of a question made of parts (docs/paper-contract/parts.md). */
export interface Part {
  id?: string;
  kind: string;
  [field: string]: any;
}

/** One part kind as GET paper-parts/ describes it (backend paper_blocks/parts.py). */
export interface PartKindSpec {
  kind: string;
  label: string;
  group: string;
  hint: string;
  fields: Array<FieldSpec & { content?: boolean; min_value?: number; max_value?: number }>;
}

export interface PartKinds {
  version?: number;
  kinds: PartKindSpec[];
  groups: Array<{ id: string; label: string }>;
  designs: Array<{ id: string; label: string; parts: Part[]; new?: boolean; hint?: string; title?: string }>;
}

/** Where a part sits, from the block's ``data``: ['parts', 0, 'children', 1]. */
export type PartPath = Array<string | number>;

export const PARTS_BLOCK: 'custom';
export const LAYOUT_KINDS: string[];
export const MAX_DEPTH: number;

export function isPartsBlock(block: Partial<Block> | null | undefined): boolean;
export function kindSpec(partKinds: PartKinds | null | undefined, kind: string | undefined): PartKindSpec | null;
export function contentFieldNames(partKinds: PartKinds | null | undefined, kind: string | undefined): string[];

export function getAt(holder: unknown, path: PartPath): any;
export function setAt<T>(holder: T, path: PartPath, value: unknown): T;
export function updateAt(block: Block, path: PartPath, fn: (value: any) => any): Block;
export function childLists(part: Part | null | undefined): Array<{ path: PartPath; label: string }>;
export function outline(parts: Part[] | null | undefined, base?: PartPath, depth?: number): Array<{ part: Part; path: PartPath; depth: number }>;
export function allIds(parts: Part[] | null | undefined): Set<string>;
export function freshId(used: Set<string>): string;
export function canPlace(kind: string, listPath: PartPath): boolean;

export function newPart(partKinds: PartKinds | null | undefined, kind: string, used: Set<string>): Part;
export function reId(parts: Part[], used: Set<string>): Part[];
export function insertPart(block: Block, listPath: PartPath, index: number | undefined, part: Part): Block;
export function removePart(block: Block, path: PartPath): Block;
export function movePart(block: Block, path: PartPath, delta: number): Block;
export function movePartTo(block: Block, path: PartPath, toIndex: number): Block;
export function duplicatePart(block: Block, path: PartPath): Block;

export function resolveItem(partKinds: PartKinds | null | undefined, template: Part[] | undefined, item: Record<string, any> | undefined): Part[];
export function itemFields(partKinds: PartKinds | null | undefined, template: Part[] | undefined): Array<{ part: Part; fields: PartKindSpec['fields'] }>;
export function setItemValue(item: Record<string, any> | undefined, partId: string, name: string, value: unknown): Record<string, any>;
export function addItem(list: Part): Part;
export function removeItem(list: Part, index: number): Part;
export function moveItem(list: Part, index: number, delta: number): Part;

export function tableAddRow(table: Part, at?: number): Part;
export function tableRemoveRow(table: Part, index: number): Part;
export function tableAddColumn(table: Part, at?: number): Part;
export function tableRemoveColumn(table: Part, index: number): Part;

export function setColumnCount(part: Part, count: number): Part;
export function matchOf(part: Part, row: number): number | null;
export function setMatch(part: Part, row: number, target: number | null): Part;

export function partSummary(part: Part | null | undefined, partKinds: PartKinds | null | undefined): string;
export function partsBlockSummary(block: Block | null | undefined, partKinds: PartKinds | null | undefined): string;
export function partsStillToFill(block: Block | null | undefined, partKinds: PartKinds | null | undefined): boolean;
export function stripContent(parts: Part[] | null | undefined, partKinds: PartKinds | null | undefined): Part[];
export function newPartsBlock(options: { id: string; title?: string; marks?: number; design?: string | null; parts?: Part[] }): Block;

export function withPartsKeys<T extends Partial<BlockDocument>>(document: T): T & { blocks: Block[] };
export function mergePartsSavedIds(local: BlockDocument, saved: Partial<BlockDocument> | null | undefined): BlockDocument;
export function duplicatePartsBlock(block: Block, id: string): Block;

/** Phase 4: old question types as parts, and the helpers carried over from the old forms. */
export function fromOldBlock(block: Block): Block;
export function toPartsBlocks(blocks: Block[] | null | undefined): Block[];
export function isShapeRow(part: Part | null | undefined): boolean;
export function countingShapes(row: Part, count: unknown, gap: unknown, used: Set<string>): Part;
export function itemPicturePart(list: Part | null | undefined): Part | null;
export function isPictureRow(part: Part | null | undefined): boolean;
export function isSumRow(part: Part | null | undefined): boolean;
export function canNamePictures(part: Part | null | undefined): boolean;
export const MAX_ENTRIES: number;
export function partWithPictures(part: Part, found: Array<{ picture: string; count?: number }>, used?: Set<string>): { part: Part; left: number };
export function itemsFromPictures(list: Part, found: Array<{ picture: string; count?: number }>): Part;

// Items to mark, order or sort (Question Parts Phase 5).
export const ENTRY_KINDS: string[];
// Puzzles (Phase 6, batch 6c): the server places the words from `seed`; Shuffle gives a new seed.
export const PUZZLE_KINDS: string[];
/** A scanned parts question in the review list (Phase 7). */
export function scannedLabel(block: Block, partKinds: PartKinds | null | undefined): string;
export function shufflePuzzle(part: Part): Part;
export function entriesRemove(part: Part, index: number): Part;
export function entriesMove(part: Part, index: number, step: number): Part;
export function entriesSetAnswer(part: Part, index: number, value: number | boolean): Part;

// Label the picture and sums (Question Parts Phase 5, batch 5b).
export const LABEL_PICTURE_SIZES: Record<'s' | 'm' | 'l', [number, number]>;
export function pointerOrder(part: Part): number[];
export function pointerNumbers(part: Part): number[];
export function addPointer(part: Part, x: number, y: number): Part;
export function setPointer(part: Part, index: number, patch: Record<string, unknown>): Part;
export function removePointer(part: Part, index: number): Part;
export function workedSum(part: Part): string;
export function workedDivision(part: Part): string;
