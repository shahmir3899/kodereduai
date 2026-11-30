import React, { useMemo, useState } from 'react';
import { ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import BottomSheet from '../../ui/BottomSheet';
import SearchBar from '../../ui/SearchBar';
import { canPlace, type PartKinds, type PartPath } from '../../../services/shared/partsDocument';
import { Colors, FontSize, Spacing, BorderRadius } from '../../../constants/colors';

/** "Add part": every part kind, grouped and searchable, as the web's PartPicker.jsx. */
export default function PartPickerSheet({ visible, onClose, partKinds, listPath, where, onPick }: {
  visible: boolean; onClose: () => void; partKinds: PartKinds; listPath: PartPath; where: string; onPick: (kind: string) => void;
}) {
  const [search, setSearch] = useState('');
  const groups = useMemo(() => {
    const words = search.trim().toLowerCase();
    return (partKinds.groups ?? []).map((group) => ({
      ...group,
      kinds: (partKinds.kinds ?? []).filter((spec) => spec.group === group.id && (!words || `${spec.label} ${spec.hint}`.toLowerCase().includes(words))),
    })).filter((group) => group.kinds.length > 0);
  }, [partKinds, search]);
  const close = () => { setSearch(''); onClose(); };
  return (
    <BottomSheet visible={visible} onClose={close} title="Add a part">
      <View style={styles.body}>
        <Text style={styles.sub}>The new part goes {where}.</Text>
        <SearchBar value={search} onChangeText={setSearch} placeholder="Search: table, options, picture…" />
        <ScrollView style={styles.list} keyboardShouldPersistTaps="handled">
          {groups.length === 0 ? <Text style={styles.sub}>No part matches “{search}”.</Text> : null}
          {groups.map((group) => (
            <View key={group.id} style={styles.section}>
              <Text style={styles.label} accessibilityRole="header">{group.label}</Text>
              {group.kinds.map((spec) => {
                const allowed = canPlace(spec.kind, listPath);
                return (
                  <TouchableOpacity key={spec.kind} disabled={!allowed} style={[styles.card, !allowed && styles.off]}
                    accessibilityRole="button" accessibilityLabel={`Add ${spec.label}`} accessibilityState={{ disabled: !allowed }}
                    onPress={() => { onPick(spec.kind); close(); }}>
                    <Text style={styles.title}>{spec.label}</Text>
                    <Text style={styles.sub}>{allowed ? spec.hint : 'Parts can sit inside each other at most three deep.'}</Text>
                  </TouchableOpacity>
                );
              })}
            </View>
          ))}
        </ScrollView>
      </View>
    </BottomSheet>
  );
}

const styles = StyleSheet.create({
  body: { paddingHorizontal: Spacing.lg, paddingBottom: Spacing.lg, gap: Spacing.sm },
  list: { maxHeight: 480 },
  section: { gap: Spacing.xs, marginBottom: Spacing.md },
  label: { fontSize: FontSize.sm, fontWeight: '700', color: Colors.text },
  title: { fontSize: FontSize.md, color: Colors.text },
  sub: { fontSize: FontSize.sm, color: Colors.textSecondary },
  card: { borderWidth: 1, borderColor: Colors.border, borderRadius: BorderRadius.sm, backgroundColor: Colors.surface, padding: Spacing.sm, minHeight: 44, gap: 2 },
  off: { opacity: 0.4 },
});
