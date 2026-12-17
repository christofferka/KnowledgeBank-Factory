import sqlite3


def _articles(db_path):
    with sqlite3.connect(db_path) as conn:
        return conn.execute(
            "SELECT id, title, content FROM articles ORDER BY id"
        ).fetchall()


def test_new_article_form_renders(client):
    response = client.get("/articles/new")
    assert response.status_code == 200
    body = response.data.decode()
    assert 'name="title"' in body
    assert 'name="content"' in body
    assert "<textarea" in body
    assert "<form" in body


def test_new_article_form_links_to_overview(client):
    response = client.get("/articles/new")
    assert b"/articles" in response.data


def test_overview_links_to_new_article_form(client):
    response = client.get("/articles")
    assert response.status_code == 200
    assert b"/articles/new" in response.data


def test_overview_empty(client, db_path):
    response = client.get("/articles")
    assert response.status_code == 200
    assert b"No articles" in response.data


def test_create_article_redirects_to_overview(client):
    response = client.post(
        "/articles", data={"title": "Hello", "content": "World"}
    )
    assert response.status_code == 302
    assert "/articles" in response.headers["Location"]


def test_create_article_persists_row(client, db_path):
    client.post("/articles", data={"title": "T1", "content": "Body 1"})
    rows = _articles(db_path)
    assert len(rows) == 1
    assert rows[0][1] == "T1"
    assert rows[0][2] == "Body 1"


def test_overview_shows_created_articles_newest_first(client, db_path):
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO articles (title, content, created_at) "
            "VALUES (?, ?, '2024-01-01 00:00:00')",
            ("Older", "Older content"),
        )
        conn.execute(
            "INSERT INTO articles (title, content, created_at) "
            "VALUES (?, ?, '2024-06-01 00:00:00')",
            ("Newer", "Newer content"),
        )
        conn.commit()

    response = client.get("/articles")
    body = response.data.decode()
    assert "Older" in body
    assert "Newer" in body
    assert body.index("Newer") < body.index("Older")


def test_overview_truncates_content_to_150_chars(client, db_path):
    long_content = "x" * 300
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO articles (title, content) VALUES (?, ?)",
            ("Long", long_content),
        )
        conn.commit()

    response = client.get("/articles")
    body = response.data.decode()
    assert "x" * 150 in body
    assert "x" * 151 not in body


def test_empty_title_rejected(client, db_path):
    response = client.post("/articles", data={"title": "", "content": "Body"})
    assert response.status_code == 400
    assert b"<form" in response.data
    assert _articles(db_path) == []


def test_whitespace_title_rejected(client, db_path):
    response = client.post(
        "/articles", data={"title": "   ", "content": "Body"}
    )
    assert response.status_code == 400
    assert _articles(db_path) == []


def test_empty_content_rejected(client, db_path):
    response = client.post(
        "/articles", data={"title": "Title", "content": ""}
    )
    assert response.status_code == 400
    assert _articles(db_path) == []


def test_whitespace_content_rejected(client, db_path):
    response = client.post(
        "/articles", data={"title": "Title", "content": "\n\t  "}
    )
    assert response.status_code == 400
    assert _articles(db_path) == []


def test_title_exceeding_200_chars_rejected(client, db_path):
    response = client.post(
        "/articles",
        data={"title": "a" * 201, "content": "Body"},
    )
    assert response.status_code == 400
    assert _articles(db_path) == []


def test_title_exactly_200_chars_accepted(client, db_path):
    response = client.post(
        "/articles",
        data={"title": "a" * 200, "content": "Body"},
    )
    assert response.status_code == 302
    rows = _articles(db_path)
    assert len(rows) == 1
    assert rows[0][1] == "a" * 200


def test_html_in_content_is_escaped_on_overview(client, db_path):
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO articles (title, content) VALUES (?, ?)",
            ("<b>Title</b>", "<script>alert('x')</script>"),
        )
        conn.commit()

    response = client.get("/articles")
    body = response.data.decode()
    assert "<script>alert" not in body
    assert "&lt;script&gt;" in body
    assert "&lt;b&gt;Title&lt;/b&gt;" in body
