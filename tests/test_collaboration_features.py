from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.database import Base, get_db


engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def setup_app():
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    def override_get_db():
        yield db
    app.dependency_overrides[get_db] = override_get_db
    return db, TestClient(app)


def register_and_login(client, username):
    response = client.post("/users/", json={
        "username": username,
        "email": f"{username}@example.com",
        "password": "password123",
    })
    assert response.status_code == 201
    login = client.post("/login", data={"username": username, "password": "password123"})
    assert login.status_code == 200
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_status_subtasks_comments_and_authorization():
    Base.metadata.drop_all(bind=engine)
    db, client = setup_app()
    headers = register_and_login(client, "statususer")

    task = client.post("/tasks/", headers=headers, json={"title": "Kanban task"}).json()
    changed = client.patch(f"/tasks/{task['id']}/status", headers=headers,
                           json={"status": "in_progress"})
    assert changed.status_code == 200
    assert changed.json()["status"] == "in_progress"

    subtask = client.post(f"/tasks/{task['id']}/subtasks", headers=headers,
                          json={"title": "One step"}).json()
    updated = client.put(f"/tasks/{task['id']}/subtasks/{subtask['id']}",
                         headers=headers, json={"is_completed": True})
    assert updated.status_code == 200
    task = client.get(f"/tasks/{task['id']}", headers=headers).json()
    assert task["subtask_progress"] == 100

    comment = client.post(f"/tasks/{task['id']}/comments", headers=headers,
                          json={"content": "Looks good"}).json()
    assert comment["author_id"] == task["owner_id"]
    assert client.put(f"/tasks/{task['id']}/comments/{comment['id']}",
                      headers=headers, json={"content": "Edited"}).status_code == 200

    foreign_headers = register_and_login(client, "foreign")
    assert client.get(f"/tasks/{task['id']}/subtasks", headers=foreign_headers).status_code == 404
    assert client.delete(f"/tasks/{task['id']}/comments/{comment['id']}",
                         headers=foreign_headers).status_code == 404
    db.close()


def test_project_team_invitation_assignment_and_time_timer():
    Base.metadata.drop_all(bind=engine)
    db, client = setup_app()
    owner_headers = register_and_login(client, "teamowner")

    team = client.post("/teams/", headers=owner_headers,
                       json={"name": "Platform"}).json()
    member_headers = register_and_login(client, "teammember")
    member = client.get("/users/me", headers=member_headers).json()

    invitation = client.post(f"/teams/{team['id']}/invitations", headers=owner_headers,
                             json={"invitee_id": member["id"], "role": "member"}).json()
    accepted = client.post(f"/teams/invitations/{invitation['token']}/accept",
                           headers=member_headers)
    assert accepted.status_code == 200

    project = client.post("/projects/", headers=owner_headers,
                          json={"name": "Migration", "team_id": team["id"]}).json()
    task = client.post("/tasks/", headers=owner_headers, json={
        "title": "Shared task",
        "team_id": team["id"],
        "project_id": project["id"],
        "assignee_id": member["id"],
    })
    assert task.status_code == 201

    started = client.post(f"/tasks/{task.json()['id']}/time/start", headers=member_headers)
    assert started.status_code == 201
    duplicate = client.post(f"/tasks/{task.json()['id']}/time/start", headers=member_headers)
    assert duplicate.status_code == 409
    stopped = client.post(f"/tasks/{task.json()['id']}/time/stop", headers=member_headers)
    assert stopped.status_code == 200
    history = client.get(f"/tasks/{task.json()['id']}/time/history", headers=member_headers)
    assert history.status_code == 200
    assert history.json()["total_seconds"] >= 0
    db.close()


def test_attachment_upload_download_and_notification_read():
    Base.metadata.drop_all(bind=engine)
    db, client = setup_app()
    headers = register_and_login(client, "attachmentuser")
    task = client.post("/tasks/", headers=headers, json={"title": "Attachment task"}).json()

    upload = client.post(f"/tasks/{task['id']}/attachments", headers=headers,
                         files={"file": ("test.pdf", b"%PDF-1.4 test", "application/pdf")})
    assert upload.status_code == 201
    download = client.get(f"/tasks/{task['id']}/attachments/{upload.json()['id']}",
                          headers=headers)
    assert download.status_code == 200

    notifications = client.get("/notifications/unread-count", headers=headers)
    assert notifications.status_code == 200
    assert client.post("/notifications/read-all", headers=headers).status_code == 200
    db.close()
