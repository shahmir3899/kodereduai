import React, { useEffect, useState } from 'react';
import { StyleSheet, Text, TextInput, View } from 'react-native';
import { useQueryClient } from '@tanstack/react-query';
import { examinationsApi } from '../../services/api';
import { canEditPrincipalRemark, formsEqual, monthOptions, ratedCount, TOTAL_RATINGS, type AssessmentForm } from '../../services/assessments';
import { assessmentErrorMessage, formFromSingle, singleAssessmentParams, singleAssessmentPayload } from '../../services/studentAssessment';
import { useAuth } from '../../contexts/AuthContext';
import { useAcademicYear } from '../../hooks/useAcademicYear';
import { useScopedQuery } from '../../hooks/useScopedQuery';
import RatingGroups from '../exams/RatingGroups';
import Select from '../ui/Select';
import Button from '../ui/Button';
import EmptyState from '../ui/EmptyState';
import { useToast } from '../ui/Toast';
import { SectionError, SectionLoading } from '../ui/SectionState';
import { BorderRadius, Colors, FontSize, Spacing } from '../../constants/colors';

// One student's monthly skills and behaviour assessment, as on the web's student profile.
// The class Assessments screen does a whole class at once; this is for one child.
export default function StudentAssessmentTab({ studentId }: { studentId: number }) {
  const toast = useToast();
  const qc = useQueryClient();
  const { effectiveRole, isSuperAdmin } = useAuth();
  const canPrincipal = canEditPrincipalRemark(effectiveRole, isSuperAdmin);
  const yearId = useAcademicYear().current?.id ?? null;
  const [month, setMonth] = useState(new Date().getMonth() + 1);
  const query = useScopedQuery('studentAssessment', [studentId, yearId, month], async () =>
    (await examinationsApi.getStudentTermAssessment(singleAssessmentParams(studentId, yearId!, month))).data,
  { enabled: !!yearId, staleTime: 0, retry: false });
  const saved = query.data ? formFromSingle(query.data) : null;
  const [form, setForm] = useState<AssessmentForm | null>(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => { if (query.data) setForm(formFromSingle(query.data)); }, [query.data]);

  if (!yearId) return <EmptyState title="No academic year" message="Activate an academic year first." />;
  const changed = !!form && !!saved && !formsEqual(form, saved);

  const save = async () => {
    if (!form) return;
    setSaving(true);
    try {
      await examinationsApi.saveStudentTermAssessment(singleAssessmentPayload(studentId, yearId, month, form, canPrincipal));
      await qc.invalidateQueries({ predicate: (q) => q.queryKey[0] === 'studentAssessment' || q.queryKey[0] === 'studentAssessments' });
      toast.success('Assessment saved.');
    } catch (e) {
      toast.error(assessmentErrorMessage(e, 'Could not save the assessment.'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <View style={styles.wrap}>
      <Select label="Month" value={month} onChange={(v) => setMonth(Number(v))} options={monthOptions()} />
      {query.isLoading || (!form && !query.isError) ? <SectionLoading /> : null}
      {query.isError ? <SectionError message={assessmentErrorMessage(query.error, 'Could not load the assessment.')} onRetry={() => query.refetch()} /> : null}
      {form && !query.isError ? (
        <>
          <Text style={styles.sub}>{ratedCount(form)}/{TOTAL_RATINGS} rated</Text>
          <RatingGroups form={form} onChange={setForm} />
          <Text style={styles.title}>Teacher remark</Text>
          <TextInput style={styles.remark} multiline value={form.teacher_remark} placeholder="Remark about this student"
            placeholderTextColor={Colors.textTertiary} onChangeText={(t) => setForm({ ...form, teacher_remark: t })} accessibilityLabel="Teacher remark" />
          <Text style={styles.title}>Principal remark</Text>
          {canPrincipal ? (
            <TextInput style={styles.remark} multiline value={form.principal_remark} placeholder="Principal remark"
              placeholderTextColor={Colors.textTertiary} onChangeText={(t) => setForm({ ...form, principal_remark: t })} accessibilityLabel="Principal remark" />
          ) : (
            <Text style={styles.readonly}>{form.principal_remark || 'No principal remark yet.'}</Text>
          )}
          <Button title="Save assessment" onPress={save} loading={saving} disabled={saving || !changed} />
        </>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: Spacing.sm, marginBottom: Spacing.lg },
  sub: { fontSize: FontSize.xs, color: Colors.textSecondary },
  title: { fontSize: FontSize.md, fontWeight: '700', color: Colors.text, marginTop: Spacing.sm },
  remark: { minHeight: 80, backgroundColor: Colors.surface, borderRadius: BorderRadius.md, borderWidth: 1, borderColor: Colors.border, padding: Spacing.md, fontSize: FontSize.sm, color: Colors.text, textAlignVertical: 'top' },
  readonly: { fontSize: FontSize.sm, color: Colors.textSecondary, fontStyle: 'italic' },
});
