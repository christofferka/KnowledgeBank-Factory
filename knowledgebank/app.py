import os
import sqlite3
from pathlib import Path

from flask import Flask, abort, redirect, render_template, request, url_for

DEFAULT_DB_PATH = Path(__file__).parent / "knowledgebank.sqlite"

TITLE_MAX_LENGTH = 200
CONTENT_PREVIEW_LENGTH = 150
CATEGORY_NAME_MAX_LENGTH = 100

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE
);
"""


def init_db(db_path: Path) -> None:
    """Create tables and run migrations. Safe to call on every startup."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA)
        _migrate_add_category_column(conn)


def _migrate_add_category_column(conn: sqlite3.Connection) -> None:
    # Older databases have no category_id column; add it only if missing.
    # Existing articles get NULL, which is shown as "Uncategorized".
    columns = {row[1] for row in conn.execute("PRAGMA table_info(articles)")}
    if "category_id" not in columns:
        conn.execute(
            "ALTER TABLE articles ADD COLUMN category_id INTEGER "
            "REFERENCES categories(id)"
        )
        conn.commit()


def _casefold_contains(text: str | None, term: str | None) -> bool:
    """True if term is a substring of text, ignoring case.

    Registered as a custom SQLite function for article search. casefold()
    also handles Danish letters (Æ/æ, Ø/ø, Å/å), which SQLite's LOWER()
    and LIKE do not. The term is compared as plain text, so "%" and "_"
    are never treated as wildcards.
    """
    if text is None or term is None:
        return False
    return term.casefold() in text.casefold()


