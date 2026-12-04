import React, { useMemo, useState } from 'react';
import { Image, ScrollView, StyleSheet, Text, View } from 'react-native';
import { reportsApi } from '../../services/api';
import { shareReportFile } from '../../services/reportShare';
import { buildReportRequest, studentReportFileName } from '../../services/studentLifecycle';
import { useScopedQuery } from '../../hooks/useScopedQuery';
import Select from '../ui/Select';
import Button from '../ui/Button';
import { useToast } from '../ui/Toast';
import { SectionError, SectionLoading } from '../ui/SectionState';
import { BorderRadius, Colors, FontSize, Spacing } from '../../constants/colors';

// View-only student progress report for every role (staff, parent, student): the same
// data as the PDF. Assessments show as soon as a teacher saves them.

type Pair = [string, number | string | null];
interface ReportData {
  student_name: string;
  photo_url: string | null;
  report_period_label: string;
  student_info_rows: Pair[];
  present_count: number; absent_count: number; leave_count: number; attendance_rate: number;
  assessment_exists: boolean; assessment_label: string; skills_avg: number | null;
  skills_ratings: Pair[]; behaviour_ratings: Pair[];
  lessons_by_subject: Record<string, { total: number; groups: [string | null, string[]][] }>;
  teacher_remark: string; principal_remark: string;
}

const pad = (n: number) => String(n).padStart(2, '0');

export function periodOptions() {
  const now = new Date();
  const out = [{ value: 'year', label: 'Whole academic year' }];
  for (let i = 0; i < 12; i += 1) {
    const d = new Date(now.getFullYear(), now.getMonth() - i, 1);
    out.push({ value: `${d.getFullYear()}-${pad(d.getMonth() + 1)}`, label: d.toLocaleString('en', { month: 'long', year: 'numeric' }) });
  }
  return out;
}

export function periodParams(value: string): Record<string, string> {
  if (!value || value === 'year') return {};
  const [y, m] = value.split('-').map(Number);
  const last = new Date(y, m, 0).getDate();
  return { date_from: `${y}-${pad(m)}-01`, date_to: `${y}-${pad(m)}-${pad(last)}` };
}

function Stars({ value }: { value: number | string | null }) {
  if (value == null) return <Text style={styles.muted}>—</Text>;
  const n = Number(value);
  return <Text style={styles.stars}>{'★'.repeat(n)}<Text style={styles.starsOff}>{'★'.repeat(Math.max(0, 5 - n))}</Text></Text>;
}

function Card({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <View style={styles.card}>
      <Text style={styles.cardTitle}>{title}</Text>
      {children}
    </View>
  );
}

function Ratings({ rows }: { rows: Pair[] }) {
  return <>{rows.map(([label, value]) => (
    <View key={label} style={styles.row}><Text style={styles.label}>{label}</Text><Stars value={value} /></View>
  ))}</>;
}

