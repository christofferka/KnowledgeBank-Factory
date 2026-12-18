import sqlite3

import pytest

from app import create_app, init_db


# --- Helpers ------------------------------------------------------------

def _categories(db_path):
    with sqlite3.connect(db_path) as conn:
        return [row[0] for row in conn.execute("SELECT name FROM categories")]


def _add_category(db_path, name):
    with sqlite3.connect(db_path) as conn:
        cur = conn.execute("INSERT INTO categories (name) VALUES (?)", (name,))
        conn.commit()
        return cur.lastrowid


def _add_article(db_path, title, created_at, category_id=None):
    with sqlite3.connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO articles (title, content, created_at, category_id) "
            "VALUES (?, ?, ?, ?)",
            (title, f"Content of {title}", created_at, category_id),
        )
        conn.commit()
        return cur.lastrowid


def _article_category(db_path, article_id):
    with sqlite3.connect(db_path) as conn:
        return conn.execute(
            "SELECT category_id FROM articles WHERE id = ?", (article_id,)
        ).fetchone()[0]


def _article_titles_in_order(body, titles):
    """Return the titles that appear in body, ordered by position."""
    present = [t for t in titles if t in body]
    return sorted(present, key=body.index)


# --- Creating categories ------------------------------------------------

def test_create_category_with_valid_name(client, db_path):
    response = client.post("/categories", data={"name": "Research"})
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/categories")
    assert _categories(db_path) == ["Research"]

    assert "Research" in client.get("/categories").data.decode()
    assert "Research" in client.get("/articles/new").data.decode()


def test_category_name_is_trimmed(client, db_path):
    client.post("/categories", data={"name": "   Books  "})
    assert _categories(db_path) == ["Books"]


@pytest.mark.parametrize("name", ["Research", "research", "  RESEARCH "])
def test_duplicate_category_rejected_case_insensitively(client, db_path, name):
    _add_category(db_path, "Research")
    response = client.post("/categories", data={"name": name})
    assert response.status_code == 400
    assert "already exists" in response.data.decode()
    assert _categories(db_path) == ["Research"]


def test_duplicate_danish_category_rejected_case_insensitively(client, db_path):
    _add_category(db_path, "Økonomi")
    response = client.post("/categories", data={"name": "økonomi"})
    assert response.status_code == 400
    assert _categories(db_path) == ["Økonomi"]


@pytest.mark.parametrize(
    "name, message",
    [
        ("", "Category name is required."),
        ("    ", "Category name is required."),
        ("a" * 101, "Category name must be at most 100 characters."),
        ("  " + "a" * 101 + "  ", "Category name must be at most 100 characters."),
    ],
)
def test_invalid_category_name_rejected(client, db_path, name, message):
    response = client.post("/categories", data={"name": name})
    assert response.status_code == 400
    assert message in response.data.decode()
    assert _categories(db_path) == []


def test_category_name_of_100_chars_after_trim_accepted(client, db_path):
    response = client.post("/categories", data={"name": "  " + "a" * 100 + " "})
    assert response.status_code == 302
    assert _categories(db_path) == ["a" * 100]


def test_danish_characters_preserved(client, db_path):
    client.post("/categories", data={"name": "Økonomi æøå ÆØÅ"})
    assert _categories(db_path) == ["Økonomi æøå ÆØÅ"]
    assert "Økonomi æøå ÆØÅ" in client.get("/categories").data.decode()


def test_category_name_is_html_escaped(client, db_path):
    _add_category(db_path, "<script>x</script>")
    body = client.get("/categories").data.decode()
    assert "<script>x" not in body
    assert "&lt;script&gt;" in body


# --- Categories page and sorting ----------------------------------------

def test_categories_page_lists_categories_and_has_form(client, db_path):
    response = client.get("/categories")
    assert response.status_code == 200
    body = response.data.decode()
    assert "No categories yet" in body
    assert 'name="name"' in body
    assert 'method="post"' in body

    _add_category(db_path, "Recipes")
    assert "Recipes" in client.get("/categories").data.decode()


