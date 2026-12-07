import React, { useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Switch, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { Image } from 'expo-image';
import Button from '../../ui/Button';
import Select from '../../ui/Select';
import BottomSheet from '../../ui/BottomSheet';
import { FieldInput } from './BlockForm';
import {
  ENTRY_KINDS, entriesMove, entriesRemove, entriesSetAnswer,
  LABEL_PICTURE_SIZES, addPointer, pointerNumbers, removePointer, setPointer, workedDivision, workedSum,
  addItem, allIds, countingShapes, freshId, itemFields, canNamePictures, partWithPictures, MAX_ENTRIES, matchOf, moveItem, removeItem, setColumnCount, setItemValue, setMatch,
  tableAddColumn, tableAddRow, tableRemoveColumn, tableRemoveRow, type Part, type PartKinds,
} from '../../../services/shared/partsDocument';
import { richSummary, thumbUrl } from '../../../services/blockPaper';
import { describePicture } from '../../../services/shared/pictureRefs';
import { usePictureLookups } from '../../../hooks/useBlockPaper';
import { picturesFromNames } from '../../../services/shared/pictureRefs';
import { Colors, FontSize, Spacing, BorderRadius } from '../../../constants/colors';

// The editors for part fields that are more than one box (the web's PartFields.jsx): numbered parts, options,
// columns to match, tables (a cell is edited in its own small sheet: boxes in the grid are too small to type into
// on a phone), card sections and a writing grid's printed boxes.

type Dir = 'ltr' | 'rtl';
const KEYS = 'ABCDEF';
const plain = (html: unknown) => richSummary(html);

function Small({ label, text, onPress, disabled, danger }: { label: string; text: string; onPress: () => void; disabled?: boolean; danger?: boolean }) {
  return (
    <TouchableOpacity accessibilityRole="button" accessibilityLabel={label} disabled={disabled} onPress={onPress} style={[styles.small, disabled && styles.off]}>
      <Text style={[styles.smallText, danger && styles.danger]}>{text}</Text>
    </TouchableOpacity>
  );
}

// ---------------------------------------------------------------- options

export function OptionsEditor({ value, onChange, readOnly }: {
  value: { options?: Array<{ text?: string; picture?: unknown }>; answer?: number[] }; readOnly: boolean;
  onChange: (next: { options: Array<{ text?: string; picture?: unknown }>; answer: number[] }) => void;
}) {
  const options = Array.isArray(value?.options) ? value.options : [];
  const answer = Array.isArray(value?.answer) ? value.answer : [];
  const set = (next: { options?: typeof options; answer?: number[] }) => onChange({ options: next.options ?? options, answer: next.answer ?? answer });
  return (
    <View style={styles.gap}>
      {options.map((option, i) => (
        <View key={i} style={styles.row}>
          <Text style={styles.key}>{KEYS[i]}</Text>
          <TextInput style={[styles.box, styles.flex]} value={plain(option?.text)} editable={!readOnly} accessibilityLabel={`Option ${KEYS[i]}`}
            onChangeText={(t) => set({ options: options.map((o, j) => (j === i ? { ...(o || {}), text: t } : o)) })} />
          <Switch value={answer.includes(i)} disabled={readOnly} accessibilityLabel={`Option ${KEYS[i]} is correct`}
            onValueChange={(on) => set({ answer: on ? [...answer, i].sort() : answer.filter((a) => a !== i) })} />
          {!readOnly ? (
            <Small label={`Remove option ${KEYS[i]}`} text="✕" danger disabled={options.length <= 2}
              onPress={() => set({ options: options.filter((_o, j) => j !== i), answer: answer.filter((a) => a !== i).map((a) => (a > i ? a - 1 : a)) })} />
          ) : null}
        </View>
      ))}
      <Text style={styles.help}>The switch marks the correct option(s), for the answer key.</Text>
      {!readOnly && options.length < 6 ? <Button title="Add option" size="sm" variant="outline" onPress={() => set({ options: [...options, { text: '' }] })} /> : null}
    </View>
  );
}

// ---------------------------------------------------------------- numbered parts

export function ListItemsEditor({ part, partKinds, onChange, readOnly, direction }: {
  part: Part; partKinds: PartKinds; onChange: (p: Part) => void; readOnly: boolean; direction: Dir;
}) {
  const items: Array<Record<string, any>> = part.items ?? [];
  const fields = itemFields(partKinds, part.template);
  const setItem = (index: number, patch: Record<string, unknown>, partId: string) => {
    const item = Object.entries(patch).reduce((current, [name, value]) => setItemValue(current, partId, name, value), items[index]);
    onChange({ ...part, items: items.map((it, i) => (i === index ? item : it)) });
  };
  return (
    <View style={styles.gap}>
      <Text style={styles.help}>Each numbered part uses the design in the parts list. Here you fill in what each one says.</Text>
      {items.map((item, index) => (
        <View key={item?.key ?? index} style={styles.card}>
          <View style={styles.row}>
            <Text style={[styles.label, styles.flex]}>Part {index + 1}</Text>
            {!readOnly ? (
              <>
                <Small label={`Move part ${index + 1} up`} text="↑" disabled={index === 0} onPress={() => onChange(moveItem(part, index, -1))} />
                <Small label={`Move part ${index + 1} down`} text="↓" disabled={index === items.length - 1} onPress={() => onChange(moveItem(part, index, 1))} />
                <Small label={`Remove part ${index + 1}`} text="✕" danger onPress={() => onChange(removeItem(part, index))} />
              </>
            ) : null}
          </View>
          {fields.length === 0 ? <Text style={styles.help}>This design has nothing to fill in per part.</Text> : null}
          {fields.map(({ part: designPart, fields: contentFields }) => {
            const kindLabel = partKinds.kinds.find((k) => k.kind === designPart.kind)?.label ?? designPart.kind;
            const value = item?.[designPart.id as string] ?? {};
            if (designPart.kind === 'options') {
              return (
                <View key={designPart.id} style={styles.gap}>
                  <Text style={styles.labelSmall}>{kindLabel} ({designPart.id})</Text>
                  <OptionsEditor value={value} readOnly={readOnly}
                    onChange={(next) => setItem(index, { options: next.options, answer: next.answer.length ? next.answer : undefined }, designPart.id as string)} />
                </View>
              );
            }
            if (ENTRY_KINDS.includes(designPart.kind)) {
              return (
                <View key={designPart.id} style={styles.gap}>
                  <Text style={styles.labelSmall}>{kindLabel} ({designPart.id})</Text>
                  {contentFields.filter((f) => !['entries', 'answer'].includes(f.name)).map((field) => (
                    <FieldInput key={`${designPart.id}-${field.name}`} depth={1} readOnly={readOnly} direction={direction}
                      field={field} value={value[field.name]} onChange={(v) => setItem(index, { [field.name]: v }, designPart.id as string)} />
                  ))}
                  <EntriesEditor part={{ ...designPart, ...value }} readOnly={readOnly} direction={direction}
                    onChange={(next) => setItem(index, { entries: next.entries, answer: next.answer }, designPart.id as string)} />
                </View>
              );
            }
            return contentFields.filter((f) => !['columns', 'cells', 'links', 'items', 'cell_map'].includes(f.kind)).map((field) => (
              <FieldInput key={`${designPart.id}-${field.name}`} depth={1} readOnly={readOnly} direction={direction}
                field={{ ...field, label: field.label === kindLabel ? `${kindLabel} (${designPart.id})` : `${kindLabel} (${designPart.id}): ${field.label}`, optional: field.optional || designPart.optional }}
                value={value[field.name]} onChange={(v) => setItem(index, { [field.name]: v }, designPart.id as string)} />
            ));
          })}
        </View>
      ))}
      {!readOnly ? <Button title="Add a numbered part" size="sm" variant="outline" onPress={() => onChange(addItem(part))} /> : null}
    </View>
  );
}

// ---------------------------------------------------------------- items to mark, order or sort (Phase 5)

const ANSWER_WORDS: Record<string, string> = { mark_items: 'Right', ordering: 'Right place', sort_groups: 'Group' };

/** The items of an "Items to mark", "Put in order" or "Sort into groups" part, each with its answer (web: PartFields.jsx). */
export function EntriesEditor({ part, onChange, readOnly, direction }: { part: Part; onChange: (p: Part) => void; readOnly: boolean; direction: Dir }) {
  const entries: Array<{ text?: string; picture?: unknown }> = part.entries ?? [];
  const answer: number[] = Array.isArray(part.answer) ? part.answer : [];
  const groups: string[] = part.groups ?? [];
  const setEntry = (i: number, patch: Record<string, unknown>) => onChange({ ...part, entries: entries.map((e, j) => (j === i ? { ...(e || {}), ...patch } : e)) });
  return (
    <View style={styles.gap}>
      <Text style={styles.label}>
        {part.kind === 'ordering' ? 'Items, as they are printed (mixed up)' : part.kind === 'sort_groups' ? 'Items to sort' : 'Items'}
      </Text>
      {part.kind === 'sort_groups' && !groups.length ? <Text style={styles.help}>Add the group headings first, then choose each item's group.</Text> : null}
      {entries.map((entry, i) => (
        <View key={i} style={styles.card}>
          <View style={styles.row}>
            <Text style={styles.key}>{i + 1}</Text>
            <TextInput style={[styles.box, styles.flex]} value={entry?.text ?? ''} editable={!readOnly} maxLength={120}
              accessibilityLabel={`Item ${i + 1}`} placeholder="Word or number" textAlign={direction === 'rtl' ? 'right' : 'left'}
              onChangeText={(t) => setEntry(i, { text: t })} />
            {part.kind === 'mark_items' ? (
              <Switch value={answer.includes(i)} disabled={readOnly} accessibilityLabel={`Item ${i + 1} is right`}
                onValueChange={(on) => onChange(entriesSetAnswer(part, i, on))} />
            ) : null}
            {!readOnly ? (
              <>
                <Small label={`Move item ${i + 1} up`} text="↑" disabled={i === 0} onPress={() => onChange(entriesMove(part, i, -1))} />
                <Small label={`Move item ${i + 1} down`} text="↓" disabled={i === entries.length - 1} onPress={() => onChange(entriesMove(part, i, 1))} />
                <Small label={`Remove item ${i + 1}`} text="✕" danger onPress={() => onChange(entriesRemove(part, i))} />
              </>
            ) : null}
          </View>
          {part.kind !== 'mark_items' ? (
            <Select label={`${ANSWER_WORDS[part.kind]} of item ${i + 1}`} value={Number.isInteger(answer[i]) ? answer[i] : -1}
              disabled={readOnly || (part.kind === 'sort_groups' && !groups.length)}
              options={[{ value: -1, label: '—' }, ...(part.kind === 'ordering'
                ? entries.map((_e, j) => ({ value: j + 1, label: String(j + 1) }))
                : groups.map((g, j) => ({ value: j, label: g || `Group ${j + 1}` })))]}
              onChange={(v) => { if (Number(v) >= 0) onChange(entriesSetAnswer(part, i, Number(v))); }} />
          ) : null}
          <FieldInput depth={1} readOnly={readOnly} direction={direction}
            field={{ name: 'picture', label: `Picture ${i + 1}`, kind: 'picture', optional: true }}
            value={entry?.picture} onChange={(v) => setEntry(i, { picture: v || undefined })} />
        </View>
      ))}
      {part.kind === 'mark_items' ? <Text style={styles.help}>The switch marks the right items, for the answer key.</Text> : null}
      {!readOnly && entries.length < MAX_ENTRIES ? <Button title="Add item" size="sm" variant="outline" onPress={() => onChange({ ...part, entries: [...entries, { text: '' }] })} /> : null}
    </View>
  );
}

// ---------------------------------------------------------------- label the picture, sums (Phase 5, batch 5b)

/**
 * Tap the picture to add a pointer. Tap a numbered dot to pick it, then tap the picture where it should go (dragging a
 * small dot is hard on a phone). The box has the shape of the picture's box on paper (web: PartFields.jsx).
 */
export function PointerEditor({ part, onChange, readOnly }: { part: Part; onChange: (p: Part) => void; readOnly: boolean }) {
  const lookups = usePictureLookups();
  const uri = thumbUrl(describePicture(part.picture, lookups)?.image);
  const [w, h] = LABEL_PICTURE_SIZES[(part.size as 's' | 'm' | 'l') ?? 'm'] ?? LABEL_PICTURE_SIZES.m;
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [picked, setPicked] = useState<number | null>(null);
  const pointers: Array<{ x?: number; y?: number; side?: string; answer?: string }> = part.pointers ?? [];
  const numbers = pointerNumbers(part);
  if (!part.picture) return <Text style={styles.help}>Choose the picture above, then tap on it to add pointers.</Text>;
  const tap = (x: number, y: number) => {
    if (readOnly || !size.width) return;
    const px = (x / size.width) * 100;
    const py = (y / size.height) * 100;
    if (picked !== null) onChange(setPointer(part, picked, { x: px, y: py }));
    else onChange(addPointer(part, px, py));
  };
  return (
    <View style={styles.gap}>
      <Text style={styles.label}>Pointers</Text>
      <Text style={styles.help}>
        {picked === null ? 'Tap the picture to add a pointer. Tap a dot to move it.' : `Tap the picture where pointer ${numbers[picked]} should go.`}
      </Text>
      <Pressable accessibilityRole="button" accessibilityLabel="Picture: tap to add a pointer" disabled={readOnly}
        onLayout={(e) => setSize({ width: e.nativeEvent.layout.width, height: e.nativeEvent.layout.height })}
        onPress={(e) => {
          // A phone gives the tap's place in the box (locationX); the web build gives the click's (offsetX).
          const ne = e.nativeEvent as unknown as { locationX?: number; locationY?: number; offsetX?: number; offsetY?: number };
          const x = Number.isFinite(ne.locationX) ? ne.locationX : ne.offsetX;
          const y = Number.isFinite(ne.locationY) ? ne.locationY : ne.offsetY;
          if (Number.isFinite(x) && Number.isFinite(y)) tap(x as number, y as number);
        }}
        style={[styles.pointerBox, { aspectRatio: w / h }]}>
        {uri ? <Image source={{ uri }} style={StyleSheet.absoluteFill} contentFit="contain" pointerEvents="none" /> : <Text style={styles.help}>Drawn picture</Text>}
        {pointers.map((pointer, i) => (
          <Pressable key={i} accessibilityRole="button" accessibilityLabel={`Pointer ${numbers[i]}`} disabled={readOnly}
            onPress={() => setPicked(picked === i ? null : i)}
            style={[styles.dot, picked === i && styles.dotPicked, { left: `${pointer?.x ?? 50}%`, top: `${pointer?.y ?? 50}%` }]}>
            <Text style={styles.dotText}>{numbers[i]}</Text>
          </Pressable>
        ))}
      </Pressable>
      {picked !== null ? <Button title="Done moving" size="sm" variant="outline" onPress={() => setPicked(null)} /> : null}
      {pointers.map((pointer, i) => (
        <View key={i} style={styles.card}>
          <View style={styles.row}>
            <Text style={styles.key}>{numbers[i]}</Text>
            <TextInput style={[styles.box, styles.flex]} value={pointer?.answer ?? ''} editable={!readOnly} maxLength={40}
              accessibilityLabel={`Label ${numbers[i]}`} placeholder="Answer (for the key)"
              onChangeText={(t) => onChange(setPointer(part, i, { answer: t }))} />
            {!readOnly ? <Small label={`Remove pointer ${numbers[i]}`} text="✕" danger onPress={() => { setPicked(null); onChange(removePointer(part, i)); }} /> : null}
          </View>
          <Select label={`Box side of pointer ${numbers[i]}`} value={pointer?.side ?? 'left'} disabled={readOnly}
            options={[{ value: 'left', label: 'Box on the left' }, { value: 'right', label: 'Box on the right' }]}
            onChange={(v) => onChange(setPointer(part, i, { side: String(v) }))} />
        </View>
      ))}
    </View>
  );
}

/** What the answer key will show for a column sum or long division: the worked answer unless one is typed. */
export function WorkedAnswer({ part }: { part: Part }) {
  const worked = part.kind === 'column_sum' ? workedSum(part) : workedDivision(part);
  if (!worked) return null;
  const typed = String(part.answer ?? '').trim();
  return (
    <Text style={styles.help}>
      Worked out: {worked}. {typed && typed !== worked ? `The answer key shows your answer (${typed}).` : 'The answer key shows this unless you type another answer.'}
    </Text>
  );
}

// ---------------------------------------------------------------- columns to match

const entryLabel = (entry: Part | undefined, index: number) => (entry?.kind === 'picture' ? `Picture ${index + 1}` : plain(entry?.text) || `Entry ${index + 1}`);

export function ColumnsEditor({ part, onChange, readOnly, direction }: { part: Part; onChange: (p: Part) => void; readOnly: boolean; direction: Dir }) {
  const columns: Part[][] = part.columns ?? [];
  const count = part.count === 3 ? 3 : 2;
  const used = allIds([part]);
  const setColumn = (c: number, list: Part[]) => onChange({ ...part, columns: columns.map((col, i) => (i === c ? list : col)) });
  const removeEntry = (c: number, r: number) => onChange({
    ...part,
    columns: columns.map((col, i) => (i === c ? col.filter((_e, j) => j !== r) : col)),
    answer: (part.answer ?? []).filter((link: number[][]) => !link.some(([lc, lr]) => lc === c && lr === r))
      .map((link: number[][]) => link.map(([lc, lr]) => [lc, lc === c && lr > r ? lr - 1 : lr])),
  });
  const headings: string[] = part.headings ?? [];
  const box: string[] = part.box ?? [];
  return (
    <View style={styles.gap}>
      <Select label="Columns" value={count} disabled={readOnly} options={[{ value: 2, label: '2' }, { value: 3, label: '3' }]}
        onChange={(v) => onChange(setColumnCount(part, Number(v)))} />
      {Array.from({ length: count }, (_x, c) => (
        <View key={c} style={styles.card}>
          <Text style={styles.label}>Column {c + 1}</Text>
          <TextInput style={styles.box} placeholder={`Heading ${c + 1} (optional)`} value={headings[c] ?? ''} editable={!readOnly} accessibilityLabel={`Heading of column ${c + 1}`}
            onChangeText={(t) => {
              const next = Array.from({ length: count }, (_y, i) => (i === c ? t : headings[i] ?? ''));
              onChange({ ...part, headings: next.some((h) => h.trim()) ? next : undefined });
            }} />
          <Select label="Box around entries" value={box[c] ?? 'none'} disabled={readOnly}
            options={[{ value: 'none', label: 'No box' }, { value: 'solid', label: 'Solid box' }, { value: 'dashed', label: 'Dashed box' }]}
            onChange={(v) => onChange({ ...part, box: Array.from({ length: count }, (_y, i) => (i === c ? String(v) : box[i] ?? 'none')) })} />
          {(columns[c] ?? []).map((entry, r) => (
            <View key={entry.id ?? r} style={styles.row}>
              <View style={styles.flex}>
                {entry.kind === 'picture' ? (
                  <FieldInput field={{ name: 'picture', label: `Picture ${r + 1}`, kind: 'picture' }} value={entry.picture} readOnly={readOnly} direction={direction} depth={1}
                    onChange={(v) => setColumn(c, columns[c].map((e, i) => (i === r ? { ...e, picture: v } : e)))} />
                ) : (
                  <TextInput style={styles.box} value={plain(entry.text)} editable={!readOnly} accessibilityLabel={`Column ${c + 1}, entry ${r + 1}`}
                    onChangeText={(t) => setColumn(c, columns[c].map((e, i) => (i === r ? { ...e, text: t } : e)))} />
                )}
              </View>
              {!readOnly ? <Small label={`Remove entry ${r + 1} of column ${c + 1}`} text="✕" danger onPress={() => removeEntry(c, r)} /> : null}
            </View>
          ))}
          {!readOnly ? (
            <View style={styles.row}>
              <Button title="+ Text" size="sm" variant="outline" onPress={() => setColumn(c, [...(columns[c] ?? []), { id: freshId(used), kind: 'text', text: '' }])} />
              <Button title="+ Picture" size="sm" variant="outline" onPress={() => setColumn(c, [...(columns[c] ?? []), { id: freshId(used), kind: 'picture', size: 'm' }])} />
            </View>
          ) : null}
        </View>
      ))}
      {(columns[0]?.length ?? 0) > 0 && (columns[1]?.length ?? 0) > 0 ? (
        <View style={styles.gap}>
          <Text style={styles.label}>Correct matches (for the answer key)</Text>
          {columns[0].map((entry, r) => (
            <Select key={entry.id ?? r} label={entryLabel(entry, r)} value={matchOf(part, r) ?? -1} disabled={readOnly}
              options={[{ value: -1, label: '—' }, ...columns[1].map((target, t) => ({ value: t, label: entryLabel(target, t) }))]}
              onChange={(v) => onChange(setMatch(part, r, Number(v) < 0 ? null : Number(v)))} />
          ))}
        </View>
      ) : null}
    </View>
  );
}

// ---------------------------------------------------------------- tables

/** One cell's text and answer, in a sheet of its own (user decision, Phase 3). */
function CellSheet({ cell, row, col, onSave, onClose, readOnly, used }: {
  cell: { parts?: Part[]; answer?: string } | null; row: number; col: number; readOnly: boolean; used: Set<string>;
  onSave: (cell: { parts: Part[]; answer?: string }) => void; onClose: () => void;
}) {
  const parts = cell?.parts ?? [];
  const simple = parts.length === 0 || (parts.length === 1 && parts[0].kind === 'text');
  const [text, setText] = useState(plain(parts[0]?.text));
  const [answer, setAnswer] = useState(cell?.answer ?? '');
  const save = () => {
    let nextParts = parts;
    if (simple) nextParts = text.trim() ? [{ ...(parts[0] ?? { id: freshId(used), kind: 'text' }), text }] : [];
    onSave({ parts: nextParts, ...(nextParts.length === 0 && answer.trim() ? { answer } : {}) });
    onClose();
  };
  return (
    <BottomSheet visible onClose={onClose} title={`Row ${row + 1}, column ${col + 1}`}>
      <View style={styles.sheet}>
        {simple ? (
          <>
            <Text style={styles.label}>What the cell says</Text>
            <TextInput style={styles.box} value={text} onChangeText={setText} editable={!readOnly} placeholder="Leave empty for a space to write in" accessibilityLabel="Cell text" />
            {!text.trim() ? (
              <>
                <Text style={styles.label}>Answer (for the key)</Text>
                <TextInput style={styles.box} value={answer} onChangeText={setAnswer} editable={!readOnly} accessibilityLabel="Cell answer" />
              </>
            ) : null}
          </>
        ) : <Text style={styles.help}>This cell holds {parts.length} parts: edit them from the parts list.</Text>}
        {!readOnly ? <Button title="Done" onPress={save} /> : null}
      </View>
    </BottomSheet>
  );
}

export function TableEditor({ part, onChange, readOnly }: { part: Part; onChange: (p: Part) => void; readOnly: boolean }) {
  const cells: Array<Array<{ parts?: Part[]; answer?: string }>> = part.cells ?? [];
  const cols = part.cols ?? 1;
  const [open, setOpen] = useState<{ r: number; c: number } | null>(null);
  const widths: number[] | null = Array.isArray(part.widths) && part.widths.length === cols ? part.widths : null;
  const setCell = (r: number, c: number, cell: { parts: Part[]; answer?: string }) =>
    onChange({ ...part, cells: cells.map((row, i) => (i === r ? row.map((x, j) => (j === c ? cell : x)) : row)) });
  return (
    <View style={styles.gap}>
      {!readOnly ? (
        <View style={styles.row}>
          <Button title="Add row" size="sm" variant="outline" onPress={() => onChange(tableAddRow(part))} />
          <Button title="Remove last row" size="sm" variant="outline" disabled={cells.length <= 1} onPress={() => onChange(tableRemoveRow(part, cells.length - 1))} />
          <Button title="Add column" size="sm" variant="outline" disabled={cols >= 12} onPress={() => onChange(tableAddColumn(part))} />
          <Button title="Remove last column" size="sm" variant="outline" disabled={cols <= 1} onPress={() => onChange(tableRemoveColumn(part, cols - 1))} />
        </View>
      ) : null}
      <Text style={styles.help}>Tap a cell to type in it. An empty cell is a space to write in.</Text>
      <ScrollView horizontal>
        <View>
          <View style={styles.tableRow}>
            {Array.from({ length: cols }, (_x, c) => (
              <TextInput key={c} style={[styles.widthBox]} keyboardType="number-pad" editable={!readOnly} placeholder="auto %"
                accessibilityLabel={`Width of column ${c + 1}`} value={widths ? String(widths[c]) : ''}
                onChangeText={(t) => {
                  const next = widths ? [...widths] : Array.from({ length: cols }, () => Math.round(100 / cols));
                  next[c] = Math.max(5, Math.min(100, Number(t) || 5));
                  onChange({ ...part, widths: next });
                }} />
            ))}
          </View>
          {cells.map((row, r) => (
            <View key={r} style={styles.tableRow}>
              {row.map((cell, c) => {
                const parts = cell?.parts ?? [];
                const shown = parts.length === 1 && parts[0].kind === 'text' ? plain(parts[0].text) : parts.length ? `${parts.length} parts` : '';
                return (
                  <TouchableOpacity key={c} style={styles.cell} disabled={readOnly} onPress={() => setOpen({ r, c })}
                    accessibilityRole="button" accessibilityLabel={`Row ${r + 1}, column ${c + 1}${shown ? `: ${shown}` : ', empty'}`}>
                    <Text style={shown ? styles.cellText : styles.cellEmpty} numberOfLines={2}>{shown || '(write)'}</Text>
                    {!parts.length && cell?.answer ? <Text style={styles.cellAnswer} numberOfLines={1}>{cell.answer}</Text> : null}
                  </TouchableOpacity>
                );
              })}
            </View>
          ))}
        </View>
      </ScrollView>
      {open ? (
        <CellSheet cell={cells[open.r]?.[open.c] ?? null} row={open.r} col={open.c} readOnly={readOnly} used={allIds([part])}
          onSave={(cell) => setCell(open.r, open.c, cell)} onClose={() => setOpen(null)} />
      ) : null}
    </View>
  );
}

// ---------------------------------------------------------------- cards and writing grids

export function CardSections({ part, onChange, readOnly }: { part: Part; onChange: (p: Part) => void; readOnly: boolean }) {
  const sections: Part[][] = part.sections ?? [];
  return (
    <View style={styles.gap}>
      <Text style={styles.help}>{sections.length} section{sections.length === 1 ? '' : 's'}; their parts are in the parts list.</Text>
      {!readOnly ? (
        <View style={styles.row}>
          <Button title="Add section" size="sm" variant="outline" disabled={sections.length >= 3} onPress={() => onChange({ ...part, sections: [...sections, []] })} />
          <Button title="Remove last" size="sm" variant="outline" disabled={sections.length <= 1} onPress={() => onChange({ ...part, sections: sections.slice(0, -1) })} />
        </View>
      ) : null}
    </View>
  );
}

export function GridCellsEditor({ part, onChange, readOnly }: { part: Part; onChange: (p: Part) => void; readOnly: boolean }) {
  const rows = Math.min(30, part.rows ?? 4);
  const cols = Math.min(30, part.cols ?? 5);
  const set = (name: 'filled' | 'answers', key: string, value: string) => {
    const next = { ...(part[name] ?? {}) };
    if (value === '') delete next[key];
    else next[key] = value;
    onChange({ ...part, [name]: Object.keys(next).length ? next : undefined });
  };
  const grid = (name: 'filled' | 'answers', label: string) => (
    <View style={styles.gap}>
      <Text style={styles.labelSmall}>{label}</Text>
      <ScrollView horizontal>
        <View>
          {Array.from({ length: rows }, (_r, r) => (
            <View key={r} style={styles.tableRow}>
              {Array.from({ length: cols }, (_c, c) => {
                const key = `${r + 1},${c + 1}`;
                return (
                  <TextInput key={c} style={[styles.gridBox, name === 'answers' && styles.answerBox]} editable={!readOnly} value={String(part[name]?.[key] ?? '')}
                    accessibilityLabel={`${label}, row ${r + 1}, box ${c + 1}`} onChangeText={(t) => set(name, key, t)} />
                );
              })}
            </View>
          ))}
        </View>
      </ScrollView>
    </View>
  );
  return (
    <View style={styles.gap}>
      {grid('filled', 'Printed in the boxes')}
      {grid('answers', 'Answers (for the key)')}
    </View>
  );
}

// ---------------------------------------------------------------- helpers carried over from the old forms (Phase 4)

/** "1 to N, leave every k-th empty" for a row of shapes (the old Missing numbers counting helper). */
export function CountingHelper({ part, onChange, readOnly }: { part: Part; onChange: (p: Part) => void; readOnly: boolean }) {
  const [count, setCount] = useState(String((part.children ?? []).length || 10));
  const [gap, setGap] = useState('2');
  if (readOnly) return null;
  return (
    <View style={styles.card}>
      <Text style={styles.label}>Counting</Text>
      <View style={styles.row}>
        <Text style={styles.help}>1 to</Text>
        <TextInput style={[styles.box, styles.num]} keyboardType="number-pad" value={count} onChangeText={setCount} accessibilityLabel="Count up to" />
        <Text style={styles.help}>leave every</Text>
        <TextInput style={[styles.box, styles.num]} keyboardType="number-pad" value={gap} onChangeText={setGap} accessibilityLabel="Leave every how many empty" />
        <Text style={styles.help}>th empty</Text>
      </View>
      <Button title="Fill the row" size="sm" variant="outline" onPress={() => onChange(countingShapes(part, count, gap, allIds([part])))} />
      <Text style={styles.help}>0 or 1 leaves none empty. An empty shape gets its number as its answer, for the key.</Text>
    </View>
  );
}

const NAMES_WORDS: Record<string, { title: string; example: string; help: string }> = {
  list: { title: 'Add parts by picture name', example: 'apple, mango 4, star', help: 'One part per picture; a number after a name is how many are drawn. Empty parts are replaced.' },
  row: { title: 'Add pictures by name', example: 'apple, mango, star', help: 'One picture per name. Empty places are filled first.' },
  mark_items: { title: 'Add pictures by name', example: 'apple, mango, star', help: 'One item per picture. Empty items are replaced.' },
};

/** Type picture names instead of opening the picker once per picture: numbered parts, a row of pictures or items to
 * mark (web: PartFields.jsx). ``usedIds``: the part ids of the whole question. */
export function PictureNamesHelper({ part, onChange, readOnly, usedIds }: { part: Part; onChange: (p: Part) => void; readOnly: boolean; usedIds?: Set<string> }) {
  const { catalog } = usePictureLookups();
  const [text, setText] = useState('');
  const [unknown, setUnknown] = useState<string[]>([]);
  const [left, setLeft] = useState(0);
  if (readOnly || !canNamePictures(part)) return null;
  const words = NAMES_WORDS[part.kind];
  const apply = () => {
    const { found, unknown: missing } = picturesFromNames(text, catalog);
    setUnknown(missing);
    const next = partWithPictures(part, found, usedIds);
    setLeft(next.left);
    if (found.length) { onChange(next.part); setText(''); }
  };
  return (
    <View style={styles.card}>
      <Text style={styles.label}>{words.title}</Text>
      <TextInput style={styles.box} value={text} onChangeText={setText} placeholder={words.example} accessibilityLabel="Picture names" onSubmitEditing={apply} />
      <Button title="Add" size="sm" variant="outline" disabled={!text.trim()} onPress={apply} />
      <Text style={styles.help}>{words.help}</Text>
      {unknown.length ? <Text style={styles.warn}>Not in the picture library: {unknown.join(', ')}</Text> : null}
      {left > 0 ? <Text style={styles.warn}>{left} not added: at most {MAX_ENTRIES} items.</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  pointerBox: { width: '100%', maxWidth: 360, borderWidth: 1, borderColor: Colors.border, borderRadius: 6, backgroundColor: '#ffffff', justifyContent: 'center', alignItems: 'center' },
  dot: { position: 'absolute', width: 28, height: 28, marginLeft: -14, marginTop: -14, borderRadius: 14, backgroundColor: Colors.primary, alignItems: 'center', justifyContent: 'center' },
  dotPicked: { backgroundColor: Colors.warning, borderWidth: 2, borderColor: '#ffffff' },
  dotText: { color: '#ffffff', fontSize: FontSize.xs, fontWeight: '700' },
  gap: { gap: Spacing.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: Spacing.xs, flexWrap: 'wrap' },
  flex: { flex: 1 },
  label: { fontSize: FontSize.sm, fontWeight: '600', color: Colors.text },
  labelSmall: { fontSize: FontSize.xs, fontWeight: '600', color: Colors.textSecondary },
  help: { fontSize: FontSize.xs, color: Colors.textSecondary },
  key: { width: 18, fontSize: FontSize.xs, fontWeight: '700', color: Colors.textSecondary },
  box: { borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.sm, paddingHorizontal: Spacing.sm, paddingVertical: 8, fontSize: FontSize.md, color: Colors.text, backgroundColor: Colors.surface, minHeight: 44 },
  card: { borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.sm, padding: Spacing.sm, gap: Spacing.xs, backgroundColor: Colors.surfaceSecondary },
  small: { minWidth: 36, minHeight: 44, alignItems: 'center', justifyContent: 'center' },
  smallText: { fontSize: FontSize.md, color: Colors.textSecondary },
  danger: { color: Colors.error },
  off: { opacity: 0.3 },
  tableRow: { flexDirection: 'row' },
  cell: { width: 120, minHeight: 52, borderWidth: 1, borderColor: Colors.border, padding: 6, justifyContent: 'center', backgroundColor: Colors.surface },
  cellText: { fontSize: FontSize.sm, color: Colors.text },
  cellEmpty: { fontSize: FontSize.xs, color: Colors.textTertiary },
  cellAnswer: { fontSize: FontSize.xxs, color: Colors.success },
  widthBox: { width: 120, borderWidth: 1, borderColor: Colors.border, paddingHorizontal: 6, paddingVertical: 4, fontSize: FontSize.xs, color: Colors.text, textAlign: 'center' },
  gridBox: { width: 52, height: 40, borderWidth: 1, borderColor: Colors.border, textAlign: 'center', fontSize: FontSize.sm, color: Colors.text, backgroundColor: Colors.surface },
  answerBox: { backgroundColor: Colors.successLight ?? Colors.surface },
  sheet: { paddingHorizontal: Spacing.lg, paddingBottom: Spacing.lg, gap: Spacing.sm },
  num: { width: 64 },
  warn: { fontSize: FontSize.xs, color: Colors.warning ?? Colors.error },
});
