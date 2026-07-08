from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def setup_function() -> None:
    from app.main import service
    from app.service import ReviewerAssignmentService

    app.dependency_overrides.clear()
    import app.main as main_module

    main_module.service = ReviewerAssignmentService()


def test_create_pr_assigns_up_to_two_active_reviewers() -> None:
    response = client.post(
        "/team/add",
        json={
            "team_name": "backend",
            "members": [
                {"user_id": "u1", "username": "Alice", "is_active": True},
                {"user_id": "u2", "username": "Bob", "is_active": True},
                {"user_id": "u3", "username": "Carol", "is_active": False},
                {"user_id": "u4", "username": "Dave", "is_active": True},
            ],
        },
    )
    assert response.status_code == 201

    response = client.post(
        "/pullRequest/create",
        json={
            "pull_request_id": "pr-1",
            "pull_request_name": "Add feature",
            "author_id": "u1",
        },
    )

    assert response.status_code == 201
    reviewers = response.json()["pr"]["assigned_reviewers"]
    assert len(reviewers) == 2
    assert "u1" not in reviewers
    assert "u3" not in reviewers


def test_merge_is_idempotent() -> None:
    client.post(
        "/team/add",
        json={
            "team_name": "backend",
            "members": [
                {"user_id": "u1", "username": "Alice", "is_active": True},
                {"user_id": "u2", "username": "Bob", "is_active": True},
            ],
        },
    )
    client.post(
        "/pullRequest/create",
        json={
            "pull_request_id": "pr-1",
            "pull_request_name": "Add feature",
            "author_id": "u1",
        },
    )

    first_merge = client.post("/pullRequest/merge", json={"pull_request_id": "pr-1"})
    second_merge = client.post("/pullRequest/merge", json={"pull_request_id": "pr-1"})

    assert first_merge.status_code == 200
    assert second_merge.status_code == 200
    assert first_merge.json()["pr"]["status"] == "MERGED"
    assert second_merge.json()["pr"]["status"] == "MERGED"
    assert second_merge.json()["pr"]["mergedAt"] == first_merge.json()["pr"]["mergedAt"]


def test_reassign_uses_reviewer_team_and_fails_when_no_candidates() -> None:
    client.post(
        "/team/add",
        json={
            "team_name": "backend",
            "members": [
                {"user_id": "u1", "username": "Alice", "is_active": True},
                {"user_id": "u2", "username": "Bob", "is_active": True},
                {"user_id": "u3", "username": "Carol", "is_active": True},
            ],
        },
    )
    create_response = client.post(
        "/pullRequest/create",
        json={
            "pull_request_id": "pr-1",
            "pull_request_name": "Add feature",
            "author_id": "u1",
        },
    )
    reviewers = create_response.json()["pr"]["assigned_reviewers"]
    old_reviewer = reviewers[0]

    response = client.post(
        "/pullRequest/reassign",
        json={"pull_request_id": "pr-1", "old_user_id": old_reviewer},
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NO_CANDIDATE"


def test_get_review_returns_assigned_prs() -> None:
    client.post(
        "/team/add",
        json={
            "team_name": "backend",
            "members": [
                {"user_id": "u1", "username": "Alice", "is_active": True},
                {"user_id": "u2", "username": "Bob", "is_active": True},
                {"user_id": "u3", "username": "Carol", "is_active": True},
                {"user_id": "u4", "username": "Dave", "is_active": True},
            ],
        },
    )
    create_response = client.post(
        "/pullRequest/create",
        json={
            "pull_request_id": "pr-1",
            "pull_request_name": "Add feature",
            "author_id": "u1",
        },
    )
    reviewer = create_response.json()["pr"]["assigned_reviewers"][0]

    response = client.get("/users/getReview", params={"user_id": reviewer})

    assert response.status_code == 200
    assert response.json()["pull_requests"][0]["pull_request_id"] == "pr-1"

