"""
Who may read a student's bus position and journeys (Student/Parent plan, Session 1).

Every one of these addresses used to accept any logged-in account.

Run:
    cd backend
    pytest tests/test_transport_tracking_privacy.py
"""

import pytest

P = "PTTP_"

TRACK_URLS = (
    "/api/transport/route-journey/track/{id}/",
    "/api/transport/journey/track/{id}/",
    "/api/transport/journey/history/{id}/",
)
HISTORY = "/api/transport/route-journey/history/"


def _user(seed_data, name, role):
    from schools.models import UserSchoolMembership
    from users.models import User

    school = seed_data["school_a"]
    user = User.objects.create_user(
        username=f"{P}{name}", email=f"{P}{name}@test.com", password=seed_data["password"],
        role=role, school=school, organization=seed_data["org"],
    )
    UserSchoolMembership.objects.create(user=user, school=school, role=role, is_default=True)
    return user


@pytest.fixture
def bus(seed_data, api):
    """One child on a running bus, with a family of their own and a stranger family."""
    from parents.models import ParentChild, ParentProfile
    from students.models import StudentProfile
    from transport.models import RouteJourney, StudentJourney, TransportAssignment, TransportRoute, TransportStop

    school = seed_data["school_a"]
    child, other = seed_data["students"][:2]
    tokens = dict(seed_data["tokens"])
    login = api.login

    for name, student in (("parent", child), ("other_parent", other)):
        profile = ParentProfile.objects.create(user=_user(seed_data, name, "PARENT"), phone="+923001110000")
        ParentChild.objects.create(parent=profile, student=student, school=school, relation="FATHER")
        tokens[name] = login(f"{P}{name}")
    for name, student in (("student", child), ("other_student", other)):
        StudentProfile.objects.create(user=_user(seed_data, name, "STUDENT"), student=student, school=school)
        tokens[name] = login(f"{P}{name}")
    driver = _user(seed_data, "driver", "DRIVER")
    tokens["driver"] = login(f"{P}driver")
    assert all(tokens.values())

    route = TransportRoute.objects.create(
        school=school, name=f"{P}Route", start_location="Gate", end_location="Colony",
        distance_km=5, estimated_duration_minutes=20,
    )
    stop = TransportStop.objects.create(
        route=route, name=f"{P}Stop", address="Main Road", stop_order=1, pickup_time="07:30", drop_time="14:30",
    )
    TransportAssignment.objects.create(
        school=school, student=child, route=route, stop=stop, academic_year=seed_data["academic_year"],
    )
    route_journey = RouteJourney.objects.create(school=school, route=route, driver=driver, journey_type="TO_SCHOOL")
    journey = StudentJourney.objects.create(
        school=school, student=child, journey_type="TO_SCHOOL",
        start_latitude="31.520400", start_longitude="74.358700",
    )
    return {"child": child, "journey": journey, "route_journey": route_journey, "driver": driver, "tokens": tokens}


@pytest.mark.django_db
@pytest.mark.phase14
class TestTrackingPrivacy:

    def test_family_and_school_admins_can_track(self, seed_data, api, bus):
        for who in ("parent", "student", "admin", "principal"):
            for url in TRACK_URLS:
                resp = api.get(url.format(id=bus["child"].id), bus["tokens"][who], seed_data["SID_A"])
                assert resp.status_code == 200, (who, url, resp.content[:200])
                body = resp.json()
                assert body["active"] if "track" in url else len(body) == 1

    def test_everyone_else_is_refused(self, seed_data, api, bus):
        for who in ("other_parent", "other_student", "teacher", "manager", "staff", "driver"):
            for url in TRACK_URLS:
                resp = api.get(url.format(id=bus["child"].id), bus["tokens"][who], seed_data["SID_A"])
                assert resp.status_code == 403, (who, url)

    def test_another_schools_admin_is_refused(self, seed_data, api, bus):
        # With their own school in the header, and while claiming the child's school.
        for sid in (seed_data["SID_B"], seed_data["SID_A"]):
            for url in TRACK_URLS:
                resp = api.get(url.format(id=bus["child"].id), bus["tokens"]["admin_b"], sid)
                assert resp.status_code == 403, (sid, url)

    def test_unknown_student_is_refused(self, seed_data, api, bus):
        for url in TRACK_URLS:
            assert api.get(url.format(id=99999999), bus["tokens"]["parent"], seed_data["SID_A"]).status_code == 403

    def test_position_update_needs_access_to_the_journey(self, seed_data, api, bus):
        ping = {"journey_id": bus["journey"].id, "latitude": 31.52, "longitude": 74.36, "accuracy": 5}
        url = "/api/transport/journey/update/"
        for who in ("other_parent", "other_student", "teacher", "admin_b"):
            assert api.post(url, ping, bus["tokens"][who], seed_data["SID_A"]).status_code == 403, who
        assert bus["journey"].locations.count() == 0
        assert api.post(url, ping, bus["tokens"]["student"], seed_data["SID_A"]).status_code == 200
        assert bus["journey"].locations.count() == 1

    def test_bus_position_comes_only_from_its_driver_or_an_admin(self, seed_data, api, bus):
        journey = bus["route_journey"]
        ping = {"journey_id": journey.id, "latitude": 31.52, "longitude": 74.36, "accuracy": 5}
        url = "/api/transport/route-journey/update/"
        for who in ("parent", "student", "other_parent", "teacher", "manager", "staff", "admin_b"):
            assert api.post(url, ping, bus["tokens"][who], seed_data["SID_A"]).status_code == 403, who
        assert journey.locations.count() == 0
        for who in ("driver", "admin", "principal"):
            assert api.post(url, ping, bus["tokens"][who], seed_data["SID_A"]).status_code == 200, who
        assert journey.locations.count() == 3

    def test_route_driver_can_join_a_trip_an_admin_started(self, seed_data, api, bus):
        from transport.models import TransportVehicle

        journey = bus["route_journey"]
        journey.driver = seed_data["users"]["admin"]
        journey.save(update_fields=["driver"])
        ping = {"journey_id": journey.id, "latitude": 31.52, "longitude": 74.36, "accuracy": 5}
        url = "/api/transport/route-journey/update/"
        # A driver of this school, but not of this route.
        assert api.post(url, ping, bus["tokens"]["driver"], seed_data["SID_A"]).status_code == 403
        TransportVehicle.objects.create(
            school=seed_data["school_a"], vehicle_number=f"{P}BUS", vehicle_type="BUS", capacity=40,
            driver_name="Driver", driver_phone="03001110000", driver_user=bus["driver"], assigned_route=journey.route,
        )
        assert api.post(url, ping, bus["tokens"]["driver"], seed_data["SID_A"]).status_code == 200

    def test_route_history_is_for_admins_and_drivers(self, seed_data, api, bus):
        for who in ("admin", "principal", "driver"):
            resp = api.get(HISTORY, bus["tokens"][who], seed_data["SID_A"])
            assert resp.status_code == 200 and len(resp.json()) == 1, who
        for who in ("parent", "student", "teacher", "manager", "staff"):
            assert api.get(HISTORY, bus["tokens"][who], seed_data["SID_A"]).status_code == 403, who

    def test_route_history_school_cannot_be_chosen_by_parameter(self, seed_data, api_client, bus):
        # No X-School-ID header: the school then comes from the address itself.
        resp = api_client.get(
            f"{HISTORY}?school_id={seed_data['SID_A']}",
            HTTP_AUTHORIZATION=f"Bearer {bus['tokens']['admin_b']}",
        )
        assert resp.status_code == 403
