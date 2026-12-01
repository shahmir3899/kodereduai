import React, { useMemo, useState } from 'react';
import { StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { examinationsApi, sessionsApi } from '../../services/api';
import { todayString } from '../../services/attendanceEntry';
import {
  comingUp, examGroupsOf, KIND_LABEL, monthCells, monthMeta, shortDate, stepMonth, type ExamGroup, type MonthViewDay,
} from '../../services/calendarCard';
import { MONTH_NAMES } from '../../services/feeGeneration';
import { useScopedQuery } from '../../hooks/useScopedQuery';
import Card from '../ui/Card';
import { SectionError } from '../ui/SectionState';
import { BorderRadius, Colors, FontSize, Spacing } from '../../constants/colors';

const WEEK = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

// Read-only, like the web widget: editing stays on the Calendar screen. Root 'calendarMonth' is the one
// the calendar's edits refresh, so a new OFF day shows here at once.
function useMonthView(yearId: number | null | undefined, year: number, month: number, enabled: boolean) {
  return useScopedQuery<MonthViewDay[]>('calendarMonth', ['home', yearId ?? null, year, month], async () =>
    (((await sessionsApi.getCalendarMonthView({ academic_year: yearId, year, month })).data?.days ?? []) as MonthViewDay[]),
  { enabled: enabled && !!yearId, staleTime: 5 * 60_000, retry: false });
}

export default function CalendarCard({ yearId, examsOn, onOpenCalendar }: {
  yearId?: number | null;
  examsOn: boolean;
  onOpenCalendar: () => void;
}) {
  const today = todayString();
  const [ty, tm] = today.split('-').map(Number);
  const [view, setView] = useState({ year: ty, month: tm });
  const [picked, setPicked] = useState<string | null>(null);
  const next = stepMonth(ty, tm, 1);

  const shown = useMonthView(yearId, view.year, view.month, true);
  // "Coming up" always reads from today: this month and the next, whatever month is on screen.
  const thisMonth = useMonthView(yearId, ty, tm, true);
  const nextMonth = useMonthView(yearId, next.year, next.month, true);
  const exams = useScopedQuery<ExamGroup[]>('calendarMonth', ['homeExams', yearId ?? null], async () =>
    examGroupsOf((await examinationsApi.getExamGroups({ academic_year: yearId, page_size: 100, is_active: true })).data),
  { enabled: !!yearId && examsOn, staleTime: 5 * 60_000, retry: false });

  const examList = examsOn ? exams.data ?? [] : [];
  const cells = useMemo(() => monthCells(view.year, view.month, shown.data ?? [], examList, today), [view, shown.data, examList, today]);
  const upcoming = useMemo(() => comingUp([...(thisMonth.data ?? []), ...(nextMonth.data ?? [])], examList, today), [thisMonth.data, nextMonth.data, examList, today]);
  const { startOffset } = monthMeta(view.year, view.month);
  const pickedCell = cells.find((c) => c.date === picked);
  const go = (delta: number) => { setView((v) => stepMonth(v.year, v.month, delta)); setPicked(null); };

  if (!yearId) return null;

  return (
    <Card style={styles.card}>
      <View style={styles.head}>
        <Text style={styles.title}>Academic calendar</Text>
        <TouchableOpacity accessibilityRole="link" onPress={onOpenCalendar} hitSlop={8}>
          <Text style={styles.link}>Full calendar</Text>
        </TouchableOpacity>
      </View>
      <View style={styles.nav}>
        <TouchableOpacity accessibilityRole="button" accessibilityLabel="Previous month" onPress={() => go(-1)} hitSlop={10}><Text style={styles.step}>‹</Text></TouchableOpacity>
        <TouchableOpacity accessibilityRole="button" accessibilityLabel="Back to this month" onPress={() => { setView({ year: ty, month: tm }); setPicked(null); }}>
          <Text style={styles.month}>{MONTH_NAMES[view.month - 1]} {view.year}</Text>
        </TouchableOpacity>
        <TouchableOpacity accessibilityRole="button" accessibilityLabel="Next month" onPress={() => go(1)} hitSlop={10}><Text style={styles.step}>›</Text></TouchableOpacity>
      </View>

      {shown.isError ? <SectionError message="Could not load the calendar." onRetry={() => shown.refetch()} /> : (
        <>
          <View style={styles.grid}>
            {WEEK.map((d) => <Text key={d} style={styles.weekday}>{d[0]}</Text>)}
            {Array.from({ length: startOffset }, (_, i) => <View key={`b${i}`} style={styles.cell} />)}
            {cells.map((c) => (
              <TouchableOpacity key={c.date} style={[styles.cell, c.isOff && styles.offCell, picked === c.date && styles.pickedCell]}
                accessibilityRole="button" accessibilityLabel={`${shortDate(c.date, today)}${c.rows.length ? `, ${c.rows.map((r) => r.name).join(', ')}` : ''}`}
                accessibilityState={{ selected: picked === c.date }} disabled={c.rows.length === 0}
                onPress={() => setPicked((p) => (p === c.date ? null : c.date))}>
                <Text style={[styles.dayNum, c.isToday && styles.today]}>{c.day}</Text>
                <View style={styles.dots}>
                  {c.dots.slice(0, 4).map((color, i) => <View key={i} style={[styles.dot, { backgroundColor: color }]} />)}
                </View>
              </TouchableOpacity>
            ))}
          </View>
          {pickedCell ? (
            <View style={styles.picked}>
              <Text style={styles.sub}>{shortDate(pickedCell.date, today)}</Text>
              {pickedCell.rows.map((r) => <Row key={r.key} color={r.color} name={r.name} meta={KIND_LABEL[r.kind]} />)}
            </View>
          ) : null}
        </>
      )}

      <Text style={styles.section}>Coming up</Text>
      {thisMonth.isLoading ? <Text style={styles.sub}>Loading…</Text>
        : upcoming.length === 0 ? <Text style={styles.sub}>Nothing on the calendar for the next few weeks.</Text>
          : upcoming.map((u) => <Row key={u.key} color={u.color} name={u.name} meta={`${shortDate(u.date, today)} · ${KIND_LABEL[u.kind]}`} />)}
    </Card>
  );
}

function Row({ color, name, meta }: { color: string; name: string; meta: string }) {
  return (
    <View style={styles.row}>
      <View style={[styles.rowDot, { backgroundColor: color }]} />
      <Text style={styles.rowName} numberOfLines={1}>{name}</Text>
      <Text style={styles.rowMeta}>{meta}</Text>
    </View>
  );
}

const CELL = `${100 / 7}%` as const;

const styles = StyleSheet.create({
  card: { marginTop: Spacing.lg, padding: Spacing.md },
  head: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  title: { fontSize: FontSize.md, fontWeight: '700', color: Colors.text },
  link: { fontSize: FontSize.sm, color: Colors.primary, fontWeight: '600' },
  nav: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: Spacing.xl, marginVertical: Spacing.sm },
  step: { fontSize: FontSize.xl, color: Colors.primary, paddingHorizontal: Spacing.sm },
  month: { fontSize: FontSize.sm, fontWeight: '600', color: Colors.text, minWidth: 120, textAlign: 'center' },
  grid: { flexDirection: 'row', flexWrap: 'wrap' },
  weekday: { width: CELL, textAlign: 'center', fontSize: FontSize.xs, color: Colors.textSecondary, marginBottom: 2 },
  cell: { width: CELL, minHeight: 38, alignItems: 'center', paddingVertical: 3, borderRadius: BorderRadius.sm },
  offCell: { backgroundColor: Colors.errorLight },
  pickedCell: { borderWidth: 1.5, borderColor: Colors.primary },
  dayNum: { fontSize: FontSize.xs, color: Colors.text, fontWeight: '500', minWidth: 20, textAlign: 'center' },
  today: { backgroundColor: Colors.primary, color: Colors.textInverse, borderRadius: 10, overflow: 'hidden' },
  dots: { flexDirection: 'row', gap: 2, marginTop: 2, minHeight: 5 },
  dot: { width: 5, height: 5, borderRadius: 3 },
  picked: { marginTop: Spacing.sm, paddingTop: Spacing.sm, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: Colors.border },
  section: { fontSize: FontSize.sm, fontWeight: '700', color: Colors.text, marginTop: Spacing.md, marginBottom: Spacing.xs },
  sub: { fontSize: FontSize.xs, color: Colors.textSecondary, marginBottom: 2 },
  row: { flexDirection: 'row', alignItems: 'center', gap: Spacing.sm, paddingVertical: 4 },
  rowDot: { width: 8, height: 8, borderRadius: 4 },
  rowName: { flex: 1, fontSize: FontSize.sm, color: Colors.text },
  rowMeta: { fontSize: FontSize.xs, color: Colors.textSecondary },
});
