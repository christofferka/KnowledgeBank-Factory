import inspect
import sqlite3

import app as app_module
from app import _build_articles_query, _casefold_contains


def _add_category(db_path, name):
    with sqlite3.connect(db_path) as conn:
        cur = conn.execute("INSERT INTO categories (name) VALUES (?)", (name,))
        conn.commit()
        return cur.lastrowid


def _add_article(db_path, title, content, created_at="2024-01-01 00:00:00",
                 category_id=None):
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO articles (title, content, created_at, category_id) "
            "VALUES (?, ?, ?, ?)",
            (title, content, created_at, category_id),
        )
        conn.commit()


def _search(client, q, category=None):
    params = {"q": q}
    if category is not None:
        params["category"] = category
    response = client.get("/articles", query_string=params)
    assert response.status_code == 200
    return response.data.decode()


def test_search_matches_title_partial_case_insensitive(client, db_path):
    _add_article(db_path, "Python Guide", "Nothing here")
    _add_article(db_path, "Other", "Unrelated")
    body = _search(client, "pyTH")
    assert "Python Guide" in body
    assert "Other" not in body


def test_search_matches_content_partial_case_insensitive(client, db_path):
    _add_article(db_path, "First", "All about DATABASES")
    _add_article(db_path, "Second", "Unrelated")
    body = _search(client, "databas")
    assert "First" in body
    assert "Second" not in body


def test_substring_match(client, db_path):
    _add_article(db_path, "An article", "text")
    assert "An article" in _search(client, "art")


def test_search_danish_characters(client, db_path):
    _add_article(db_path, "Økonomi i Danmark", "tekst")
    _add_article(db_path, "Frugt", "Et rødt æble")
    _add_article(db_path, "Byer", "ÅRHUS og Aalborg")
    _add_article(db_path, "Ingen", "intet")

    body = _search(client, "ØKONOMI")
    assert "Økonomi i Danmark" in body and "Frugt" not in body

    body = _search(client, "ÆBLE")
    assert "Frugt" in body and "Økonomi" not in body

    body = _search(client, "århus")
    assert "Byer" in body and "Ingen" not in body


def test_casefold_function_folds_danish_letters():
    assert _casefold_contains("ÆØÅ", "æøå")
    assert _casefold_contains("æøå", "ÆØÅ")
    assert not _casefold_contains("abc", "æ")
    assert not _casefold_contains(None, "a")


def test_empty_search_returns_all(client, db_path):
    _add_article(db_path, "One", "a")
    _add_article(db_path, "Two", "b")
    for q in ["", "   "]:
        body = _search(client, q)
        assert "One" in body and "Two" in body
        assert "No articles found" not in body


def test_empty_search_respects_category(client, db_path):
    cat = _add_category(db_path, "Research")
    _add_article(db_path, "Inside", "a", category_id=cat)
    _add_article(db_path, "Outside", "b")
    body = _search(client, "   ", category=cat)
    assert "Inside" in body
    assert "Outside" not in body


def test_no_matches_shows_message(client, db_path):
    _add_article(db_path, "One", "a")
    body = _search(client, "zzz")
    assert "No articles found" in body
    assert 'class="article-list"' not in body


def test_no_matches_with_category_shows_same_message(client, db_path):
    cat = _add_category(db_path, "Research")
    _add_article(db_path, "Inside", "a", category_id=cat)
    _add_article(db_path, "Elsewhere zzz", "b")
    body = _search(client, "zzz", category=cat)
    assert "No articles found" in body
    assert "Elsewhere" not in body


def test_category_and_search_combined(client, db_path):
    research = _add_category(db_path, "Research")
    other = _add_category(db_path, "Other")
    _add_article(db_path, "Match both", "flask", category_id=research)
    _add_article(db_path, "Wrong category", "flask", category_id=other)
    _add_article(db_path, "Wrong text", "django", category_id=research)
    body = _search(client, "flask", category=research)
    assert "Match both" in body
    assert "Wrong category" not in body
    assert "Wrong text" not in body


def test_search_results_newest_first(client, db_path):
    _add_article(db_path, "Older note", "x", created_at="2024-01-01 00:00:00")
    _add_article(db_path, "Newer note", "x", created_at="2024-06-01 00:00:00")
    _add_article(db_path, "Unrelated", "y", created_at="2024-12-01 00:00:00")
    body = _search(client, "note")
    assert body.index("Newer note") < body.index("Older note")
    assert "Unrelated" not in body


def test_wildcards_are_literal(client, db_path):
    _add_article(db_path, "Discount 50% off", "x")
    _add_article(db_path, "my_file", "x")
    _add_article(db_path, "Plain", "nothing special")

    body = _search(client, "%")
    assert "Discount 50% off" in body
    assert "Plain" not in body and "my_file" not in body

    body = _search(client, "_")
    assert "my_file" in body
    assert "Plain" not in body and "Discount" not in body


def test_whitespace_is_trimmed(client, db_path):
    _add_article(db_path, "Flask tips", "x")
    body = _search(client, "   flask  ")
    assert "Flask tips" in body
    assert 'value="flask"' in body


def test_search_term_stays_in_input(client, db_path):
    body = _search(client, "økonomi")
    assert 'name="q"' in body
    assert 'value="økonomi"' in body


def test_search_term_is_escaped_in_input(client, db_path):
    body = _search(client, '"><script>')
    assert "<script>" not in body


def test_category_filter_without_search_unchanged(client, db_path):
    cat = _add_category(db_path, "Research")
    _add_article(db_path, "Inside", "a", category_id=cat)
    _add_article(db_path, "Outside", "b")
    body = client.get(f"/articles?category={cat}").data.decode()
    assert "Inside" in body and "Outside" not in body


def test_query_is_parameterized():
    term = "x' OR 1=1 --"
    query, params = _build_articles_query(3, term)
    assert term not in query
    assert query.count("?") == 3
    assert params == (3, term, term)


def test_query_without_filters_has_no_where():
    query, params = _build_articles_query(None, "")
    assert "WHERE" not in query
    assert params == ()


def test_search_does_not_rely_on_sql_like():
    source = inspect.getsource(app_module._build_articles_query)
    assert "LIKE" not in source
