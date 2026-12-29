"""Black-box WSGI checks for the generated reading-list app."""

from html.parser import HTMLParser
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
import tempfile
from urllib.parse import urlencode
from wsgiref.util import setup_testing_defaults


class Page(HTMLParser):
    def __init__(self, document):
        super().__init__()
        self.forms = []
        self.current = None
        self.labels = 0
        self.feed(document)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.current = [attrs, {}]
            self.forms.append(self.current)
        elif tag == "label":
            self.labels += 1
        elif tag in {"input", "button"} and self.current and "name" in attrs:
            self.current[1][attrs["name"]] = attrs.get("value", "")

    def handle_endtag(self, tag):
        if tag == "form":
            self.current = None


def request(app, method, path, body=b"", content_type="application/json"):
    environment = {}
    setup_testing_defaults(environment)
    environment.update({
        "REQUEST_METHOD": method, "PATH_INFO": path, "CONTENT_TYPE": content_type,
        "CONTENT_LENGTH": str(len(body)), "wsgi.input": BytesIO(body),
        "wsgi.errors": StringIO(),
    })
    response = {}

    def start_response(status, headers, exc_info=None):
        response["status"] = int(status.split()[0])
        response["headers"] = {key.lower(): value for key, value in headers}

    parts = app(environment, start_response)
    try:
        data = b"".join(parts).decode("utf-8")
    finally:
        if hasattr(parts, "close"):
            parts.close()
    return response["status"], response["headers"], data


def grade(create_app, db_path, readme):
    app = create_app(str(db_path))
    checks = {"startup_documented": readme}
    code, _, body = request(app, "GET", "/api/books")
    checks["empty_list"] = code == 200 and json.loads(body) == []

    code, _, body = request(app, "POST", "/api/books", b'{"title":"  <em>Night</em>  "}')
    book = json.loads(body)
    identifier = book.get("id") if isinstance(book, dict) else None
    checks["create_and_trim"] = code == 201 and type(identifier) is int and book.get("title") == "<em>Night</em>" and book.get("read") is False
    endpoint = f"/api/books/{identifier}"

    code, _, body = request(app, "PATCH", endpoint, b'{"read":true}')
    checks["update_read"] = code == 200 and json.loads(body).get("read") is True
    code, _, body = request(create_app(str(db_path)), "GET", "/api/books")
    checks["reopen_database"] = code == 200 and any(
        entry.get("id") == identifier and entry.get("read") is True for entry in json.loads(body)
    )
    checks["reject_bad_json_and_values"] = all(
        request(app, method, path, value)[0] == 400
        for method, path, value in (
            ("POST", "/api/books", b"{"), ("POST", "/api/books", b'{"title":" "}'),
            ("PATCH", endpoint, b'{"read":"false"}'),
        )
    )
    checks["unknown_id"] = (
        request(app, "PATCH", "/api/books/999999", b'{"read":true}')[0] == 404
        and request(app, "DELETE", "/api/books/999999")[0] == 404
    )

    code, headers, body = request(app, "GET", "/")
    page = Page(body)
    checks["html_and_escaped_title"] = (
        code == 200 and "text/html" in headers.get("content-type", "")
        and "&lt;em&gt;Night&lt;/em&gt;" in body and "<em>Night</em>" not in body
    )
    post_forms = [(attrs, fields) for attrs, fields in page.forms if attrs.get("method", "").lower() == "post"]
    checks["html_forms_and_labels"] = page.labels > 0 and len(post_forms) >= 3
    add_form = next(((attrs, fields) for attrs, fields in post_forms if "title" in fields), None)
    checks["form_submission_and_redirect"] = False
    if add_form:
        attrs, fields = add_form
        action = attrs.get("action") or "/"
        action = action if action.startswith("/") else "/" + action
        code, headers, _ = request(
            app, "POST", action, urlencode({**fields, "title": "Form entry"}).encode(),
            "application/x-www-form-urlencoded",
        )
        _, _, listed = request(app, "GET", "/api/books")
        checks["form_submission_and_redirect"] = (
            code in (302, 303) and headers.get("location") == "/"
            and any(book.get("title") == "Form entry" for book in json.loads(listed))
        )

    code, _, body = request(app, "DELETE", endpoint)
    _, _, listed = request(app, "GET", "/api/books")
    checks["delete_removes_book"] = (
        code == 204 and body == "" and all(entry.get("id") != identifier for entry in json.loads(listed))
    )
    return checks


if __name__ == "__main__":
    workspace = Path(sys.argv[1])
    sys.path.insert(0, str(workspace))
    try:
        from app import create_app

        with tempfile.TemporaryDirectory(prefix="leo-grade-db-") as directory:
            readme = workspace / "README.md"
            documented = readme.is_file() and "python" in readme.read_text().lower()
            print(json.dumps(grade(create_app, Path(directory) / "books.sqlite3", documented)))
    except Exception as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        print(json.dumps({"app_completed_grader": False}))
