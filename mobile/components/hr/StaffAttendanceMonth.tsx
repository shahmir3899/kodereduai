import React, { useMemo, useState } from 'react';
import { View, Text, TouchableOpacity, StyleSheet } from 'react-native';
import { hrApi } from '../../services/api';
import { day as dayLabel } from '../../services/dates';
import { monthLabel, stepMonth } from '../../services/register';
import {
  CELL_TEXT, changeText, departmentOptions, filterStaffMonth, percentText, staffMonthFileName,
  type StaffCell, type StaffMonth, type StaffMonthRow,
} from '../../services/staffMonth';
import { useStaffAttendanceMonth } from '../../hooks/useStaffAdminHr';
import { usePdfShare } from '../../hooks/usePdfShare';
import { useRefreshControl } from '../../hooks/useRefreshControl';
import AppList from '../ui/AppList';
import BottomSheet from '../ui/BottomSheet';
import Button from '../ui/Button';
import EmptyState from '../ui/EmptyState';
import ErrorState from '../ui/ErrorState';
import SearchBar from '../ui/SearchBar';
import Select from '../ui/Select';
import Skeleton from '../ui/Skeleton';
import { Colors, FontSize, Spacing, BorderRadius, GlyphSize } from '../../constants/colors';

const CELL: Record<StaffCell, { bg: string; fg: string }> = {
  PRESENT: { bg: Colors.successLight, fg: Colors.success },
  ABSENT: { bg: Colors.errorLight, fg: Colors.error },
  LATE: { bg: Colors.warningLight, fg: Colors.warning },
  HALF_DAY: { bg: Colors.warningLight, fg: Colors.warning },
  ON_LEAVE: { bg: Colors.leaveLight, fg: Colors.leave },
  OFF: { bg: Colors.surfaceSecondary, fg: Colors.textTertiary },
  UNMARKED: { bg: Colors.surface, fg: Colors.textTertiary },
  FUTURE: { bg: 'transparent', fg: Colors.textTertiary },
  NOT_EMPLOYED: { bg: 'transparent', fg: Colors.textTertiary },
};
const WEEKDAYS = ['S', 'M', 'T', 'W', 'T', 'F', 'S'];
const changeColor = (v: number | null) => (!v ? Colors.textSecondary : v > 0 ? Colors.success : Colors.error);

// A whole month of staff attendance with the change from the month before; a tap opens one person's calendar.
export default function StaffAttendanceMonth() {
  const now = new Date();
  const current = { year: now.getFullYear(), month0: now.getMonth() };
  const [ym, setYm] = useState(current);
  const [term, setTerm] = useState('');
  const [department, setDepartment] = useState(0); // 0 = every department
  const [openRow, setOpenRow] = useState<StaffMonthRow | null>(null);
  const month = useStaffAttendanceMonth(ym.year, ym.month0 + 1);
  const pdf = usePdfShare();
  const refreshControl = useRefreshControl(month.refetch);

  const data = month.data;
  const rows = useMemo(() => filterStaffMonth(data?.staff ?? [], term, department || null), [data, term, department]);
  const departments = useMemo(() => departmentOptions(data?.staff ?? []), [data]);
  const atCurrent = ym.year === current.year && ym.month0 === current.month0;
  const move = (delta: number) => setYm(stepMonth(ym.year, ym.month0, delta, current));

  const sharePdf = () => pdf.share(
    () => hrApi.exportStaffAttendanceMonth({
      year: ym.year, month: ym.month0 + 1, file: 'pdf',
      ...(department ? { department } : {}), ...(term.trim() ? { search: term.trim() } : {}),
    }) as Promise<{ data: ArrayBuffer }>,
    staffMonthFileName(ym.year, ym.month0 + 1),
  );

  const header = (
    <View>
      <View style={styles.stepper}>
        <TouchableOpacity accessibilityRole="button" accessibilityLabel="Previous month" hitSlop={10} onPress={() => move(-1)}><Text style={styles.step}>‹</Text></TouchableOpacity>
        <Text style={styles.month}>{monthLabel(ym.year, ym.month0)}</Text>
        <TouchableOpacity accessibilityRole="button" accessibilityLabel="Next month" hitSlop={10} disabled={atCurrent} onPress={() => move(1)}>
          <Text style={[styles.step, atCurrent && styles.stepOff]}>›</Text>
        </TouchableOpacity>
      </View>
      {data ? (
        <View style={styles.totals}>
          <Total label="Attendance" value={percentText(data.totals.attendance_rate)} color={Colors.primary} />
          <Total label={data.previous_label} value={percentText(data.totals.previous_rate)} color={Colors.text} />
          <Total label="Change" value={changeText(data.totals.rate_change)} color={changeColor(data.totals.rate_change)} />
        </View>
      ) : null}
      <SearchBar value={term} onChangeText={setTerm} placeholder="Search name or ID" />
      {departments.length > 1 ? (
        <Select label="Department" value={department} onChange={setDepartment} options={[{ value: 0, label: 'All departments' }, ...departments]} />
      ) : null}
      <Button title="Share PDF" size="sm" variant="outline" loading={pdf.busy} disabled={pdf.busy || rows.length === 0} style={styles.pdf} onPress={sharePdf} />
    </View>
  );

  return (
    <View style={styles.container}>
      <AppList
        data={rows}
        keyExtractor={(r) => String(r.staff_member)}
        contentContainerStyle={styles.content}
        refreshControl={refreshControl}
        keyboardShouldPersistTaps="handled"
        ListHeaderComponent={header}
        ListEmptyComponent={
          month.isLoading ? <Skeleton /> : month.isError && !data ? <ErrorState error={month.error} onRetry={() => month.refetch()} />
            : <EmptyState title="No staff" message="There are no staff members to show for this month." />
        }
        renderItem={({ item: r }) => (
          <TouchableOpacity accessibilityRole="button" accessibilityLabel={`${r.name}, attendance ${percentText(r.attendance_rate)}`} style={styles.row} onPress={() => setOpenRow(r)}>
            <View style={styles.who}>
              <Text style={styles.name} numberOfLines={1}>{r.name}</Text>
              <Text style={styles.sub}>P {r.present}  A {r.absent}  L {r.late}  H {r.half_day}  V {r.on_leave}</Text>
            </View>
            <View style={styles.right}>
              <Text style={styles.pct}>{percentText(r.attendance_rate)}</Text>
              <Text style={[styles.sub, { color: changeColor(r.rate_change) }]}>{changeText(r.rate_change)}</Text>
            </View>
          </TouchableOpacity>
        )}
      />
      <BottomSheet visible={!!openRow && !!data} onClose={() => setOpenRow(null)} title={openRow ? `${openRow.name} · ${monthLabel(ym.year, ym.month0)}` : undefined}>
        {openRow && data ? <PersonMonth row={openRow} data={data} /> : null}
      </BottomSheet>
    </View>
  );
}

