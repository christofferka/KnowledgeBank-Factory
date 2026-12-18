import sqlite3

import pytest


def _insert(db_path, title="Original", content="Original content",
            created_at="2024-01-01 12:00:00"):
    with sqlite3.connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO articles (title, content, created_at) VALUES (?, ?, ?)",
            (title, content, created_at),
        )
        conn.commit()
        return cur.lastrowid


def _rows(db_path):
    with sqlite3.connect(db_path) as conn:
        return conn.execute(
            "SELECT id, title, content, created_at FROM articles ORDER BY id"
        ).fetchall()


# --- Overview actions ---------------------------------------------------

def test_overview_shows_edit_and_delete_actions(client, db_path):
    article_id = _insert(db_path)
    body = client.get("/articles").data.decode()
    assert f'href="/articles/{article_id}/edit"' in body
    assert f'action="/articles/{article_id}/delete"' in body
    assert "Edit" in body and "Delete" in body


def test_delete_form_uses_post_and_js_confirm(client, db_path):
    _insert(db_path)
    body = client.get("/articles").data.decode()
    assert 'method="post"' in body
    assert "return confirm(" in body


# --- Edit form ----------------------------------------------------------

def test_edit_form_is_prefilled(client, db_path):
    article_id = _insert(db_path, title="My title", content="My content")
    response = client.get(f"/articles/{article_id}/edit")
    assert response.status_code == 200
    body = response.data.decode()
    assert 'value="My title"' in body
    assert ">My content</textarea>" in body
    assert f'action="/articles/{article_id}/edit"' in body


def test_edit_form_escapes_html(client, db_path):
    article_id = _insert(db_path, title='"><b>x', content="<script>x</script>")
    body = client.get(f"/articles/{article_id}/edit").data.decode()
    assert "<script>x" not in body
    assert '"><b>x' not in body


# --- Successful update --------------------------------------------------

def test_update_changes_title_and_content_only(client, db_path):
    article_id = _insert(db_path)
    response = client.post(
        f"/articles/{article_id}/edit",
        data={"title": "  New title ", "content": " New content "},
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/articles")

    assert _rows(db_path) == [
        (article_id, "New title", "New content", "2024-01-01 12:00:00")
    ]

    overview = client.get("/articles").data.decode()
    assert "New title" in overview
    assert "Original" not in overview


def test_update_only_affects_target_article(client, db_path):
    first = _insert(db_path, title="First")
    second = _insert(db_path, title="Second")
    client.post(f"/articles/{first}/edit",
                data={"title": "Changed", "content": "C"})
    rows = {row[0]: row[1] for row in _rows(db_path)}
    assert rows == {first: "Changed", second: "Second"}


# --- Rejected update ----------------------------------------------------

@pytest.mark.parametrize(
    "title, content, message",
    [
        ("", "Body", "Title is required."),
        ("   ", "Body", "Title is required."),
        ("Title", "", "Content is required."),
        ("Title", "\n\t ", "Content is required."),
        ("a" * 201, "Body", "Title must be at most 200 characters."),
    ],
)
def test_invalid_update_is_rejected(client, db_path, title, content, message):
    article_id = _insert(db_path)
    before = _rows(db_path)

    response = client.post(
        f"/articles/{article_id}/edit",
        data={"title": title, "content": content},
    )

    assert response.status_code == 400
    body = response.data.decode()
    assert "<form" in body
    assert message in body
    assert _rows(db_path) == before


def test_title_of_exactly_200_chars_accepted_on_update(client, db_path):
    article_id = _insert(db_path)
    response = client.post(
        f"/articles/{article_id}/edit",
        data={"title": "a" * 200, "content": "Body"},
    )
    assert response.status_code == 302
    assert _rows(db_path)[0][1] == "a" * 200


# --- Delete -------------------------------------------------------------

def test_get_on_delete_does_not_delete(client, db_path):
    article_id = _insert(db_path)
    response = client.get(f"/articles/{article_id}/delete")
    assert response.status_code == 405
    assert len(_rows(db_path)) == 1


def test_post_delete_removes_article(client, db_path):
    keep = _insert(db_path, title="Keep me")
    remove = _insert(db_path, title="Remove me")

    response = client.post(f"/articles/{remove}/delete")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/articles")

    assert [row[0] for row in _rows(db_path)] == [keep]
    overview = client.get("/articles").data.decode()
    assert "Keep me" in overview
    assert "Remove me" not in overview


# --- Non-existent articles ----------------------------------------------

def test_edit_form_for_missing_article_returns_404(client):
    assert client.get("/articles/999/edit").status_code == 404


def test_update_missing_article_returns_404(client, db_path):
    response = client.post(
        "/articles/999/edit", data={"title": "T", "content": "C"}
    )
    assert response.status_code == 404
    assert _rows(db_path) == []


def test_delete_missing_article_returns_404(client):
    assert client.post("/articles/999/delete").status_code == 404


def test_non_numeric_id_returns_404(client):
    assert client.get("/articles/abc/edit").status_code == 404
    assert client.post("/articles/abc/delete").status_code == 404


# --- Regression ---------------------------------------------------------

def test_create_and_list_still_work(client, db_path):
    response = client.post("/articles", data={"title": "Hello", "content": "World"})
    assert response.status_code == 302
    overview = client.get("/articles").data.decode()
    assert "Hello" in overview and "World" in overview
    assert client.get("/articles/new").status_code == 200
