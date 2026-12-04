"""
On-screen student progress report (GET /api/reports/student-report/) and the
parent/student PDF download: each role may see only the students it should.
"""
import uuid

import pytest

from parents.models import ParentChild, ParentProfile
from schools.models import UserSchoolMembership
from students.models import StudentProfile
from users.models import User

URL = '/api/reports/student-report/'
PDF_URL = '/api/reports/generate-instant/'


def _portal_user(seed_data, api, role):
    uid = uuid.uuid4().hex[:6]
    username = f"{seed_data['prefix']}rpt_{role.lower()}_{uid}"
    user = User.objects.create_user(
        username=username, email=f'{username}@test.com', password=seed_data['password'],
        role='STAFF', school=seed_data['school_a'], organization=seed_data['org'],
    )
    UserSchoolMembership.objects.create(user=user, school=seed_data['school_a'], role=role, is_default=True)
    return user, username


@pytest.fixture
def parent_of_first(seed_data, api):
    user, username = _portal_user(seed_data, api, UserSchoolMembership.Role.PARENT)
    profile = ParentProfile.objects.create(user=user, phone='03000000000')
    ParentChild.objects.create(parent=profile, student=seed_data['students'][0],
                               school=seed_data['school_a'], relation='FATHER')
    return api.login(username)


@pytest.fixture
def student_first(seed_data, api):
    user, username = _portal_user(seed_data, api, UserSchoolMembership.Role.STUDENT)
    StudentProfile.objects.create(user=user, student=seed_data['students'][0], school=seed_data['school_a'])
    return api.login(username)


def _get(api, token, seed_data, student):
    return api.get(f'{URL}?student_id={student.id}', token, seed_data['SID_A'])


@pytest.mark.django_db
class TestStudentReportView:
    def test_admin_sees_report(self, seed_data, api):
        resp = _get(api, seed_data['tokens']['admin'], seed_data, seed_data['students'][0])
        assert resp.status_code == 200, resp.content
        body = resp.json()
        assert body['student_id'] == seed_data['students'][0].id
        assert 'photo_bytes' not in body and 'skills_ratings' in body

    def test_parent_sees_own_child_only(self, seed_data, api, parent_of_first):
        assert _get(api, parent_of_first, seed_data, seed_data['students'][0]).status_code == 200
        assert _get(api, parent_of_first, seed_data, seed_data['students'][1]).status_code == 403

    def test_student_sees_self_only(self, seed_data, api, student_first):
        assert _get(api, student_first, seed_data, seed_data['students'][0]).status_code == 200
        assert _get(api, student_first, seed_data, seed_data['students'][1]).status_code == 403

    def test_staff_role_refused(self, seed_data, api):
        assert _get(api, seed_data['tokens']['staff'], seed_data, seed_data['students'][0]).status_code == 403

    def test_parent_pdf_own_child_only(self, seed_data, api, parent_of_first):
        def pdf(student):
            return api.post(PDF_URL, {'report_type': 'STUDENT_COMPREHENSIVE', 'format': 'PDF',
                                      'parameters': {'student_id': student.id}},
                            parent_of_first, seed_data['SID_A'])
        assert pdf(seed_data['students'][1]).status_code == 403
        assert pdf(seed_data['students'][0]).status_code == 200

    def test_parent_cannot_get_other_report_types(self, seed_data, api, parent_of_first):
        resp = api.post(PDF_URL, {'report_type': 'FEE_DEFAULTERS', 'format': 'PDF', 'parameters': {}},
                        parent_of_first, seed_data['SID_A'])
        assert resp.status_code == 403
