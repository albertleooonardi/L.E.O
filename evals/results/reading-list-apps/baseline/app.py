"""A self-contained SQLite reading list served over WSGI."""

import argparse
from contextlib import closing
from html import escape
import json
import re
import sqlite3
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server


STYLE = """
:root { color-scheme: light; font: 112.5%/1.5 system-ui, sans-serif;
        background: #f7f5ee; color: #202c25; }
body { margin: 0; }
main { max-width: 42rem; margin: 0 auto; padding: 2rem 1rem 4rem; }
h1, h2 { font-family: Georgia, serif; line-height: 1.15; }
h1 { font-size: clamp(2.4rem, 8vw, 4.5rem); margin: 0 0 1.5rem; }
h2 { margin-top: 2rem; }
ul { list-style: none; padding: 0; }
li, .add { background: white; border: 1px solid #c4cec6;
           border-radius: .6rem; padding: 1rem; margin-bottom: .75rem; }
li h3 { margin: 0 0 .25rem; overflow-wrap: anywhere; }
li p { margin: 0 0 .75rem; }
.row { display: flex; flex-wrap: wrap; gap: .5rem; align-items: center; }
label { font-weight: 600; }
.add label { display: block; margin-bottom: .25rem; }
input, select, button { box-sizing: border-box; font: inherit; min-height: 2.5rem;
                        padding: .35rem .65rem; border: 1px solid #596b5e;
                        border-radius: .3rem; }
input { flex: 1 1 13rem; min-width: 0; }
button { background: #24533d; color: white; cursor: pointer; }
.delete { background: white; color: #802d25; border-color: currentColor; }
:focus-visible { outline: 3px solid #1a64ae; outline-offset: 3px; }
.error { color: #802d25; border-left: 4px solid; padding-left: .75rem; }
"""


class RequestError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def read_body(environ):
    try:
        length = int(environ.get("CONTENT_LENGTH") or "0")
        if length < 0:
            raise ValueError
        body = environ["wsgi.input"].read(length)
        if len(body) != length:
            raise ValueError
        return body.decode("utf-8")
    except ValueError:
        raise RequestError("400 Bad Request", "The request body is invalid.") from None


def reject_json_constant(value):
    raise ValueError(value)


def json_object(environ):
    body = read_body(environ)
    try:
        value = json.loads(body, parse_constant=reject_json_constant)
    except (ValueError, RecursionError):
        raise RequestError("400 Bad Request", "Send a valid JSON object.") from None
    if not isinstance(value, dict):
        raise RequestError("400 Bad Request", "Send a JSON object.")
    return value


def clean_title(value):
    title = value.strip() if isinstance(value, str) else ""
    if not title:
        raise RequestError("400 Bad Request", "Enter a nonblank book title.")
    try:
        title.encode("utf-8")
    except UnicodeEncodeError:
        raise RequestError("400 Bad Request", "The title contains invalid text.") from None
    return title


def book_object(row):
    return {"id": row[0], "title": row[1], "read": bool(row[2])}


def list_books(db):
    return [book_object(row) for row in db.execute(
        "SELECT id, title, is_read FROM books ORDER BY id"
    )]


def add_book(db, title):
    cursor = db.execute("INSERT INTO books (title) VALUES (?)", (title,))
    return {"id": cursor.lastrowid, "title": title, "read": False}


def change_book(db, raw_id, *, delete=False, read=False):
    # SQLite integer IDs fit in a signed 64-bit value.
    digits = raw_id.lstrip("0")
    if not digits or len(digits) > 19 or int(digits) > 2**63 - 1:
        raise RequestError("404 Not Found", "That book was not found.")
    book_id = int(digits)
    if delete:
        cursor = db.execute("DELETE FROM books WHERE id = ?", (book_id,))
    else:
        cursor = db.execute("UPDATE books SET is_read = ? WHERE id = ?", (read, book_id))
    if not cursor.rowcount:
        raise RequestError("404 Not Found", "That book was not found.")
    if not delete:
        return book_object(db.execute(
            "SELECT id, title, is_read FROM books WHERE id = ?", (book_id,)
        ).fetchone())


