def test_create_user(client):
    response = client.post(
        "/users",  # ඔයාගේ Route එක (උදා: /users හෝ /register)
        json={"username": "testuser", "email": "testuser@example.com", "password": "password123"}
    )
    assert response.status_code in [200, 201]
    assert "id" in response.json()

def _auth_headers(client):
    client.post("/users/", json={
        "username": "testuser",
        "email": "testuser@example.com",
        "password": "password123",
    })
    login = client.post("/login", data={"username": "testuser", "password": "password123"})
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}

def test_create_category(client):
    response = client.post(
        "/categories",
        json={"name": "Work"},
        headers=_auth_headers(client),
    )
    assert response.status_code in [200, 201]
    assert response.json()["name"] == "Work"

def test_create_task(client):
    # this one assumes that a user and category already exist with IDs 1. You may need to adjust this based on your test setup.
    response = client.post(
        "/tasks",
        json={
            "title": "Test Task", 
            "description": "Testing automated scripts", 
            "status": "todo"
        },
        headers=_auth_headers(client),
    )
    assert response.status_code in [200, 201]
    assert response.json()["title"] == "Test Task"