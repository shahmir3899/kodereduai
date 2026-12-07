import React from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';
import BottomSheet from '../../ui/BottomSheet';
import Button from '../../ui/Button';
import { FieldInput } from './BlockForm';
import { CardSections, ColumnsEditor, CountingHelper, EntriesEditor, GridCellsEditor, ListItemsEditor, OptionsEditor, PictureNamesHelper, PointerEditor, TableEditor, WorkedAnswer } from './PartFields';
import { canNamePictures, isShapeRow, isSumRow, kindSpec, PUZZLE_KINDS, shufflePuzzle, type Part, type PartKinds } from '../../../services/shared/partsDocument';
import { Colors, FontSize, Spacing } from '../../../constants/colors';

// One part's settings, in a tall sheet opened from the parts list (user decision, Phase 3), with the same fields and
// editors as the web's PartsEditor.jsx settings panel.

type Dir = 'ltr' | 'rtl';
// Fields with their own editor (PartFields.tsx) or set by its buttons.
const OWN_FIELDS: Record<string, string[]> = {
  list: ['template', 'items'], row: ['children'], frame: ['children'], card: ['sections'],
  columns: ['columns', 'answer', 'count', 'headings', 'box'], table: ['cells', 'rows', 'cols', 'widths'],
  options: ['options', 'answer'], writing: ['filled', 'answers'], compare: ['scales'],
  mark_items: ['entries', 'answer'], ordering: ['entries', 'answer'], sort_groups: ['entries', 'answer'],
  label_picture: ['pointers'], word_search: ['seed'], crossword: ['seed'],
};
const WRITING_FIELDS: Record<string, string[]> = {
  lines: ['style', 'lines', 'answer'], dotted_lines: ['style', 'lines', 'answer'],
  band: ['style', 'rows', 'cols', 'band', 'colour'], grid: ['style', 'rows', 'cols'],
};
const COMMON = ['align', 'width', 'optional'];

/** One sum of a row (number bond, column sum, long division), filled in without opening it (web: PartsEditor.jsx). */
function SumFields({ child, number, partKinds, onChange, readOnly, direction }: {
  child: Part; number: number; partKinds: PartKinds; onChange: (next: Part) => void; readOnly: boolean; direction: Dir;
}) {
  const spec = kindSpec(partKinds, child.kind);
  return (
    <View style={styles.sum}>
      <Text style={styles.sumTitle}>{spec?.label ?? child.kind} {number}</Text>
      {(spec?.fields ?? []).filter((f) => !COMMON.includes(f.name)).map((field) => (
        <FieldInput key={field.name} field={field} value={child[field.name]} readOnly={readOnly} direction={direction} depth={1}
          onChange={(v) => {
            const next: Part = { ...child };
            if (v === undefined || v === '') delete next[field.name];
            else next[field.name] = v;
            onChange(next);
          }} />
      ))}
      {['column_sum', 'long_division'].includes(child.kind) ? <WorkedAnswer part={child} /> : null}
    </View>
  );
}

