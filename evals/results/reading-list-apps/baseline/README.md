# Reading List

A reading-list web app using Python 3, SQLite, and server-rendered HTML. It has no third-party dependencies.

## Run locally

```sh
python3 app.py
```

Open [the reading list](http://127.0.0.1:8000/). The app creates `reading-list.sqlite3` in the current directory. Use `--db PATH` to select another database file or `--port PORT` to change the port.

For WSGI integration, import `create_app` from `app.py` and call `create_app(db_path)` with a SQLite file path.

## JSON API

| Method | Path | JSON request | Successful response |
| --- | --- | --- | --- |
| GET | `/api/books` | | 200 with an array of books |
| POST | `/api/books` | `{"title":"A book"}` | 201 with the created book |
| PATCH | `/api/books/<id>` | `{"read":true}` or `{"read":false}` | 200 with the updated book |
| DELETE | `/api/books/<id>` | | 204 with an empty body |

Books have an integer `id`, a trimmed string `title`, and a boolean `read` that starts as `false`. Invalid payloads return 400 with an error message. Updates and deletes of unknown IDs return 404.
