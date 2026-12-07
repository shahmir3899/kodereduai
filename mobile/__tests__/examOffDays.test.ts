import { offDayList } from '../services/examWizard';
import { isAssignmentOff } from '../services/teacherDashboard';

const preview = {
  between: [{ date: '2026-12-08', sections: ['Class 1'] }],
  after: [{ date: '2026-12-12', sections: ['Class 1'] }, { date: '2026-12-08', sections: ['Class 5'] }],
  suggested: true,
};

describe('exam off days', () => {
  it('lists the days between papers', () => {
    expect(offDayList(preview, false)).toEqual([{ date: '2026-12-08', sections: ['Class 1'] }]);
    expect(offDayList(undefined, true)).toEqual([]);
  });
  it('adds finished classes on the same row when asked', () => {
    expect(offDayList(preview, true)).toEqual([
      { date: '2026-12-08', sections: ['Class 1', 'Class 5'] }, { date: '2026-12-12', sections: ['Class 1'] },
    ]);
  });
  it('knows which of a teacher\'s classes is off', () => {
    const day = { off_class_ids: [1], off_session_class_ids: [15] };
    expect(isAssignmentOff({ class_obj: 1, session_class: 10 }, day)).toBe(true);
    expect(isAssignmentOff({ class_obj: 5, session_class: 15 }, day)).toBe(true);
    expect(isAssignmentOff({ class_obj: 5, session_class: 22 }, day)).toBe(false);
    expect(isAssignmentOff({ class_obj: 1, session_class: 10 }, null)).toBe(false);
  });
});
