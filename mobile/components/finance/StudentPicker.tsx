import React, { useMemo, useState } from 'react';
import { View, Text, TouchableOpacity, ScrollView, StyleSheet } from 'react-native';
import { useStudentsPaged } from '../../hooks/useStudents';
import { useDebouncedValue } from '../../hooks/useDebouncedValue';
import type { ClassOption } from '../../services/attendanceEntry';
import { sortByRoll } from '../../services/feeGeneration';
import SearchBar from '../ui/SearchBar';
import { Colors, FontSize, Spacing, BorderRadius } from '../../constants/colors';

interface StudentPickerProps {
  value: number | null;
  onChange: (id: number, name: string) => void;
  label?: string;
  // A class chosen above: list its students in roll order, the search box filtering them.
  // Without one it searches the whole school and shows the first few matches.
  classOption?: ClassOption | null;
  // Name of a student chosen before the picker opened (e.g. sent from Fee Collection).
  initialName?: string | null;
}

// Student chooser for forms: a school can have thousands of students, so a plain dropdown would be
// too long. Pick a class to see its students, or search the whole school.
export default function StudentPicker({ value, onChange, label = 'Student', classOption = null, initialName = null }: StudentPickerProps) {
  const [search, setSearch] = useState('');
  const [chosen, setChosen] = useState<string | null>(initialName);
  // Collapsed to the chosen student only when its name is known (a form editing an old record shows the search).
  const [open, setOpen] = useState(value === null || !initialName);
  const term = useDebouncedValue(search.trim(), 400);
  const query = useStudentsPaged(term, classOption);
  const inClass = !!classOption;
  const rows = useMemo(() => {
    const all = (query.data?.pages ?? []).flatMap((p) => p.results);
    return inClass ? sortByRoll(all) : all.slice(0, 6);
  }, [query.data, inClass]);

  // The form cleared the student (e.g. "Generate another"): open the list again.
  React.useEffect(() => {
    if (value === null) { setOpen(true); setChosen(null); }
  }, [value]);
  // A new class means a new list.
  React.useEffect(() => { if (value === null) setSearch(''); }, [classOption?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!open && value !== null) {
    return (
      <View>
        <Text style={styles.label}>{label}</Text>
        <View style={[styles.row, styles.selected, styles.chosenRow]}>
          <Text style={[styles.name, styles.flex]} numberOfLines={1}>{chosen ?? 'Chosen student'}</Text>
          <TouchableOpacity accessibilityRole="button" accessibilityLabel="Change student" hitSlop={10} onPress={() => setOpen(true)}>
            <Text style={styles.change}>Change</Text>
          </TouchableOpacity>
        </View>
      </View>
    );
  }

  const pick = (id: number, name: string) => {
    setChosen(name);
    setOpen(false);
    setSearch('');
    onChange(id, name);
  };

  const list = rows.map((s) => (
    <TouchableOpacity
      key={s.id} accessibilityRole="button" accessibilityState={{ selected: s.id === value }}
      style={[styles.row, s.id === value && styles.selected]}
      onPress={() => pick(s.id, s.name)}
    >
      <Text style={styles.name} numberOfLines={1}>{inClass && s.roll_number ? `${s.roll_number}. ${s.name}` : s.name}</Text>
      {!inClass ? <Text style={styles.sub} numberOfLines={1}>{[s.roll_number ? `Roll ${s.roll_number}` : '', s.class_name].filter(Boolean).join('  ·  ')}</Text> : null}
    </TouchableOpacity>
  ));

  return (
    <View>
      <Text style={styles.label}>{label}{chosen && value !== null ? `: ${chosen}` : ''}</Text>
      <SearchBar value={search} onChangeText={setSearch} placeholder={inClass ? 'Filter by name or roll number...' : 'Search by name or roll number...'} />
      {inClass ? (
        <ScrollView style={styles.classList} nestedScrollEnabled keyboardShouldPersistTaps="handled">
          {list}
          {query.hasNextPage ? (
            <TouchableOpacity accessibilityRole="button" onPress={() => query.fetchNextPage()} disabled={query.isFetchingNextPage} style={styles.more}>
              <Text style={styles.change}>{query.isFetchingNextPage ? 'Loading…' : 'Show more students'}</Text>
            </TouchableOpacity>
          ) : null}
        </ScrollView>
      ) : term.length > 0 || value === null ? list : null}
      {!query.isLoading && rows.length === 0 && (inClass || term.length > 0) ? (
        <Text style={styles.empty}>{term ? 'No student matches.' : 'No students in this class.'}</Text>
      ) : null}
      {value !== null ? (
        <TouchableOpacity accessibilityRole="button" hitSlop={10} onPress={() => setOpen(false)}>
          <Text style={styles.change}>Keep {chosen ?? 'the chosen student'}</Text>
        </TouchableOpacity>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  label: { fontSize: FontSize.sm, fontWeight: '600', color: Colors.text, marginBottom: Spacing.xs },
  row: { backgroundColor: Colors.surfaceSecondary, borderRadius: BorderRadius.sm, padding: Spacing.sm, marginBottom: Spacing.xs, minHeight: 44, justifyContent: 'center' },
  selected: { borderWidth: 2, borderColor: Colors.primary },
  chosenRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm },
  flex: { flex: 1 },
  name: { fontSize: FontSize.md, color: Colors.text, fontWeight: '500' },
  sub: { fontSize: FontSize.xs, color: Colors.textSecondary },
  empty: { fontSize: FontSize.sm, color: Colors.textSecondary },
  change: { fontSize: FontSize.sm, color: Colors.primary, fontWeight: '600' },
  classList: { maxHeight: 320 },
  more: { paddingVertical: Spacing.sm, alignItems: 'center' },
});
