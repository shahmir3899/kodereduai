import React from 'react';
import { useLocalSearchParams } from 'expo-router';
import ExamWizardScreen from '../../components/exams/ExamWizardScreen';

// This tab stays mounted, so the key starts a fresh form when going from an exam to a test.
export default function Screen() {
  const kind = useLocalSearchParams<{ kind?: string }>().kind === 'test' ? 'test' : 'exam';
  return <ExamWizardScreen key={kind} kind={kind} />;
}