def render_page(books, error="", draft=""):
    items = []
    for book in books:
        book_id = book["id"]
        title = escape(book["title"])
        is_read = book["read"]
        items.append(f"""
        <li>
          <h3>{title}</h3>
          <p>{'Read' if is_read else 'Unread'}</p>
          <div class="row">
            <form class="row" method="post" action="/books/{book_id}/status">
              <label for="status-{book_id}">Status<span hidden> for {title}</span></label>
              <select id="status-{book_id}" name="read" aria-label="Status for {title}">
                <option value="false"{'' if is_read else ' selected'}>Unread</option>
                <option value="true"{' selected' if is_read else ''}>Read</option>
              </select>
              <button aria-label="Save status for {title}">Save status</button>
            </form>
            <form method="post" action="/books/{book_id}/delete">
              <button class="delete" aria-label="Delete {title}">Delete</button>
            </form>
          </div>
        </li>""")
    contents = "<ul>" + "".join(items) + "</ul>" if items else "<p>Your list is empty.</p>"
    feedback = f'<p class="error" role="alert">{escape(error)}</p>' if error else ""
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Reading List</title>
  <style>{STYLE}</style>
</head>
<body>
  <main>
    <h1>Reading List</h1>
    {feedback}
    <form class="add" method="post" action="/books">
      <label for="title">Book title</label>
      <div class="row">
        <input id="title" name="title" value="{escape(draft)}" required>
        <button>Add book</button>
      </div>
    </form>
    <h2>Your books</h2>
    {contents}
  </main>
</body>
</html>"""


def respond(start_response, status, body="", content_type="text/html; charset=utf-8", headers=()):
    payload = body.encode("utf-8")
    response_headers = list(headers)
    if status != "204 No Content":
        response_headers.extend([
            ("Content-Type", content_type),
            ("Content-Length", str(len(payload))),
        ])
    start_response(status, response_headers)
    return [payload] if payload else []


def api_request(db, environ, method, path):
    if path == "/api/books":
        if method == "GET":
            return "200 OK", list_books(db)
        if method == "POST":
            return "201 Created", add_book(db, clean_title(json_object(environ).get("title")))
    match = re.fullmatch(r"/api/books/([0-9]+)", path)
    if match:
        book_id = match[1]
        if method == "PATCH":
            read = json_object(environ).get("read")
            if not isinstance(read, bool):
                raise RequestError("400 Bad Request", "The read value must be true or false.")
            return "200 OK", change_book(db, book_id, read=read)
        if method == "DELETE":
            change_book(db, book_id, delete=True)
            return "204 No Content", None
    raise RequestError("404 Not Found", "That endpoint was not found.")


def create_app(db_path):
    """Initialize the SQLite file and return a WSGI application."""
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS books (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1))
            )
        """)

    def app(environ, start_response):
        method = environ["REQUEST_METHOD"]
        path = environ["PATH_INFO"]
        is_api = path == "/api" or path.startswith("/api/")
        with closing(sqlite3.connect(db_path)) as db:
            if is_api:
                try:
                    with db:
                        status, result = api_request(db, environ, method, path)
                except RequestError as error:
                    status, result = error.status, {"error": str(error)}
                body = "" if status == "204 No Content" else json.dumps(result)
                return respond(start_response, status, body, "application/json; charset=utf-8")

            if method == "GET" and path == "/":
                return respond(start_response, "200 OK", render_page(list_books(db)))

            draft = ""
            try:
                with db:
                    match = re.fullmatch(r"/books/([0-9]+)/(status|delete)", path)
                    if method != "POST" or (path != "/books" and not match):
                        raise RequestError("404 Not Found", "That page was not found.")
                    if path == "/books":
                        form = parse_qs(read_body(environ), keep_blank_values=True)
                        draft = form.get("title", [""])[0]
                        add_book(db, clean_title(draft))
                    elif match[2] == "delete":
                        change_book(db, match[1], delete=True)
                    else:
                        form = parse_qs(read_body(environ), keep_blank_values=True)
                        read = form.get("read", [""])[0]
                        if read not in ("true", "false"):
                            raise RequestError("400 Bad Request", "Choose Read or Unread.")
                        change_book(db, match[1], read=read == "true")
            except RequestError as error:
                return respond(start_response, error.status, render_page(list_books(db), str(error), draft))
            return respond(start_response, "303 See Other", headers=(("Location", "/"),))

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the reading list locally.")
    parser.add_argument("--db", default="reading-list.sqlite3", help="SQLite database file")
    parser.add_argument("--port", type=int, default=8000, help="Local HTTP port")
    args = parser.parse_args()
    with make_server("127.0.0.1", args.port, create_app(args.db)) as server:
        print(f"Reading List at http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()