function Total({ label, value, color }: { label: string; value: number | string; color: string }) {
  return (
    <View style={styles.total}>
      <Text style={[styles.totalValue, { color }]}>{value}</Text>
      <Text style={styles.sub} numberOfLines={1}>{label}</Text>
    </View>
  );
}

function PersonMonth({ row, data }: { row: StaffMonthRow; data: StaffMonth }) {
  const lead = new Date(data.year, data.month - 1, 1).getDay();
  const cells: Array<StaffCell | null> = [...Array.from({ length: lead }, () => null), ...row.cells];
  return (
    <View style={styles.sheet}>
      <View style={styles.wrap}>
        {WEEKDAYS.map((d, i) => <Text key={`w${i}`} style={styles.weekday}>{d}</Text>)}
        {cells.map((c, i) => (
          <View key={i} style={styles.cellBox}>
            {c ? (
              <View style={[styles.cell, { backgroundColor: CELL[c].bg }]}>
                <Text style={[styles.cellDay, { color: CELL[c].fg }]}>{i - lead + 1}</Text>
                <Text style={[styles.cellText, { color: CELL[c].fg }]}>{CELL_TEXT[c]}</Text>
              </View>
            ) : null}
          </View>
        ))}
      </View>
      <Text style={styles.legend}>P present  ·  A absent  ·  L late  ·  H half day  ·  V on leave</Text>
      <Text style={styles.line}>
        {percentText(row.attendance_rate)} of {row.working_days} working days, {row.unmarked} not marked. {data.previous_label}: {percentText(row.previous_rate)}
      </Text>
      {row.details.map((d) => (
        <Text key={d.date} style={styles.line}>
          {dayLabel(d.date) || d.date}: in {d.check_in ?? '—'}, out {d.check_out ?? '—'}{d.notes ? `. ${d.notes}` : ''}
        </Text>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: Colors.background },
  content: { padding: Spacing.lg },
  stepper: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: Spacing.xl, marginBottom: Spacing.md },
  step: { fontSize: GlyphSize.lg, color: Colors.primary, paddingHorizontal: Spacing.sm },
  stepOff: { color: Colors.border },
  month: { fontSize: FontSize.md, fontWeight: '600', color: Colors.text, minWidth: 140, textAlign: 'center' },
  totals: { flexDirection: 'row', backgroundColor: Colors.surface, borderRadius: BorderRadius.md, padding: Spacing.md, marginBottom: Spacing.md },
  total: { flex: 1, alignItems: 'center' },
  totalValue: { fontSize: FontSize.lg, fontWeight: '700' },
  pdf: { alignSelf: 'flex-start', marginBottom: Spacing.md },
  row: { flexDirection: 'row', alignItems: 'center', backgroundColor: Colors.surface, borderRadius: BorderRadius.md, padding: Spacing.md, marginBottom: Spacing.sm, gap: Spacing.sm },
  who: { flex: 1 },
  right: { alignItems: 'flex-end' },
  name: { fontSize: FontSize.md, color: Colors.text, fontWeight: '600' },
  sub: { fontSize: FontSize.xs, color: Colors.textSecondary, marginTop: 2 },
  pct: { fontSize: FontSize.md, fontWeight: '700', color: Colors.text },
  sheet: { paddingHorizontal: Spacing.lg },
  wrap: { flexDirection: 'row', flexWrap: 'wrap' },
  weekday: { width: `${100 / 7}%`, textAlign: 'center', fontSize: FontSize.xs, color: Colors.textSecondary, fontWeight: '600', marginBottom: Spacing.xs },
  cellBox: { width: `${100 / 7}%`, padding: 2 },
  cell: { borderRadius: BorderRadius.sm, alignItems: 'center', justifyContent: 'center', paddingVertical: 4, minHeight: 40 },
  cellDay: { fontSize: FontSize.xs },
  cellText: { fontSize: FontSize.sm, fontWeight: '700' },
  legend: { fontSize: FontSize.xs, color: Colors.textSecondary, textAlign: 'center', marginVertical: Spacing.sm },
  line: { fontSize: FontSize.sm, color: Colors.text, marginBottom: Spacing.xs },
});
