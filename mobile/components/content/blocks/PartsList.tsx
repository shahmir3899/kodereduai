import React from 'react';
import { StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { outline, partSummary, type Part, type PartKinds, type PartPath } from '../../../services/shared/partsDocument';
import { Colors, FontSize, Spacing, BorderRadius } from '../../../constants/colors';

const samePath = (a: PartPath | null, b: PartPath) => !!a && a.length === b.length && a.every((step, i) => step === b[i]);
const parentKey = (path: PartPath) => path.slice(0, -1).join('.');

/**
 * A parts question as an indented list (the web's PartsOutline.jsx). Tapping a row opens that part's settings;
 * ↑ ↓ move it within its list (no drag on the phone: user decision, Phase 3), ⧉ copies it, ✕ deletes it.
 */
export default function PartsList({ parts, partKinds, selectedPath, onOpen, onMove, onDuplicate, onRemove, readOnly }: {
  parts: Part[]; partKinds: PartKinds; selectedPath: PartPath | null; readOnly: boolean;
  onOpen: (path: PartPath) => void; onMove: (path: PartPath, delta: number) => void;
  onDuplicate: (path: PartPath) => void; onRemove: (path: PartPath) => void;
}) {
  const rows = outline(parts);
  if (!rows.length) return <Text style={styles.empty}>No parts yet. Tap “Add part” to start.</Text>;
  const siblings = (path: PartPath) => rows.filter((row) => parentKey(row.path) === parentKey(path)).length;
  return (
    <View style={styles.list} accessibilityLabel="Parts of this question">
      {rows.map(({ part, path, depth }) => {
        const index = Number(path[path.length - 1]);
        const label = partSummary(part, partKinds);
        const selected = samePath(selectedPath, path);
        return (
          <View key={path.join('.')} style={[styles.row, selected && styles.rowOn]}>
            <TouchableOpacity style={[styles.name, { paddingLeft: Spacing.sm + depth * 16 }]} onPress={() => onOpen(path)}
              accessibilityRole="button" accessibilityLabel={`Edit ${label}`}>
              <Text style={[styles.text, selected && styles.textOn]} numberOfLines={1}>{depth > 0 ? '↳ ' : ''}{label}</Text>
            </TouchableOpacity>
            {!readOnly ? (
              <View style={styles.actions}>
                <Icon label={`Move ${label} up`} text="↑" disabled={index === 0} onPress={() => onMove(path, -1)} />
                <Icon label={`Move ${label} down`} text="↓" disabled={index >= siblings(path) - 1} onPress={() => onMove(path, 1)} />
                <Icon label={`Copy ${label}`} text="⧉" onPress={() => onDuplicate(path)} />
                <Icon label={`Delete ${label}`} text="✕" danger onPress={() => onRemove(path)} />
              </View>
            ) : null}
          </View>
        );
      })}
    </View>
  );
}

function Icon({ label, text, onPress, disabled, danger }: { label: string; text: string; onPress: () => void; disabled?: boolean; danger?: boolean }) {
  return (
    <TouchableOpacity accessibilityRole="button" accessibilityLabel={label} disabled={disabled} onPress={onPress} style={[styles.icon, disabled && styles.off]}>
      <Text style={[styles.iconText, danger && styles.danger]}>{text}</Text>
    </TouchableOpacity>
  );
}

const styles = StyleSheet.create({
  list: { borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.sm, backgroundColor: Colors.surface },
  row: { flexDirection: 'row', alignItems: 'center', borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: Colors.border },
  rowOn: { backgroundColor: Colors.infoLight },
  name: { flex: 1, minHeight: 44, justifyContent: 'center' },
  text: { fontSize: FontSize.sm, color: Colors.text },
  textOn: { fontWeight: '700', color: Colors.primary },
  actions: { flexDirection: 'row' },
  icon: { minWidth: 36, minHeight: 44, alignItems: 'center', justifyContent: 'center' },
  iconText: { fontSize: FontSize.md, color: Colors.textSecondary },
  danger: { color: Colors.error },
  off: { opacity: 0.3 },
  empty: { fontSize: FontSize.sm, color: Colors.textSecondary, borderWidth: 1, borderStyle: 'dashed', borderColor: Colors.border, borderRadius: BorderRadius.sm, padding: Spacing.md, textAlign: 'center' },
});