export default function StudentReportView({ studentId, studentName, academicYearId, scroll = true }: {
  studentId: number; studentName?: string; academicYearId?: number | null; scroll?: boolean;
}) {
  const toast = useToast();
  const options = useMemo(periodOptions, []);
  const [period, setPeriod] = useState(options[1].value);
  const [downloading, setDownloading] = useState(false);
  const params = { ...(academicYearId ? { academic_year: academicYearId } : {}), ...periodParams(period) };

  const q = useScopedQuery('studentReportView', [studentId, academicYearId, period], async () =>
    (await reportsApi.getStudentReport({ student_id: studentId, ...params })).data as ReportData, { enabled: !!studentId });
  const d = q.data;

  const download = async () => {
    setDownloading(true);
    try {
      await shareReportFile(
        () => reportsApi.generateInstant(buildReportRequest(studentId, params)) as Promise<{ data: ArrayBuffer }>,
        studentReportFileName(studentName || d?.student_name || 'student'), 'pdf');
    } catch {
      toast.error('Could not download the report.');
    } finally {
      setDownloading(false);
    }
  };

  const body = (
    <View style={styles.wrap}>
      <Select label="Period" value={period} options={options} onChange={(v) => setPeriod(String(v))} />
      {q.isLoading ? <SectionLoading lines={6} />
        : q.isError || !d ? <SectionError message="Could not load the report." onRetry={() => q.refetch()} />
        : (
          <>
            <Card title="Student">
              {d.photo_url ? <Image source={{ uri: d.photo_url }} style={styles.photo} /> : null}
              {d.student_info_rows.map(([label, value]) => (
                <View key={label} style={styles.row}><Text style={styles.label}>{label}</Text><Text style={styles.value}>{String(value ?? '')}</Text></View>
              ))}
              <Text style={styles.muted}>{d.report_period_label}</Text>
            </Card>

            <Card title="Attendance">
              <View style={styles.stats}>
                {([['Present', d.present_count], ['Absent', d.absent_count], ['Leave', d.leave_count], ['Rate', `${d.attendance_rate ?? 0}%`]] as const).map(([l, v]) => (
                  <View key={l} style={styles.stat}><Text style={styles.statValue}>{String(v ?? 0)}</Text><Text style={styles.muted}>{l}</Text></View>
                ))}
              </View>
            </Card>

            <Card title={`Skills & Behaviour${d.assessment_label ? ` (${d.assessment_label})` : ''}`}>
              {d.assessment_exists ? (
                <>
                  <Text style={styles.sub}>Skills{d.skills_avg != null ? ` · average ${d.skills_avg}/5` : ''}</Text>
                  <Ratings rows={d.skills_ratings} />
                  <Text style={[styles.sub, { marginTop: Spacing.sm }]}>Behaviour</Text>
                  <Ratings rows={d.behaviour_ratings} />
                </>
              ) : <Text style={styles.muted}>No assessment has been saved for this period yet.</Text>}
            </Card>

            <Card title="Lessons Taught">
              {Object.keys(d.lessons_by_subject || {}).length === 0 ? <Text style={styles.muted}>No lessons recorded for this period.</Text>
                : Object.entries(d.lessons_by_subject).map(([subject, info]) => (
                  <View key={subject} style={styles.subject}>
                    <Text style={styles.sub}>{subject} ({info.total})</Text>
                    {info.groups.map(([label, topics], i) => (
                      <View key={label ?? i}>
                        {label ? <Text style={styles.muted}>{label}</Text> : null}
                        {topics.map((t, j) => <Text key={j} style={styles.topic}>• {t}</Text>)}
                      </View>
                    ))}
                  </View>
                ))}
            </Card>

            <Card title="Remarks">
              <Text style={styles.sub}>Teacher</Text>
              <Text style={styles.remark}>{d.teacher_remark || '—'}</Text>
              <Text style={[styles.sub, { marginTop: Spacing.sm }]}>Principal</Text>
              <Text style={styles.remark}>{d.principal_remark || '—'}</Text>
            </Card>

            <Button title="Download PDF" onPress={download} loading={downloading} fullWidth size="lg" />
          </>
        )}
    </View>
  );

  return scroll ? <ScrollView contentContainerStyle={styles.scroll}>{body}</ScrollView> : body;
}

const styles = StyleSheet.create({
  scroll: { padding: Spacing.lg, paddingBottom: Spacing.xxl ?? 40 },
  wrap: { gap: Spacing.md },
  card: { backgroundColor: Colors.surface, borderRadius: BorderRadius.lg, padding: Spacing.md, borderWidth: StyleSheet.hairlineWidth, borderColor: Colors.border },
  cardTitle: { fontSize: FontSize.xs, fontWeight: '700', color: Colors.textSecondary, textTransform: 'uppercase', marginBottom: Spacing.sm },
  row: { flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 4, gap: Spacing.sm },
  label: { fontSize: FontSize.sm, color: Colors.textSecondary },
  value: { fontSize: FontSize.sm, color: Colors.text, fontWeight: '600', flexShrink: 1, textAlign: 'right' },
  muted: { fontSize: FontSize.xs, color: Colors.textSecondary },
  sub: { fontSize: FontSize.sm, fontWeight: '600', color: Colors.text },
  stars: { color: '#f59e0b', fontSize: FontSize.md },
  starsOff: { color: Colors.border },
  photo: { width: 72, height: 72, borderRadius: BorderRadius.md, marginBottom: Spacing.sm },
  stats: { flexDirection: 'row', justifyContent: 'space-between' },
  stat: { alignItems: 'center', flex: 1 },
  statValue: { fontSize: FontSize.lg, fontWeight: '700', color: Colors.text },
  subject: { marginBottom: Spacing.sm },
  topic: { fontSize: FontSize.sm, color: Colors.text, marginLeft: Spacing.sm },
  remark: { fontSize: FontSize.sm, color: Colors.text, writingDirection: 'auto' },
});
