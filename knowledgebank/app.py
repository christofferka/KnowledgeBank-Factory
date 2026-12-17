import os
import sqlite3
from pathlib import Path

from flask import Flask, render_template

DEFAULT_DB_PATH = Path(__file__).parent / "knowledgebank.sqlite"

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


def create_app(db_path: str | os.PathLike | None = None) -> Flask:
    app = Flask(__name__)

    if db_path is None:
        db_path = os.environ.get("KNOWLEDGEBANK_DB", str(DEFAULT_DB_PATH))
    app.config["DATABASE"] = Path(db_path)

    init_db(app.config["DATABASE"])

    @app.route("/")
    def index():
        return render_template("index.html", title="KnowledgeBank")

    return app


if __name__ == "__main__":
    create_app().run(debug=True)
