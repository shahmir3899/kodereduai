import React, { useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import Button from '../../ui/Button';
import Input from '../../ui/Input';
import { FieldInput } from './BlockForm';
import PartsList from './PartsList';
import PartPickerSheet from './PartPickerSheet';
import PartSettingsSheet from './PartSettingsSheet';
import { withMarks, type Block } from '../../../services/shared/blockDocument';
import {
  allIds, duplicatePart, getAt, insertPart, movePart, newPart, removePart, updateAt, type Part, type PartKinds, type PartPath,
} from '../../../services/shared/partsDocument';
import { addTarget } from '../../../services/partsForm';
import { Colors, FontSize, Spacing } from '../../../constants/colors';

// The docked form for a question made of parts (docs/QUESTION_PARTS_PHASE3.md), the phone's version of the web's
// PartsEditor.jsx: heading, marks, the parts list, "Add part" and "Save this design for the school". A part's own
// settings open in a sheet, so this form stays short under the preview.

type Dir = 'ltr' | 'rtl';
export default function PartsForm({ block, partKinds, onChange, readOnly, problems, direction, optionalMarks = false, onSaveDesign }: {
  block: Block; partKinds: PartKinds; onChange: (b: Block) => void; readOnly: boolean; problems: string[]; direction: Dir;
  optionalMarks?: boolean; onSaveDesign?: () => void;
}) {
  const parts: Part[] = block.data?.parts ?? [];
  const [selectedPath, setSelectedPath] = useState<PartPath | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const selected: Part | null = selectedPath ? getAt(block.data ?? {}, selectedPath) ?? null : null;
  const design = partKinds.designs?.find((d) => d.id === block.design);
  const target = addTarget(block, selectedPath, partKinds);

  const add = (kind: string) => {
    const part = newPart(partKinds, kind, allIds(parts));
    onChange(insertPart(block, target.listPath, target.index, part));
    setSelectedPath([...target.listPath, target.index]);
    setSettingsOpen(true);
  };

  return (
    <View style={styles.gap}>
      <Text style={styles.kind}>{design ? `${design.label} (made of parts)` : 'Your own design'}</Text>
      {problems.length > 0 ? (
        <View style={styles.problems} accessibilityRole="alert">
          {problems.map((p) => <Text key={p} style={styles.problemText}>• {p}</Text>)}
        </View>
      ) : null}
      <Input label="Question heading" value={block.title ?? ''} editable={!readOnly} onChangeText={(t) => onChange({ ...block, title: t })} />
      <FieldInput field={{ name: 'marks', label: 'Marks', kind: 'number', min: 0, optional: optionalMarks }} value={block.marks} readOnly={readOnly} direction={direction}
        onChange={(v) => onChange(withMarks(block, v ?? '', optionalMarks))} />
      <View style={styles.head}>
        <Text style={styles.label}>Parts</Text>
        {!readOnly ? <Button title="Add part" size="sm" onPress={() => setPickerOpen(true)} /> : null}
      </View>
      {selectedPath && !readOnly ? <Text style={styles.help}>A new part goes {target.where}.</Text> : null}
      <PartsList parts={parts} partKinds={partKinds} selectedPath={selectedPath} readOnly={readOnly}
        onOpen={(path) => { setSelectedPath(path); setSettingsOpen(true); }}
        onMove={(path, delta) => {
          const next = movePart(block, path, delta);
          if (next !== block) { onChange(next); setSelectedPath([...path.slice(0, -1), Number(path[path.length - 1]) + delta]); }
        }}
        onDuplicate={(path) => onChange(duplicatePart(block, path))}
        onRemove={(path) => { onChange(removePart(block, path)); setSelectedPath(null); }} />
      {!readOnly && onSaveDesign && parts.length > 0 ? (
        <View style={styles.gap}>
          <Button title="Save this design for the school" size="sm" variant="outline" onPress={onSaveDesign} />
          <Text style={styles.help}>Saves the parts and their size, not what they say, so any teacher here can start from it.</Text>
        </View>
      ) : null}

      <PartPickerSheet visible={pickerOpen} onClose={() => setPickerOpen(false)} partKinds={partKinds}
        listPath={target.listPath} where={target.where} onPick={add} />
      {settingsOpen && selected && selectedPath ? (
        <PartSettingsSheet part={selected} partKinds={partKinds} inDesign={selectedPath.includes('template')} usedIds={allIds(parts)} readOnly={readOnly} direction={direction}
          onChange={(next) => onChange(updateAt(block, selectedPath, () => next))} onClose={() => setSettingsOpen(false)} />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  gap: { gap: Spacing.sm },
  head: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  kind: { fontSize: FontSize.xs, color: Colors.textSecondary, textTransform: 'uppercase', letterSpacing: 0.5 },
  label: { fontSize: FontSize.sm, fontWeight: '600', color: Colors.text },
  help: { fontSize: FontSize.xs, color: Colors.textSecondary },
  problems: { backgroundColor: Colors.errorLight, borderRadius: 6, padding: Spacing.sm, gap: 2 },
  problemText: { color: Colors.errorText ?? Colors.error, fontSize: FontSize.sm },
});
