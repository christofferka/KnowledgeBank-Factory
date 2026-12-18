import os
import sqlite3
from pathlib import Path

from flask import Flask, abort, redirect, render_template, request, url_for

DEFAULT_DB_PATH = Path(__file__).parent / "knowledgebank.sqlite"

TITLE_MAX_LENGTH = 200
CONTENT_PREVIEW_LENGTH = 150

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


def init_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA)


def _connect(app: Flask) -> sqlite3.Connection:
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.row_factory = sqlite3.Row
    return conn


def create_app(db_path: str | os.PathLike | None = None) -> Flask:
    app = Flask(__name__)

    if db_path is None:
        db_path = os.environ.get("KNOWLEDGEBANK_DB", str(DEFAULT_DB_PATH))
    app.config["DATABASE"] = Path(db_path)

    init_db(app.config["DATABASE"])

    @app.route("/")
    def index():
        return render_template("index.html", title="KnowledgeBank")

    @app.route("/articles")
    def articles_index():
        with _connect(app) as conn:
            rows = conn.execute(
                "SELECT id, title, content, created_at FROM articles "
                "ORDER BY created_at DESC, id DESC"
            ).fetchall()
        articles = [
            {
                "id": row["id"],
                "title": row["title"],
                "preview": row["content"][:CONTENT_PREVIEW_LENGTH],
            }
            for row in rows
        ]
        return render_template("articles_index.html", articles=articles)

    @app.route("/articles/new", methods=["GET"])
    def articles_new():
        return render_template(
            "articles_new.html",
            title_value="",
            content_value="",
            error=None,
        )

    @app.route("/articles", methods=["POST"])
    def articles_create():
        title = request.form.get("title", "")
        content = request.form.get("content", "")

        error = _validate(title, content)
        if error is not None:
            return (
                render_template(
                    "articles_new.html",
                    title_value=title,
                    content_value=content,
                    error=error,
                ),
                400,
            )

        with _connect(app) as conn:
            conn.execute(
                "INSERT INTO articles (title, content) VALUES (?, ?)",
                (title.strip(), content.strip()),
            )
            conn.commit()

        return redirect(url_for("articles_index"))

    @app.route("/articles/<int:article_id>/edit", methods=["GET"])
    def articles_edit(article_id: int):
        article = _get_article_or_404(app, article_id)
        return render_template(
            "articles_edit.html",
            article_id=article_id,
            title_value=article["title"],
            content_value=article["content"],
            error=None,
        )

    @app.route("/articles/<int:article_id>/edit", methods=["POST"])
    def articles_update(article_id: int):
        _get_article_or_404(app, article_id)
        title = request.form.get("title", "")
        content = request.form.get("content", "")

        error = _validate(title, content)
        if error is not None:
            return (
                render_template(
                    "articles_edit.html",
                    article_id=article_id,
                    title_value=title,
                    content_value=content,
                    error=error,
                ),
                400,
            )

        # Only title and content change; id and created_at stay untouched.
        with _connect(app) as conn:
            conn.execute(
                "UPDATE articles SET title = ?, content = ? WHERE id = ?",
                (title.strip(), content.strip(), article_id),
            )
            conn.commit()

        return redirect(url_for("articles_index"))

    # POST only: a GET request to this URL gets "405 Method Not Allowed".
    @app.route("/articles/<int:article_id>/delete", methods=["POST"])
    def articles_delete(article_id: int):
        _get_article_or_404(app, article_id)
        with _connect(app) as conn:
            conn.execute("DELETE FROM articles WHERE id = ?", (article_id,))
            conn.commit()
        return redirect(url_for("articles_index"))

    return app


def _get_article_or_404(app: Flask, article_id: int) -> sqlite3.Row:
    with _connect(app) as conn:
        row = conn.execute(
            "SELECT id, title, content, created_at FROM articles WHERE id = ?",
            (article_id,),
        ).fetchone()
    if row is None:
        abort(404)
    return row


def _validate(title: str, content: str) -> str | None:
    if not title.strip():
        return "Title is required."
    if not content.strip():
        return "Content is required."
    if len(title) > TITLE_MAX_LENGTH:
        return f"Title must be at most {TITLE_MAX_LENGTH} characters."
    return None


if __name__ == "__main__":
    create_app().run(debug=True)
