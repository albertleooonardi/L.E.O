# Reading list

Run locally with Python 3.

```sh
python3 app.py
```

Open http://127.0.0.1:8000 to add books, mark them read or unread, and delete them. The app saves your list in `reading-list.sqlite3` in the current directory. Use `--db PATH` to choose another SQLite file or `--port PORT` to change the local port.

For a WSGI server, import `create_app(db_path)` from `app.py` and pass it a path to a SQLite database file.

## JSON API

| Method and path | JSON request | Successful response |
| --- | --- | --- |
| `GET /api/books` | | `200` with an array of books |
| `POST /api/books` | `{"title":"A book"}` | `201` with the new book |
| `PATCH /api/books/<id>` | `{"read":true}` or `{"read":false}` | `200` with the updated book |
| `DELETE /api/books/<id>` | | `204` with an empty body |

Each book has an integer `id`, a trimmed string `title`, and a boolean `read` value. Invalid input returns `400`. An update or delete for a missing book returns `404`.
