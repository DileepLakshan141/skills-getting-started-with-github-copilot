from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from src.app import activities, app


@pytest.fixture(autouse=True)
def reset_activities():
    original_activities = deepcopy(activities)
    try:
        yield
    finally:
        activities.clear()
        activities.update(original_activities)


@pytest.fixture
def client():
    return TestClient(app)


def test_root_redirects_to_static_index(client):
    response = client.get("/", follow_redirects=False)

    assert response.status_code == 307
    assert response.headers["location"] == "/static/index.html"


def test_root_redirect_can_be_followed(client):
    response = client.get("/", follow_redirects=True)

    assert response.status_code == 200
    assert "Mergington High School" in response.text


@pytest.mark.parametrize("path", ["index.html", "app.js", "styles.css"])
def test_static_assets_are_available(client, path):
    response = client.get(f"/static/{path}")

    assert response.status_code == 200
    assert response.content


def test_unknown_static_asset_returns_not_found(client):
    response = client.get("/static/missing.txt")

    assert response.status_code == 404


def test_openapi_and_docs_routes_are_available(client):
    assert client.get("/openapi.json").status_code == 200
    assert client.get("/docs").status_code == 200


def test_get_activities_returns_activity_data(client):
    response = client.get("/activities")

    assert response.status_code == 200
    assert "Chess Club" in response.json()
    assert "Programming Class" in response.json()
    assert response.json()["Programming Class"]["participants"] == [
        "emma@mergington.edu",
        "sophia@mergington.edu",
    ]


def test_get_activities_returns_complete_contract(client):
    response = client.get("/activities")

    assert response.status_code == 200
    for details in response.json().values():
        assert set(details) == {
            "description",
            "schedule",
            "max_participants",
            "participants",
        }
        assert isinstance(details["description"], str)
        assert isinstance(details["schedule"], str)
        assert isinstance(details["max_participants"], int)
        assert isinstance(details["participants"], list)


def test_get_activities_does_not_mutate_state(client):
    before = deepcopy(activities)

    response = client.get("/activities")

    assert response.status_code == 200
    assert activities == before


@pytest.mark.parametrize("method", ["put", "patch", "delete"])
def test_get_activities_rejects_wrong_http_methods(client, method):
    response = client.request(method, "/activities")

    assert response.status_code == 405


@pytest.mark.parametrize(
    ("activity_name", "email"),
    [
        ("Chess Club", "chess.student@mergington.edu"),
        ("Programming Class", "student+coding@mergington.edu"),
        ("Gym Class", "gym_student@mergington.edu"),
        ("Soccer Team", "soccer@mergington.edu"),
    ],
)
def test_signup_for_activity_adds_student(client, activity_name, email):
    response = client.post(
        f"/activities/{activity_name}/signup",
        params={"email": email},
    )

    assert response.status_code == 200
    assert response.json() == {
        "message": f"Signed up {email} for {activity_name}"
    }
    assert email in activities[activity_name]["participants"]


def test_signup_accepts_plus_addressed_email(client):
    email = "student+club@mergington.edu"

    response = client.post(
        "/activities/Chess%20Club/signup",
        params={"email": email},
    )

    assert response.status_code == 200
    assert email in activities["Chess Club"]["participants"]


def test_signup_does_not_modify_other_activities(client):
    before = deepcopy(activities)
    email = "isolated@mergington.edu"

    response = client.post(
        "/activities/Chess%20Club/signup",
        params={"email": email},
    )

    assert response.status_code == 200
    before["Chess Club"]["participants"].append(email)
    assert activities == before


def test_signup_for_unknown_activity_returns_not_found(client):
    response = client.post(
        "/activities/Unknown%20Activity/signup",
        params={"email": "student@mergington.edu"},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Activity not found"}


def test_signup_without_email_returns_validation_error(client):
    response = client.post("/activities/Chess%20Club/signup")

    assert response.status_code == 422
    assert not any(
        "new.student@mergington.edu" in participants
        for participants in (
            activity["participants"] for activity in activities.values()
        )
    )


def test_duplicate_signup_is_rejected(client):
    email = "michael@mergington.edu"

    response = client.post(
        "/activities/Chess%20Club/signup",
        params={"email": email},
    )

    assert response.status_code == 400
    assert response.json() == {
        "detail": "Student already signed up for this activity"
    }
    assert activities["Chess Club"]["participants"].count(email) == 1


def test_second_signup_with_new_email_is_accepted(client):
    email = "repeat@mergington.edu"

    first = client.post(
        "/activities/Chess%20Club/signup",
        params={"email": email},
    )
    second = client.post(
        "/activities/Chess%20Club/signup",
        params={"email": email},
    )

    assert first.status_code == 200
    assert second.status_code == 400
    assert activities["Chess Club"]["participants"].count(email) == 1


def test_unregister_existing_participant(client):
    email = "michael@mergington.edu"

    response = client.delete(
        "/activities/Chess%20Club/participants",
        params={"email": email},
    )

    assert response.status_code == 200
    assert response.json() == {
        "message": f"Unregistered {email} from Chess Club"
    }
    assert email not in activities["Chess Club"]["participants"]


def test_unregister_unknown_activity_returns_not_found(client):
    response = client.delete(
        "/activities/Unknown%20Activity/participants",
        params={"email": "student@mergington.edu"},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Activity not found"}


def test_unregister_missing_participant_returns_not_found(client):
    response = client.delete(
        "/activities/Chess%20Club/participants",
        params={"email": "missing@mergington.edu"},
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Student is not signed up for this activity"
    }


def test_unregister_without_email_returns_validation_error(client):
    before = deepcopy(activities)

    response = client.delete(
        "/activities/Chess%20Club/participants",
    )

    assert response.status_code == 422
    assert activities == before


def test_fixture_restores_nested_participant_mutations(client):
    assert activities["Chess Club"]["participants"] == [
        "michael@mergington.edu",
        "daniel@mergington.edu",
    ]
