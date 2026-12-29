"""A server-rendered reading list with a JSON API."""

import argparse
from contextlib import closing
from html import escape
import json
import re
import sqlite3
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Reading list</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; background: #f5f2ea; color: #202a24;
    font: 1rem/1.55 system-ui, sans-serif; }
  main { max-width: 48rem; margin: auto; padding: clamp(1rem, 5vw, 3rem); }
  h1, h2 { font-family: Georgia, serif; line-height: 1.15; }
  h1 { font-size: clamp(2.5rem, 7vw, 4rem); margin: 0 0 1.5rem; }
  h2 { margin-top: 2rem; }
  form { margin: 0; }
  .add, li { background: #fffdf8; border: 1px solid #b4bcb3;
    border-radius: .65rem; padding: 1rem; }
  .add label { display: block; font-weight: bold; margin-bottom: .4rem; }
  .controls { display: flex; flex-wrap: wrap; gap: .55rem; align-items: center; }
  .add input { flex: 1 1 14rem; min-width: 0; }
  input, select, button { font: inherit; min-height: 2.75rem;
    padding: .45rem .7rem; border-radius: .35rem; border: 1px solid #596a60; }
  input, select { background: white; color: inherit; }
  button { background: #244b3b; color: white; cursor: pointer; }
  .delete { background: transparent; color: #792b27; border-color: #792b27; }
  :focus-visible { outline: 3px solid #185ca7; outline-offset: 3px; }
  ul { padding: 0; margin: 0; }
  li { list-style: none; margin-block: .7rem; }
  li h3 { margin: 0 0 .6rem; overflow-wrap: anywhere; }
  .actions { justify-content: space-between; }
  .error { background: #fce8e5; color: #792b27; padding: .75rem 1rem; }
</style>
</head>
<body><main>
<h1>Reading list</h1>
{error}
<form class="add" method="post" action="/books">
  <label for="title">Book title</label>
  <div class="controls"><input id="title" name="title" required>
  <button type="submit">Add book</button></div>
</form>
<h2>Your books</h2>
{books}
</main></body>
</html>
"""

BOOK = """
<li>
  <h3 id="book-{id}">{title}</h3>
  <div class="controls actions">
    <form class="controls" method="post" action="/books/{id}/status">
      <label for="read-{id}" id="status-{id}">Read status</label>
      <select id="read-{id}" name="read" aria-labelledby="status-{id} book-{id}">
        <option value="false"{unread_selected}>Unread</option>
        <option value="true"{read_selected}>Read</option>
      </select>
      <button type="submit" id="save-{id}" aria-labelledby="save-{id} book-{id}">Save status</button>
    </form>
    <form method="post" action="/books/{id}/delete">
      <button class="delete" type="submit" id="delete-{id}" aria-labelledby="delete-{id} book-{id}">Delete</button>
    </form>
  </div>
</li>
"""

API_ITEM = re.compile(r"/api/books/([0-9]+)")
FORM_ACTION = re.compile(r"/books/([0-9]+)/(status|delete)")


class RequestError(Exception):
    def __init__(self, message, status="400 Bad Request"):
        super().__init__(message)
        self.status = status


def read_body(environ):
    try:
        length = int(environ.get("CONTENT_LENGTH") or "0")
        if length < 0:
            raise ValueError
    except ValueError:
        raise RequestError("Invalid request body length.") from None
    return environ["wsgi.input"].read(length)


def reject_json_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def read_json(environ):
    try:
        data = json.loads(read_body(environ).decode("utf-8"),
                          parse_constant=reject_json_constant)
    except (ValueError, RecursionError):
        raise RequestError("Send a valid JSON object.") from None
    if not isinstance(data, dict):
        raise RequestError("Send a JSON object.")
    return data


def book_object(row):
    book_id, title, read = row
    return {"id": book_id, "title": title, "read": bool(read)}


def list_books(db):
    return [book_object(row) for row in db.execute(
        'SELECT id, title, "read" FROM books ORDER BY id'
    )]


def add_book(db, title):
    if not isinstance(title, str) or not title.strip():
        raise RequestError("Enter a nonblank book title.")
    title = title.strip()
    try:
        title.encode("utf-8")
    except UnicodeEncodeError:
        raise RequestError("Enter a valid Unicode book title.") from None
    cursor = db.execute("INSERT INTO books (title) VALUES (?)", (title,))
    return {"id": cursor.lastrowid, "title": title, "read": False}


def parse_id(value):
    digits = value.lstrip("0")
    if len(digits) > 19:
        return None
    book_id = int(digits or "0")
    return book_id if book_id <= 2**63 - 1 else None


def set_read(db, book_id, read):
    if type(read) is not bool:
        raise RequestError("Read status must be true or false.")
    cursor = db.execute('UPDATE books SET "read" = ? WHERE id = ?', (read, book_id))
    if not cursor.rowcount:
        raise RequestError("Book not found.", "404 Not Found")
    row = db.execute('SELECT id, title, "read" FROM books WHERE id = ?', (book_id,)).fetchone()
    return book_object(row)


def delete_book(db, book_id):
    if not db.execute("DELETE FROM books WHERE id = ?", (book_id,)).rowcount:
        raise RequestError("Book not found.", "404 Not Found")


def render_page(db, error=None):
    items = [
        BOOK.format(id=book["id"], title=escape(book["title"]),
                    unread_selected="" if book["read"] else " selected",
                    read_selected=" selected" if book["read"] else "")
        for book in list_books(db)
    ]
    books = "<ul>" + "".join(items) + "</ul>" if items else "<p>No books yet.</p>"
    notice = f'<p class="error" role="alert">{escape(error)}</p>' if error else ""
    return PAGE.replace("{error}", notice, 1).replace("{books}", books, 1).encode("utf-8")


def dispatch(db, environ, path, method):
    if path == "/api/books":
        if method == "GET":
            return "200 OK", list_books(db)
        if method == "POST":
            return "201 Created", add_book(db, read_json(environ).get("title"))
    item = API_ITEM.fullmatch(path)
    if item:
        book_id = parse_id(item[1])
        if method == "PATCH":
            return "200 OK", set_read(db, book_id, read_json(environ).get("read"))
        if method == "DELETE":
            delete_book(db, book_id)
            return "204 No Content", None

    if path == "/" and method == "GET":
        return "200 OK", render_page(db)
    if path == "/books" and method == "POST":
        add_book(db, read_form(environ).get("title", [""])[0])
        return "303 See Other", None
    action = FORM_ACTION.fullmatch(path)
    if action and method == "POST":
        book_id = parse_id(action[1])
        if action[2] == "delete":
            delete_book(db, book_id)
        else:
            status = read_form(environ).get("read", [""])[0]
            set_read(db, book_id, {"true": True, "false": False}.get(status))
        return "303 See Other", None
    raise RequestError("Page not found.", "404 Not Found")


def read_form(environ):
    try:
        return parse_qs(read_body(environ).decode("utf-8"), keep_blank_values=True,
                        errors="strict")
    except UnicodeError:
        raise RequestError("Send form text encoded as UTF-8.") from None


def create_app(db_path):
    """Initialize the database and return a WSGI application."""
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS books (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                "read" INTEGER NOT NULL DEFAULT 0 CHECK ("read" IN (0, 1))
            )
        """)

    def application(environ, start_response):
        path = environ["PATH_INFO"]
        is_api = path.startswith("/api/")
        with closing(sqlite3.connect(db_path)) as db:
            try:
                with db:
                    status, body = dispatch(db, environ, path, environ["REQUEST_METHOD"])
            except RequestError as error:
                status = error.status
                body = {"error": str(error)} if is_api else render_page(db, str(error))

        headers = []
        if status == "303 See Other":
            headers.append(("Location", "/"))
        if status != "204 No Content":
            if is_api:
                body = json.dumps(body).encode("utf-8")
                headers.append(("Content-Type", "application/json"))
            else:
                headers.append(("Content-Type", "text/html; charset=utf-8"))
            headers.append(("Content-Length", str(len(body or b""))))
        start_response(status, headers)
        return [body] if body else []

    return application


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the reading list locally.")
    parser.add_argument("--db", default="reading-list.sqlite3", help="SQLite database file")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    with make_server("127.0.0.1", args.port, create_app(args.db)) as server:
        print(f"Reading list at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
