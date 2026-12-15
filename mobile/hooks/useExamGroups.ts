import { useMutation, useQueryClient } from '@tanstack/react-query';
import { examinationsApi } from '../services/api';
import { listOf } from '../services/academicYear';
import type { DateSheetSubjectDto, ExamGroupRow } from '../services/examGroups';
import type { ExamKind } from '../services/examKind';
import { useAcademicYear } from './useAcademicYear';
import { useScopedQuery } from './useScopedQuery';

// Publishing changes what students, parents and teachers can see, so every list that shows exams,
// results or report cards is refreshed afterwards.
const ROOTS = ['examGroups', 'examsAdmin', 'exams', 'marksExams', 'results', 'reportCard', 'dateSheet', 'calendarEntries', 'calendarMonth'];
const refreshAll = (qc: ReturnType<typeof useQueryClient>) =>
  ROOTS.forEach((root) => qc.invalidateQueries({ predicate: (q) => q.queryKey[0] === root }));

// Saved marks decide whether results can be announced and what results and report cards show.
// `later` only marks the lists old, for saves that come one student at a time: they reload when next opened.
const MARKS_ROOTS = ['examGroups', 'examsAdmin', 'exams', 'examResults', 'reportCard', 'marksExams', 'teacherExams'];
export const refreshAfterMarks = (qc: ReturnType<typeof useQueryClient>, later = false) =>
  MARKS_ROOTS.forEach((root) => qc.invalidateQueries({ predicate: (q) => q.queryKey[0] === root, refetchType: later ? 'none' : 'active' }));

// Active class exams only, as on the web: a removed class otherwise counts as pending in its group.
export function useExamGroups(kind?: ExamKind) {
  const { current } = useAcademicYear();
  return useScopedQuery('examGroups', [current?.id ?? null, kind ?? null], async () =>
    listOf<ExamGroupRow>((await examinationsApi.getExamGroups({ page_size: 9999, is_active: true, ...(kind ? { kind } : {}), ...(current?.id ? { academic_year: current.id } : {}) })).data),
  { enabled: !!current?.id });
}

export function useDateSheet(groupId: number) {
  return useScopedQuery('dateSheet', [groupId], async () =>
    (await examinationsApi.getDateSheet(groupId)).data as {
      group_name: string; start_date: string | null; end_date: string | null; auto_off_days?: boolean; off_after_last_paper?: boolean; subjects: DateSheetSubjectDto[];
    });
}

export function useDateSheetActions(groupId: number) {
  const qc = useQueryClient();
  const done = () => refreshAll(qc);
  return {
    saveRow: useMutation({ mutationFn: (entry: object) => examinationsApi.updateDateSheet(groupId, [entry]), onSuccess: done }),
    setSubjectDate: useMutation({
      mutationFn: (v: { subjectId: number; date: string | null }) => examinationsApi.updateDateBySubject(groupId, { subject_id: v.subjectId, exam_date: v.date }),
      onSuccess: done,
    }),
    setOffDays: useMutation({
      mutationFn: (patch: { auto_off_days?: boolean; off_after_last_paper?: boolean }) => examinationsApi.updateExamGroup(groupId, patch),
      onSuccess: done,
    }),
    trimPeriod: useMutation({
      mutationFn: (patch: { start_date?: string; end_date?: string }) => examinationsApi.updateExamGroup(groupId, patch),
      onSuccess: done,
    }),
  };
}

export function useGroupBulkRemove() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (ids: number[]) => examinationsApi.bulkDeleteExamGroups(ids), onSuccess: () => refreshAll(qc) });
}

export function useGroupPublishing() {
  const qc = useQueryClient();
  const done = () => refreshAll(qc);
  return {
    publishSchedule: useMutation({ mutationFn: (id: number) => examinationsApi.publishScheduleAll(id), onSuccess: done }),
    unpublishSchedule: useMutation({ mutationFn: (id: number) => examinationsApi.unpublishScheduleAll(id), onSuccess: done }),
    announceResults: useMutation({ mutationFn: (id: number) => examinationsApi.announceResultsAll(id), onSuccess: done }),
    unpublishResults: useMutation({ mutationFn: (id: number) => examinationsApi.unpublishResultsAll(id), onSuccess: done }),
    // One class's exam inside a group.
    publishExamSchedule: useMutation({ mutationFn: (id: number) => examinationsApi.publishExamSchedule(id), onSuccess: done }),
    unpublishExamSchedule: useMutation({ mutationFn: (id: number) => examinationsApi.unpublishExamSchedule(id), onSuccess: done }),
    announceExam: useMutation({ mutationFn: (id: number) => examinationsApi.announceExamResults(id), onSuccess: done }),
    unpublishExam: useMutation({ mutationFn: (id: number) => examinationsApi.unpublishExamResults(id), onSuccess: done }),
  };
}
