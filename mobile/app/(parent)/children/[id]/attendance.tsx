import React from 'react';
import { useLocalSearchParams } from 'expo-router';
import { AttendanceView } from '../../../../components/student/StudentAttendanceScreen';
import { useChildAttendance } from '../../../../hooks/useParent';

// A stable module-level hook, as the view calls it on every render.
function useChildMonth(year: number, month: number) {
  const { id } = useLocalSearchParams<{ id: string }>();
  return useChildAttendance(Number(id), year, month);
}

export default function Screen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  return <AttendanceView useMonth={useChildMonth} studentId={Number(id)} />;
}
