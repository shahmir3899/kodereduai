import { render, screen } from '@testing-library/react'
import { describe, it, expect } from 'vitest'
import AttendanceBreakdown from '../AttendanceBreakdown'

describe('AttendanceBreakdown', () => {
  it('shows all four states with their counts', () => {
    render(<AttendanceBreakdown report={{ total_students: 230, present_count: 216, leave_count: 2, absent_count: 12, not_marked_count: 0 }} />)
    expect(screen.getByText('Present: 216')).toBeTruthy()
    expect(screen.getByText('On Leave: 2')).toBeTruthy()
    expect(screen.getByText('Absent: 12')).toBeTruthy()
    expect(screen.getByText('Not marked: 0')).toBeTruthy()
    expect(screen.getByText('216/230')).toBeTruthy()
    expect(screen.queryByText(/Off:/)).toBeNull()
  })

  it('measures against the students whose class has school, and names the classes off', () => {
    render(<AttendanceBreakdown report={{
      total_students: 232, expected_count: 142, off_count: 90, present_count: 70, leave_count: 0, absent_count: 1, not_marked_count: 71,
      off_classes: [{ reason: 'Exam Break', classes: ['Class 1', 'Class 2'] }],
    }} />)
    expect(screen.getByText('70/142')).toBeTruthy()
    expect(screen.getByText('Off: 90')).toBeTruthy()
    expect(screen.getByText('Classes off: Class 1, Class 2 (Exam Break)')).toBeTruthy()
  })

  it('says all classes are off instead of 0/0', () => {
    render(<AttendanceBreakdown report={{ total_students: 10, expected_count: 0, off_count: 10, off_classes: [] }} />)
    expect(screen.getByText('All classes are off.')).toBeTruthy()
    expect(screen.queryByText('0/0')).toBeNull()
  })

  it('treats a payload without the new fields as zero, not NaN', () => {
    render(<AttendanceBreakdown report={{ total_students: 10, present_count: 10, absent_count: 0 }} />)
    expect(screen.getByText('On Leave: 0')).toBeTruthy()
    expect(screen.getByText('Not marked: 0')).toBeTruthy()
  })
})
