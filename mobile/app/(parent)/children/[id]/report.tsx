import React from 'react';
import { useLocalSearchParams } from 'expo-router';
import StudentReportView from '../../../../components/students/StudentReportView';

export default function Screen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  return <StudentReportView studentId={Number(id)} />;
}