def test_categories_sorted_case_insensitively(client, db_path):
    for name in ["banana", "Cherry", "apple", "Banana2", "Æble"]:
        _add_category(db_path, name)
    expected = ["apple", "banana", "Banana2", "Cherry", "Æble"]

    for url in ["/categories", "/articles/new", "/articles"]:
        body = client.get(url).data.decode()
        assert _article_titles_in_order(body, expected) == expected, url

    article_id = _add_article(db_path, "A", "2024-01-01 00:00:00")
    body = client.get(f"/articles/{article_id}/edit").data.decode()
    assert _article_titles_in_order(body, expected) == expected


def test_overview_links_to_categories_page(client):
    body = client.get("/articles").data.decode()
    assert 'href="/categories"' in body
    assert client.get("/categories").status_code == 200


# --- Assigning categories to articles -----------------------------------

def test_create_article_with_category(client, db_path):
    category_id = _add_category(db_path, "Research")
    response = client.post(
        "/articles",
        data={"title": "T", "content": "C", "category_id": str(category_id)},
    )
    assert response.status_code == 302
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT category_id FROM articles").fetchone()[0] == category_id


def test_create_article_without_category(client, db_path):
    _add_category(db_path, "Research")
    response = client.post(
        "/articles", data={"title": "T", "content": "C", "category_id": ""}
    )
    assert response.status_code == 302
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT category_id FROM articles").fetchone()[0] is None


def test_create_article_with_unknown_category_rejected(client, db_path):
    response = client.post(
        "/articles", data={"title": "T", "content": "C", "category_id": "999"}
    )
    assert response.status_code == 400
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0] == 0


def test_new_article_form_has_none_option(client, db_path):
    _add_category(db_path, "Research")
    body = client.get("/articles/new").data.decode()
    assert 'name="category_id"' in body
    assert '<option value="">' in body
    assert "multiple" not in body


def test_edit_form_preselects_current_category(client, db_path):
    category_id = _add_category(db_path, "Research")
    article_id = _add_article(db_path, "A", "2024-01-01 00:00:00", category_id)
    body = client.get(f"/articles/{article_id}/edit").data.decode()
    assert f'<option value="{category_id}" selected>Research</option>' in body


def test_edit_article_changes_category(client, db_path):
    first = _add_category(db_path, "First")
    second = _add_category(db_path, "Second")
    article_id = _add_article(db_path, "A", "2024-01-01 00:00:00", first)

    response = client.post(
        f"/articles/{article_id}/edit",
        data={"title": "A", "content": "C", "category_id": str(second)},
    )
    assert response.status_code == 302
    assert _article_category(db_path, article_id) == second


def test_edit_article_removes_category(client, db_path):
    category_id = _add_category(db_path, "First")
    article_id = _add_article(db_path, "A", "2024-01-01 00:00:00", category_id)

    response = client.post(
        f"/articles/{article_id}/edit",
        data={"title": "A", "content": "C", "category_id": ""},
    )
    assert response.status_code == 302
    assert _article_category(db_path, article_id) is None


# --- Filtering ----------------------------------------------------------

@pytest.fixture
def filter_data(db_path):
    research = _add_category(db_path, "Research")
    recipes = _add_category(db_path, "Recipes")
    _add_article(db_path, "OldResearch", "2024-01-01 00:00:00", research)
    _add_article(db_path, "MidRecipe", "2024-02-01 00:00:00", recipes)
    _add_article(db_path, "NoCategory", "2024-03-01 00:00:00", None)
    _add_article(db_path, "NewResearch", "2024-04-01 00:00:00", research)
    return {"research": research, "recipes": recipes}


ALL_TITLES = ["OldResearch", "MidRecipe", "NoCategory", "NewResearch"]


