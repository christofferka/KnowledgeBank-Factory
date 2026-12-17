import sqlite3

from app import create_app, init_db


def test_homepage_returns_200(client):
    response = client.get("/")
    assert response.status_code == 200


def test_homepage_contains_knowledgebank(client):
    response = client.get("/")
    assert b"KnowledgeBank" in response.data
    assert b"<html" in response.data.lower() or b"<!doctype html" in response.data.lower()


def test_init_db_creates_articles_table(db_path):
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(articles)")}
    assert {"id", "title", "content", "created_at"} <= columns


def test_database_starts_empty(app, db_path):
    with sqlite3.connect(db_path) as conn:
        count = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
    assert count == 0


def test_homepage_loads_with_empty_database(client, db_path):
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0] == 0
    response = client.get("/")
    assert response.status_code == 200


def test_database_path_is_configurable(tmp_path):
    custom_path = tmp_path / "custom.sqlite"
    create_app(db_path=custom_path)
    assert custom_path.exists()


def test_homepage_does_not_list_articles(client):
    response = client.get("/")
    body = response.data.lower()
    assert b"<ul" not in body and b"<ol" not in body
    assert b"<article" not in body
