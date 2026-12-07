import React from 'react';
import Skeleton from '../ui/Skeleton';
import ErrorState from '../ui/ErrorState';
import EmptyState from '../ui/EmptyState';
import { useTeacherClassOptions } from '../../hooks/useTeacher';
import type { ClassOption } from '../../services/attendanceEntry';

// Renders a class-scoped screen with the teacher's own sections, or the right empty state.
// `marks`: the sections the teacher teaches a subject in count too, not only those they are class teacher of.
export default function TeacherClassGate({ children, marks = false }: { children: (options: ClassOption[]) => React.ReactNode; marks?: boolean }) {
  const classes = useTeacherClassOptions(undefined, true, marks);
  if (classes.isLoading) return <Skeleton />;
  if (classes.isError) return <ErrorState onRetry={() => classes.refetch()} />;
  if (classes.options.length === 0) {
    return <EmptyState title="No classes assigned" message={marks ? 'Ask your school admin to assign you to a class or subject.' : 'Ask your school admin to assign you as a class teacher.'} />;
  }
  return <>{children(classes.options)}</>;
}