def test_filter_by_category_shows_only_matching_newest_first(client, filter_data):
    body = client.get(f"/articles?category={filter_data['research']}").data.decode()
    assert _article_titles_in_order(body, ALL_TITLES) == ["NewResearch", "OldResearch"]


def test_filter_marks_selected_category(client, filter_data):
    research = filter_data["research"]
    body = client.get(f"/articles?category={research}").data.decode()
    assert f'<option value="{research}" selected>Research</option>' in body


def test_all_categories_shows_everything_newest_first(client, filter_data):
    expected = ["NewResearch", "NoCategory", "MidRecipe", "OldResearch"]
    for url in ["/articles", "/articles?category="]:
        body = client.get(url).data.decode()
        assert "All categories" in body
        assert _article_titles_in_order(body, ALL_TITLES) == expected


# --- Uncategorized display ----------------------------------------------

def test_uncategorized_label_in_overview_and_detail(client, db_path):
    article_id = _add_article(db_path, "Lonely", "2024-01-01 00:00:00")
    assert "Uncategorized" in client.get("/articles").data.decode()

    response = client.get(f"/articles/{article_id}")
    assert response.status_code == 200
    body = response.data.decode()
    assert "Lonely" in body
    assert "Uncategorized" in body


def test_category_name_shown_in_overview_and_detail(client, db_path):
    category_id = _add_category(db_path, "Research")
    article_id = _add_article(db_path, "A", "2024-01-01 00:00:00", category_id)
    assert "Research" in client.get("/articles").data.decode()
    assert "Research" in client.get(f"/articles/{article_id}").data.decode()


def test_detail_for_missing_article_returns_404(client):
    assert client.get("/articles/999").status_code == 404


# --- Migration ----------------------------------------------------------

OLD_SCHEMA = """
CREATE TABLE articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


def test_migration_keeps_existing_articles(tmp_path):
    db_path = tmp_path / "old.sqlite"
    with sqlite3.connect(db_path) as conn:
        conn.executescript(OLD_SCHEMA)
        conn.execute(
            "INSERT INTO articles (title, content, created_at) "
            "VALUES ('Legacy', 'Old body', '2023-01-01 00:00:00')"
        )
        conn.commit()

    app = create_app(db_path=db_path)

    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT title, content, created_at, category_id FROM articles"
        ).fetchall()
    assert rows == [("Legacy", "Old body", "2023-01-01 00:00:00", None)]

    client = app.test_client()
    overview = client.get("/articles").data.decode()
    assert "Legacy" in overview and "Uncategorized" in overview
    assert client.get("/articles/1").status_code == 200
    assert client.get("/articles/1/edit").status_code == 200


def test_init_db_can_run_multiple_times(tmp_path):
    db_path = tmp_path / "repeat.sqlite"
    init_db(db_path)
    _add_category(db_path, "Research")
    _add_article(db_path, "A", "2024-01-01 00:00:00", 1)

    init_db(db_path)
    create_app(db_path=db_path)
    create_app(db_path=db_path)

    with sqlite3.connect(db_path) as conn:
        columns = [row[1] for row in conn.execute("PRAGMA table_info(articles)")]
        articles = conn.execute("SELECT title, category_id FROM articles").fetchall()
    assert columns.count("category_id") == 1
    assert articles == [("A", 1)]
    assert _categories(db_path) == ["Research"]


# --- Regression ---------------------------------------------------------

def test_article_crud_still_works_with_categories(client, db_path):
    _add_category(db_path, "Research")
    assert client.post("/articles", data={"title": "Hello", "content": "World"}).status_code == 302
    assert "Hello" in client.get("/articles").data.decode()

    assert client.post(
        "/articles/1/edit", data={"title": "Changed", "content": "World"}
    ).status_code == 302
    assert "Changed" in client.get("/articles").data.decode()

    assert client.post("/articles/1/delete").status_code == 302
    assert "No articles" in client.get("/articles").data.decode()
