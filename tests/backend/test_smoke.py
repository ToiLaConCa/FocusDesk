def test_bootstrap(client):
    response = client.get("/api/bootstrap")
    assert response.status_code == 200
    data = response.json()
    assert "user_id" in data
    assert "streak" in data
    assert "daily_gen_limit" in data
    assert "daily_gen_used" in data
    assert "subject_count" in data


def test_subjects_crud(client):
    # Create subject
    create_payload = {
        "name": "Toán rời rạc",
        "description": "Lý thuyết đồ thị và tổ hợp",
        "icon": "📐",
        "color": "#10b981",
    }
    res = client.post("/api/subjects", json=create_payload)
    assert res.status_code == 200
    created = res.json()
    subject_id = created["id"]
    assert created["name"] == "Toán rời rạc"

    # Get subjects
    list_res = client.get("/api/subjects")
    assert list_res.status_code == 200
    subjects = list_res.json()
    assert any(s["id"] == subject_id for s in subjects)

    # Delete subject
    del_res = client.delete(f"/api/subjects/{subject_id}")
    assert del_res.status_code == 200
    assert del_res.json()["ok"] is True


def test_settings_update(client):
    res = client.put("/api/settings", json={"daily_gen_limit": 30, "questions_per_session": 15})
    assert res.status_code == 200
    updated = res.json()
    assert updated["daily_gen_limit"] == 30
    assert updated["questions_per_session"] == 15


def test_notes_flow(client):
    # Create a subject first
    subj_res = client.post("/api/subjects", json={"name": "Vật lý", "icon": "⚡", "color": "#f59e0b"})
    assert subj_res.status_code == 200
    subj_id = subj_res.json()["id"]

    # Create note
    note_payload = {
        "subject_id": subj_id,
        "title": "Định luật Newton",
        "content_md": "# Ba định luật\n1. Quán tính\n2. F = ma\n3. Phản lực",
    }
    res = client.post("/api/notes", json=note_payload)
    assert res.status_code == 200
    note = res.json()
    assert note["title"] == "Định luật Newton"

    # List notes
    notes_res = client.get(f"/api/notes?subject_id={subj_id}")
    assert notes_res.status_code == 200
    notes = notes_res.json()
    assert len(notes) >= 1
    assert any(n["id"] == note["id"] for n in notes)
