import React from 'react';
import StudentReportView from '../../components/students/StudentReportView';
import { useStudentProfile } from '../../hooks/useStudentPortal';
import { SectionLoading } from '../../components/ui/SectionState';
import EmptyState from '../../components/ui/EmptyState';

export default function Screen() {
  const profile = useStudentProfile();
  if (profile.isLoading) return <SectionLoading lines={4} />;
  if (!profile.data?.id) return <EmptyState title="Not linked" message="Your student profile is not linked yet." />;
  return <StudentReportView studentId={profile.data.id} studentName={profile.data.name} />;
}
