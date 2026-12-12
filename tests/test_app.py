from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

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
    # Arrange
    expected_status = 307
    expected_location = "/static/index.html"

    # Act
    response = client.get("/", follow_redirects=False)

    # Assert
    assert response.status_code == expected_status
    assert response.headers["location"] == expected_location


def test_root_follow_redirect_returns_index(client):
    response = client.get("/", follow_redirects=True)

    assert response.status_code == 200
    assert "Mergington High School" in response.text


@pytest.mark.parametrize("path", ["index.html", "app.js", "styles.css"])
def test_static_assets_are_available(client, path):
    response = client.get(f"/static/{path}")

    assert response.status_code == 200
    assert response.content


def test_unknown_static_asset_returns_not_found(client):
    response = client.get("/static/does-not-exist.txt")

    assert response.status_code == 404


def test_docs_and_openapi_routes_are_available(client):
    assert client.get("/openapi.json").status_code == 200
    assert client.get("/docs").status_code == 200


def test_get_activities_returns_activity_data(client):
    # Arrange
    expected_activity = "Programming Class"
    expected_participants = [
        "emma@mergington.edu",
        "sophia@mergington.edu",
    ]

    # Act
    response = client.get("/activities")

    # Assert
    assert response.status_code == 200
    assert "Chess Club" in response.json()
    assert response.json()[expected_activity]["participants"] == expected_participants


def test_get_activities_returns_complete_activity_contract(client):
    response = client.get("/activities")

    assert response.status_code == 200
    assert set(response.json()) == {"Chess Club", "Programming Class", "Gym Class"}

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


def test_get_activities_is_reusable_after_signup(client):
    email = "student@mergington.edu"

    signup = client.post(
        "/activities/Chess%20Club/signup",
        params={"email": email},
    )
    response = client.get("/activities")

    assert signup.status_code == 200
    assert email in response.json()["Chess Club"]["participants"]


@pytest.mark.parametrize("method", ["put", "patch", "delete"])
def test_get_activities_rejects_wrong_http_methods(client, method):
    response = client.request(method, "/activities")

    assert response.status_code == 405


def test_signup_for_activity_adds_student(client):
    # Arrange
    activity_name = "Chess Club"
    email = "new.student@mergington.edu"

    # Act
    response = client.post(
        f"/activities/{activity_name}/signup",
        params={"email": email},
    )

    # Assert
    assert response.status_code == 200
    assert response.json() == {
        "message": f"Signed up {email} for {activity_name}"
    }
    assert email in activities[activity_name]["participants"]


@pytest.mark.parametrize(
    ("activity_name", "email"),
    [
        ("Chess Club", "chess.student@mergington.edu"),
        ("Programming Class", "student+coding@mergington.edu"),
        ("Gym Class", "gym_student@mergington.edu"),
    ],
)
def test_signup_succeeds_for_every_seeded_activity(client, activity_name, email):
    response = client.post(
        f"/activities/{quote(activity_name, safe='')}/signup",
        params={"email": email},
    )

    assert response.status_code == 200
    assert response.json() == {
        "message": f"Signed up {email} for {activity_name}",
    }
    assert email in activities[activity_name]["participants"]


def test_signup_accepts_url_encoded_email(client):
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


def test_signup_supports_activity_names_with_slashes(client):
    activity_name = "Drama / Theater"
    activities[activity_name] = {
        "description": "Drama and theater",
        "schedule": "Mondays",
        "max_participants": 10,
        "participants": [],
    }

    response = client.post(
        f"/activities/{quote(activity_name, safe='')}/signup",
        params={"email": "actor@mergington.edu"},
    )

    assert response.status_code == 200
    assert "actor@mergington.edu" in activities[activity_name]["participants"]


def test_signup_for_unknown_activity_returns_not_found(client):
    # Arrange
    activity_name = "Unknown Activity"
    email = "student@mergington.edu"

    # Act
    response = client.post(
        f"/activities/{activity_name}/signup",
        params={"email": email},
    )

    # Assert
    assert response.status_code == 404
    assert response.json() == {"detail": "Activity not found"}


@pytest.mark.parametrize(
    ("params", "expected_status"),
    [
        ({}, 422),
        ({"email": ""}, 422),
        ({"email": "   "}, 422),
        ({"email": "not-an-email"}, 422),
        ({"email": "missing-domain@"}, 422),
        ({"email": "@missing-local.edu"}, 422),
    ],
)
def test_signup_rejects_missing_or_malformed_email(client, params, expected_status):
    response = client.post(
        "/activities/Chess%20Club/signup",
        params=params,
    )

    assert response.status_code == expected_status
    assert activities["Chess Club"]["participants"] == [
        "michael@mergington.edu",
        "daniel@mergington.edu",
    ]


def test_duplicate_signup_is_rejected(client):
    email = "michael@mergington.edu"

    response = client.post(
        "/activities/Chess%20Club/signup",
        params={"email": email},
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Student is already signed up"}
    assert activities["Chess Club"]["participants"].count(email) == 1


def test_duplicate_signup_after_an_earlier_signup_is_rejected(client):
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


def test_activity_accepts_signup_up_to_capacity(client):
    activity_name = "Chess Club"
    activities[activity_name]["participants"] = [
        f"student{i}@mergington.edu" for i in range(11)
    ]

    response = client.post(
        "/activities/Chess%20Club/signup",
        params={"email": "last@mergington.edu"},
    )

    assert response.status_code == 200
    assert len(activities[activity_name]["participants"]) == 12


def test_full_activity_rejects_new_signup(client):
    activity_name = "Chess Club"
    activities[activity_name]["participants"] = [
        f"student{i}@mergington.edu" for i in range(12)
    ]

    response = client.post(
        "/activities/Chess%20Club/signup",
        params={"email": "overflow@mergington.edu"},
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "Activity is full"}
    assert "overflow@mergington.edu" not in activities[activity_name]["participants"]


def test_unknown_activity_is_not_created_by_signup(client):
    before = deepcopy(activities)

    response = client.post(
        "/activities/Unknown%20Activity/signup",
        params={"email": "student@mergington.edu"},
    )

    assert response.status_code == 404
    assert activities == before


def test_fixture_restores_nested_participant_mutations(client):
    assert activities["Chess Club"]["participants"] == [
        "michael@mergington.edu",
        "daniel@mergington.edu",
    ]


def test_concurrent_signups_never_exceed_capacity():
    activity_name = "Concurrent Activity"
    activities[activity_name] = {
        "description": "Concurrency test",
        "schedule": "Anytime",
        "max_participants": 2,
        "participants": [],
    }

    def signup(index):
        with TestClient(app) as thread_client:
            return thread_client.post(
                f"/activities/{quote(activity_name, safe='')}/signup",
                params={"email": f"student{index}@mergington.edu"},
            )

    with ThreadPoolExecutor(max_workers=5) as executor:
        responses = list(executor.map(signup, range(5)))

    assert sum(response.status_code == 200 for response in responses) == 2
    assert sum(response.status_code == 400 for response in responses) == 3
    assert len(activities[activity_name]["participants"]) == 2
