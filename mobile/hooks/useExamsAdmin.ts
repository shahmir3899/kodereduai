import { useMutation, useQueryClient } from '@tanstack/react-query';
import { academicsApi, examinationsApi, sessionsApi } from '../services/api';
import type { ClassSubjectDto } from '../services/examWizard';
import { listOf } from '../services/academicYear';
import { examListParams, type ExamRow, type ExamSubjectRow } from '../services/examsAdmin';
import type { ExamKind } from '../services/examKind';
import { useAcademicYear } from './useAcademicYear';
import { useScopedPagedQuery, useScopedQuery } from './useScopedQuery';
import { REFERENCE_STALE_MS } from '../services/queryRules';


// `kind`: only the exams, or only the tests, that stand outside any group (one class each). Without it, all.
export function useExamsPaged(status: string, kind?: ExamKind) {
  const { current } = useAcademicYear();
  return useScopedPagedQuery<ExamRow>('examsAdmin', ['paged', status, kind ?? null, current?.id ?? null], async (page) => {
    const data = (await examinationsApi.getExams({
      page, page_size: 20, include_marks_status: true, ...(kind ? { ungrouped: true, kind } : {}),
      ...examListParams(status), ...(current?.id ? { academic_year: current.id } : {}),
    })).data as { results?: ExamRow[]; next?: string | null; count?: number } | ExamRow[];
    if (Array.isArray(data)) return { results: data, next: null, count: data.length };
    return { results: data.results ?? [], next: data.next ?? null, count: data.count ?? 0 };
  }, { enabled: !!current?.id });
}

export function useExamTypeList() {
  return useScopedQuery('examTypes', [], async () =>
    listOf<{ id: number; name: string; is_active?: boolean; is_test?: boolean }>((await examinationsApi.getExamTypes({ page_size: 200 })).data)
      .filter((t) => t.is_active !== false), { staleTime: 5 * 60_000 });
}

// The marks entry screen's exam type picker (active types only, all of them).
export const fetchActiveExamTypes = async () =>
  listOf<{ id: number; name: string; is_test?: boolean }>((await examinationsApi.getExamTypes({ page_size: 9999, is_active: true })).data);

export function useTermList() {
  const { current } = useAcademicYear();
  return useScopedQuery('terms', [current?.id ?? null], async () =>
    listOf<{ id: number; name: string }>((await sessionsApi.getTerms({ ...(current?.id ? { academic_year: current.id } : {}), page_size: 50 })).data),
  { enabled: !!current?.id, staleTime: REFERENCE_STALE_MS });
}

export function useExamActions() {
  const qc = useQueryClient();
  const refresh = () => ['examsAdmin', 'exams', 'results'].forEach((root) => qc.invalidateQueries({ predicate: (q) => q.queryKey[0] === root }));
  return {
    create: useMutation({ mutationFn: (d: object) => examinationsApi.createExam(d), onSuccess: refresh }),
    update: useMutation({ mutationFn: ({ id, data }: { id: number; data: object }) => examinationsApi.updateExam(id, data), onSuccess: refresh }),
    remove: useMutation({ mutationFn: (id: number) => examinationsApi.deleteExam(id), onSuccess: refresh }),
    populate: useMutation({ mutationFn: (id: number) => examinationsApi.populateExamSubjects(id), onSuccess: refresh }),
    bulkRemove: useMutation({
      mutationFn: (ids: number[]) => examinationsApi.bulkDeleteExams(ids),
      onSuccess: () => { refresh(); qc.invalidateQueries({ predicate: (q) => q.queryKey[0] === 'examGroups' }); },
    }),
  };
}

// One exam's subjects. Editing marks or dates, adding or removing a subject changes what marks entry,
// results and the date sheet show, so those lists are refreshed too.
export function useExamSubjects(examId: number | null, enabled = true) {
  return useScopedQuery('examSubjects', ['lines', examId], async () =>
    listOf<ExamSubjectRow>((await examinationsApi.getExamSubjects({ exam: examId, page_size: 9999 })).data),
  { enabled: enabled && examId != null, staleTime: 0 });
}

export function useExamSubjectActions() {
  const qc = useQueryClient();
  const refresh = () => ['examSubjects', 'examsAdmin', 'exams', 'examGroups', 'dateSheet', 'results']
    .forEach((root) => qc.invalidateQueries({ predicate: (q) => q.queryKey[0] === root }));
  return {
    add: useMutation({ mutationFn: (d: object) => examinationsApi.createExamSubject(d), onSuccess: refresh }),
    save: useMutation({ mutationFn: ({ id, data }: { id: number; data: object }) => examinationsApi.updateExamSubject(id, data), onSuccess: refresh }),
    remove: useMutation({ mutationFn: (id: number) => examinationsApi.deleteExamSubject(id), onSuccess: refresh }),
  };
}

export function useClassSubjectRows() {
  return useScopedQuery('classSubjects', ['all'], async () =>
    listOf<ClassSubjectDto>((await academicsApi.getClassSubjects({ page_size: 9999 })).data), { staleTime: 5 * 60_000 });
}

export function useWizardCreate() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (d: object) => examinationsApi.wizardCreateExamGroup(d),
    onSuccess: () => ['examsAdmin', 'exams', 'examGroups'].forEach((root) => qc.invalidateQueries({ predicate: (q) => q.queryKey[0] === root })),
  });
}