export default function PartSettingsSheet({ part, partKinds, inDesign, onChange, onClose, readOnly, direction, usedIds }: {
  usedIds?: Set<string>;
  part: Part | null; partKinds: PartKinds; inDesign: boolean; readOnly: boolean; direction: Dir;
  onChange: (next: Part) => void; onClose: () => void;
}) {
  const spec = kindSpec(partKinds, part?.kind);
  if (!part || !spec) return null;
  const own = OWN_FIELDS[part.kind] ?? [];
  const writingOnly = part.kind === 'writing' ? WRITING_FIELDS[part.style ?? 'lines'] : null;
  const fields = spec.fields.filter((f) => !own.includes(f.name) && !COMMON.includes(f.name)
    && !(inDesign && f.content) && !(writingOnly && !writingOnly.includes(f.name)));
  const commons = spec.fields.filter((f) => COMMON.includes(f.name));
  const set = (name: string, value: unknown) => {
    const next: Part = { ...part };
    if (value === undefined || value === '') delete next[name];
    else next[name] = value;
    onChange(next);
  };
  return (
    <BottomSheet visible onClose={onClose} title={`${spec.label}${part.id ? ` (${part.id})` : ''}`}>
      <ScrollView style={styles.scroll} contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
        <Text style={styles.help}>{spec.hint}</Text>
        {inDesign && spec.fields.some((f) => f.content) ? (
          <Text style={styles.note}>This part is in the design of the numbered parts: what it says is filled in for each part under “Numbered parts”.</Text>
        ) : null}
        {canNamePictures(part) && part.kind !== 'list' && !inDesign ? (
          <PictureNamesHelper part={part} onChange={onChange} readOnly={readOnly} usedIds={usedIds} />
        ) : null}
        {isSumRow(part) && !inDesign ? (part.children as Part[]).map((child, index) => (
          <SumFields key={child.id ?? index} child={child} number={index + 1} partKinds={partKinds} readOnly={readOnly} direction={direction}
            onChange={(next) => onChange({ ...part, children: (part.children as Part[]).map((c, i) => (i === index ? next : c)) })} />
        )) : null}
        {fields.map((field) => (
          <FieldInput key={field.name} field={field} value={part[field.name]} readOnly={readOnly} direction={direction} onChange={(v) => set(field.name, v)} />
        ))}
        {part.kind === 'list' ? <PictureNamesHelper part={part} onChange={onChange} readOnly={readOnly} /> : null}
        {isShapeRow(part) ? <CountingHelper part={part} onChange={onChange} readOnly={readOnly} /> : null}
        {part.kind === 'list' ? <ListItemsEditor part={part} partKinds={partKinds} onChange={onChange} readOnly={readOnly} direction={direction} /> : null}
        {part.kind === 'options' && !inDesign ? (
          <OptionsEditor value={{ options: part.options, answer: part.answer }} readOnly={readOnly} onChange={(next) => onChange({ ...part, options: next.options, answer: next.answer.length ? next.answer : undefined })} />
        ) : null}
        {['mark_items', 'ordering', 'sort_groups'].includes(part.kind) && !inDesign ? (
          <EntriesEditor part={part} onChange={onChange} readOnly={readOnly} direction={direction} />
        ) : null}
        {part.kind === 'label_picture' && !inDesign ? <PointerEditor part={part} onChange={onChange} readOnly={readOnly} /> : null}
        {['column_sum', 'long_division'].includes(part.kind) && !inDesign ? <WorkedAnswer part={part} /> : null}
        {PUZZLE_KINDS.includes(part.kind) && !inDesign && !readOnly ? (
          <View style={styles.shuffle}>
            <Button title="Shuffle" size="sm" variant="outline" onPress={() => onChange(shufflePuzzle(part))} />
            <Text style={styles.help}>The app places the words; Shuffle tries a new arrangement.</Text>
          </View>
        ) : null}
        {part.kind === 'columns' ? <ColumnsEditor part={part} onChange={onChange} readOnly={readOnly} direction={direction} /> : null}
        {part.kind === 'table' ? <TableEditor part={part} onChange={onChange} readOnly={readOnly} /> : null}
        {part.kind === 'card' ? <CardSections part={part} onChange={onChange} readOnly={readOnly} /> : null}
        {part.kind === 'writing' && part.style === 'grid' && !inDesign ? <GridCellsEditor part={part} onChange={onChange} readOnly={readOnly} /> : null}
        {commons.length ? <Text style={styles.subhead}>Place and size</Text> : null}
        {commons.map((field) => (
          <FieldInput key={field.name} field={field} value={part[field.name]} readOnly={readOnly} direction={direction} depth={1} onChange={(v) => set(field.name, v)} />
        ))}
        <Button title="Done" onPress={onClose} />
      </ScrollView>
    </BottomSheet>
  );
}

const styles = StyleSheet.create({
  sum: { borderWidth: 1, borderColor: Colors.border, borderRadius: 6, padding: Spacing.sm, gap: Spacing.xs },
  sumTitle: { fontSize: FontSize.sm, fontWeight: '700', color: Colors.text },
  shuffle: { gap: Spacing.xs },
  scroll: { maxHeight: 560 },
  body: { paddingHorizontal: Spacing.lg, paddingBottom: Spacing.xl, gap: Spacing.sm },
  help: { fontSize: FontSize.xs, color: Colors.textSecondary },
  note: { fontSize: FontSize.xs, color: Colors.primary, backgroundColor: Colors.infoLight, padding: Spacing.sm, borderRadius: 6 },
  subhead: { fontSize: FontSize.sm, fontWeight: '700', color: Colors.textSecondary, marginTop: Spacing.sm },
});