def _connect(app: Flask) -> sqlite3.Connection:
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.row_factory = sqlite3.Row
    conn.create_function("casefold_contains", 2, _casefold_contains)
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
        # ?category=<id> filters; a missing/empty value means "All categories".
        selected_category = request.args.get("category", type=int)
        # ?q=<text> searches title and content; empty/whitespace = no search.
        search_term = request.args.get("q", "").strip()

        query, params = _build_articles_query(selected_category, search_term)
        with _connect(app) as conn:
            rows = conn.execute(query, params).fetchall()
        articles = [
            {
                "id": row["id"],
                "title": row["title"],
                "preview": row["content"][:CONTENT_PREVIEW_LENGTH],
                "category_name": row["category_name"],
            }
            for row in rows
        ]
        return render_template(
            "articles_index.html",
            articles=articles,
            categories=_get_categories(app),
            selected_category=selected_category,
            search_term=search_term,
        )

    @app.route("/articles/new", methods=["GET"])
    def articles_new():
        return render_template(
            "articles_new.html",
            title_value="",
            content_value="",
            category_value=None,
            categories=_get_categories(app),
            error=None,
        )

    @app.route("/articles", methods=["POST"])
    def articles_create():
        title = request.form.get("title", "")
        content = request.form.get("content", "")
        category_id = _parse_category_id(request.form.get("category_id", ""))

        error = _validate(title, content) or _validate_category_id(app, category_id)
        if error is not None:
            return (
                render_template(
                    "articles_new.html",
                    title_value=title,
                    content_value=content,
                    category_value=category_id,
                    categories=_get_categories(app),
                    error=error,
                ),
                400,
            )

        with _connect(app) as conn:
            conn.execute(
                "INSERT INTO articles (title, content, category_id) "
                "VALUES (?, ?, ?)",
                (title.strip(), content.strip(), category_id),
            )
            conn.commit()

        return redirect(url_for("articles_index"))

    @app.route("/articles/<int:article_id>", methods=["GET"])
    def articles_show(article_id: int):
        article = _get_article_or_404(app, article_id)
        return render_template("articles_show.html", article=article)

    @app.route("/articles/<int:article_id>/edit", methods=["GET"])
    def articles_edit(article_id: int):
        article = _get_article_or_404(app, article_id)
        return render_template(
            "articles_edit.html",
            article_id=article_id,
            title_value=article["title"],
            content_value=article["content"],
            category_value=article["category_id"],
            categories=_get_categories(app),
            error=None,
        )

    @app.route("/articles/<int:article_id>/edit", methods=["POST"])
    def articles_update(article_id: int):
        _get_article_or_404(app, article_id)
        title = request.form.get("title", "")
        content = request.form.get("content", "")
        category_id = _parse_category_id(request.form.get("category_id", ""))

        error = _validate(title, content) or _validate_category_id(app, category_id)
        if error is not None:
            return (
                render_template(
                    "articles_edit.html",
                    article_id=article_id,
                    title_value=title,
                    content_value=content,
                    category_value=category_id,
                    categories=_get_categories(app),
                    error=error,
                ),
                400,
            )

        # id and created_at stay untouched.
        with _connect(app) as conn:
            conn.execute(
                "UPDATE articles SET title = ?, content = ?, category_id = ? "
                "WHERE id = ?",
                (title.strip(), content.strip(), category_id, article_id),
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

    # --- Categories ------------------------------------------------------

    @app.route("/categories", methods=["GET"])
    def categories_index():
        return render_template(
            "categories.html",
            categories=_get_categories(app),
            name_value="",
            error=None,
        )

    @app.route("/categories", methods=["POST"])
    def categories_create():
        name = request.form.get("name", "").strip()

        error = _validate_category_name(app, name)
        if error is not None:
            return (
                render_template(
                    "categories.html",
                    categories=_get_categories(app),
                    name_value=name,
                    error=error,
                ),
                400,
            )

        with _connect(app) as conn:
            conn.execute("INSERT INTO categories (name) VALUES (?)", (name,))
            conn.commit()

        return redirect(url_for("categories_index"))

    return app


def _build_articles_query(
    category_id: int | None, search_term: str
) -> tuple[str, tuple]:
    """Build the parameterized SQL for the article overview.

    Category filter and search term are combined with AND. User input is
    only passed as "?" parameters, never inserted into the SQL string.
    """
    conditions: list[str] = []
    params: list = []
    if category_id is not None:
        conditions.append("a.category_id = ?")
        params.append(category_id)
    if search_term:
        conditions.append(
            "(casefold_contains(a.title, ?) OR casefold_contains(a.content, ?))"
        )
        params.extend([search_term, search_term])

    query = (
        "SELECT a.id, a.title, a.content, c.name AS category_name "
        "FROM articles a LEFT JOIN categories c ON a.category_id = c.id "
    )
    if conditions:
        query += "WHERE " + " AND ".join(conditions) + " "
    query += "ORDER BY a.created_at DESC, a.id DESC"
    return query, tuple(params)


def _get_article_or_404(app: Flask, article_id: int) -> sqlite3.Row:
    with _connect(app) as conn:
        row = conn.execute(
            "SELECT a.id, a.title, a.content, a.created_at, a.category_id, "
            "c.name AS category_name "
            "FROM articles a LEFT JOIN categories c ON a.category_id = c.id "
            "WHERE a.id = ?",
            (article_id,),
        ).fetchone()
    if row is None:
        abort(404)
    return row


def _get_categories(app: Flask) -> list[sqlite3.Row]:
    """All categories, sorted alphabetically ignoring case.

    Sorting is done in Python because SQLite's NOCASE only folds ASCII
    letters, while str.casefold() also handles letters like Æ, Ø and Å.
    """
    with _connect(app) as conn:
        rows = conn.execute("SELECT id, name FROM categories").fetchall()
    return sorted(rows, key=lambda row: (row["name"].casefold(), row["name"]))


def _parse_category_id(raw: str) -> int | None:
    """An empty value means "no category"; otherwise expect an integer id."""
    raw = raw.strip()
    if raw == "":
        return None
    try:
        return int(raw)
    except ValueError:
        return -1  # never a real id, so _validate_category_id rejects it


def _validate_category_id(app: Flask, category_id: int | None) -> str | None:
    if category_id is None:
        return None
    with _connect(app) as conn:
        row = conn.execute(
            "SELECT id FROM categories WHERE id = ?", (category_id,)
        ).fetchone()
    if row is None:
        return "Selected category does not exist."
    return None


def _validate_category_name(app: Flask, name: str) -> str | None:
    """Validate an already trimmed category name."""
    if not name:
        return "Category name is required."
    if len(name) > CATEGORY_NAME_MAX_LENGTH:
        return f"Category name must be at most {CATEGORY_NAME_MAX_LENGTH} characters."
    # Case-insensitive duplicate check (casefold also covers Æ, Ø and Å).
    existing = {row["name"].casefold() for row in _get_categories(app)}
    if name.casefold() in existing:
        return "A category with that name already exists."
    return None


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
