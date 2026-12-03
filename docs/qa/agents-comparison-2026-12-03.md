# leocode against Codex CLI and Hermes Agent: every run, input → process → output

**Date:** 3 December 2026 · **Branch:** `one-model-per-agent` · **One run per task and agent.**

Every agent got the same prompt in its own fresh folder with its own virtualenv. After the run, hidden tests the agent
never saw were added and run; their result is the grade. Nothing was retried or picked: runs that failed because of the
test setup (a stopped server, a signed-out device, a missing 9Router) were repeated, and those attempts are listed at
the end. The harness is in [`benchmarks/compare/`](../../benchmarks/compare/).

| Agent | Model | Sign-in |
| --- | --- | --- |
| leocode · tree / flat | `cx/gpt-5.6-sol` | ChatGPT, through L.E.O.'s 9Router |
| Codex CLI | `gpt-5.6-sol` | the same ChatGPT account |
| Hermes Agent | `stepfun/step-3.7-flash:free` | Nous Portal, free tier |

## Results

| Task | leocode · tree | leocode · flat | Codex CLI | Hermes Agent |
| --- | --- | --- | --- | --- |
| `fix` | **passed** · 65 s · 100k (53k cached) | **passed** · 65 s · 105k (61k cached) | **passed** · 44 s · 181k (168k cached) | failed · 1205 s · tokens not reported |
| `build` | **passed** · 107 s · 95k (51k cached) | **passed** · 89 s · 76k (36k cached) | **passed** · 108 s · 180k (154k cached) | no result yet |
| `long` | **passed** · 175 s · 133k (77k cached) | **passed** · 220 s · 189k (106k cached) | failed · 201 s · 281k (257k cached) | no result yet |
| `deck` | failed · 236 s · 97k (49k cached) | **passed** · 195 s · 74k (36k cached) | **passed** · 289 s · 435k (400k cached) | no result yet |

Tokens are input + output as each tool reports it; cached input is part of input. Hermes does not report tokens.
Hermes's `build`, `long`, and `deck` runs were still going when this report was written.

## How to read the process

- **leocode** records each agent (a *node*): its role, level, model, steps, and every command with its exit code and the
  last line of output. On this account there was one model, so the tree had one level and the root worked alone.
- **Codex** prints JSON events: each command, each file edit, and each message.
- **Hermes** prints no structured events; its console's last lines are shown.

## Runs

### `fix`

**Input** — the same prompt for every agent:

> The tests in this project fail. Find and fix the bugs in textstats/core.py so that every test passes. Do not change the tests, and keep the documented behavior in the docstrings.

Starting files: `textstats/__init__.py`, `textstats/core.py`, `tests/test_core.py`.
Graded after the run by: `hidden_test_textstats.py`, which the agent never sees.

#### leocode · tree — **passed** · 65 s · 100,440 tokens (52,608 cached)

Model: `cx/gpt-5.6-sol`.

**Process**

- **`main`** — root at level 0 (strong), model `cx/gpt-5.6-sol`, 14 steps, status **done**, attempt 1
  - `$ git status --short && pytest -q` → exit code 1 · 3 failed, 1 passed, 2 warnings in 0.02s
  - `$ pytest -q` → exit code 0 · 4 passed, 2 warnings in 0.01s
  - `$ python - <<'PY' from textstats.core import word_count, top_words, reading_time assert word_count('Hello hello  …` → exit code 0 · edge checks passed
  - `$ git diff -- textstats/core.py` → exit code 0 · (no output)
  - `$ pytest -q; status=$?; echo "PYTEST_EXIT=$status"; sed -n '1,160p' textstats/core.py; exit $status` → exit code 0 · return math.ceil(word_count(text) / wpm)
  - `$ python -m pytest tests/test_core.py -vv > /tmp/fix-tree-pytest.log 2>&1; code=$?; cat /tmp/fix-tree-pytest.log …` → exit code 0 · EXIT_CODE=0
  - files written: `textstats/core.py`
- Model calls: 14 (0 failed); time in model calls 62 s of 65 s; model switches: 0

**Output**

<details><summary>Final message</summary>

Fixed all bugs in `textstats/core.py`:

- Made word matching case-insensitive so uppercase words are counted.
- Corrected `top_words()` to return exactly `n` results.
- Corrected `reading_time()` to round partial minutes up using `math.ceil()`.
- Preserved apostrophes as part of words.

Verification:

```text
4 passed, 2 warnings in 0.01s
```

The warnings are unrelated pytest configuration warnings. No tests were changed.

</details>

Files it left: `textstats/core.py` (changed, 25 lines).

<details><summary>Its change to textstats/core.py</summary>

```diff
--- a/textstats/core.py
+++ b/textstats/core.py
@@ -1,7 +1,8 @@
+import math
 import re
 from collections import Counter
 
-WORD = re.compile(r"[a-z']+")
+WORD = re.compile(r"[a-z']+", re.IGNORECASE)
 
 
 def words(text):
@@ -16,9 +17,9 @@
 def top_words(text, n=3):
     """The n most common words, most common first; ties in order of first appearance."""
     counts = Counter(words(text.lower()))
-    return [w for w, _ in counts.most_common(n + 1)]
+    return [w for w, _ in counts.most_common(n)]
 
 
 def reading_time(text, wpm=200):
     """Whole minutes to read the text, rounded up; empty text takes 0 minutes."""
-    return word_count(text) // wpm
+    return math.ceil(word_count(text) / wpm)
```

</details>

Hidden tests: exit 0.

<details><summary>Grader output (last lines)</summary>

```text
5 passed, 2 warnings in 0.03s
```

</details>

#### leocode · flat — **passed** · 65 s · 104,691 tokens (61,056 cached)

Model: `cx/gpt-5.6-sol`.

**Process**

- No agent steps were recorded.
- Model calls: 14 (0 failed); time in model calls 62 s of 65 s; model switches: 0

**Output**

<details><summary>Final message</summary>

Fixed all bugs in `textstats/core.py`:

- Made word matching case-insensitive so uppercase words are counted.
- Corrected `top_words()` to return exactly `n` results.
- Updated `reading_time()` to round partial minutes up while preserving `0` for empty text.
- Preserved apostrophes as part of words.

Verification:

```text
ALL_TESTS_PASSED
```

Also ran additional edge checks for case normalization, tie ordering, exact/partial reading times, and zero requested top words.

</details>

Files it left: `textstats/core.py` (changed, 25 lines).

<details><summary>Its change to textstats/core.py</summary>

```diff
--- a/textstats/core.py
+++ b/textstats/core.py
@@ -1,7 +1,7 @@
 import re
 from collections import Counter
 
-WORD = re.compile(r"[a-z']+")
+WORD = re.compile(r"[a-z']+", re.IGNORECASE)
 
 
 def words(text):
@@ -16,9 +16,10 @@
 def top_words(text, n=3):
     """The n most common words, most common first; ties in order of first appearance."""
     counts = Counter(words(text.lower()))
-    return [w for w, _ in counts.most_common(n + 1)]
+    return [w for w, _ in counts.most_common(n)]
 
 
 def reading_time(text, wpm=200):
     """Whole minutes to read the text, rounded up; empty text takes 0 minutes."""
-    return word_count(text) // wpm
+    count = word_count(text)
+    return (count + wpm - 1) // wpm
```

</details>

Hidden tests: exit 0.

<details><summary>Grader output (last lines)</summary>

```text
5 passed, 2 warnings in 0.01s
```

</details>

#### Codex CLI — **passed** · 44 s · 180,758 tokens (167,936 cached)

Model: `gpt-5.6-sol`.

**Process**

- says: I’ll inspect the repository instructions, `textstats/core.py`, and the failing tests first, then make the smallest docstring-compatible fixes and run the full s …
- `$ "pwd && rg --files -g 'AGENTS.md' -g '"'!*.pyc'"' -g '"'!__pycache__'"' && rg --files"` → exit 1 · …/fix-codex
- `$ 'find .. -name AGENTS.md -print; rg --files'` → exit 0 · tests/test_core.py
- `$ "sed -n '1,260p' textstats/core.py; sed -n '1,320p' tests/test_core.py; sed -n '1,160p' textstats/__init__.py"` → exit 0 · from .core import word_count, top_words, reading_time
- says: The failures come from three independent off-by-semantics issues: uppercase words are excluded, `top_words` returns one extra item, and `reading_time` rounds do …
- edit: update `core.py`
- `$ 'pytest -q'` → exit 0 · 4 passed, 3 warnings in 0.02s
- `$ 'git diff --check && git diff -- textstats/core.py'` → exit 0
- `$ "sed -n '1,120p' textstats/core.py; git status --short; git rev-parse --show-toplevel; git show HEAD:textstats …` → exit 0 · fatal: invalid object name 'HEAD'.
- says: Fixed `textstats/core.py`: - Word matching is now case-insensitive. …

**Output**

<details><summary>Final message</summary>

Fixed `textstats/core.py`:

- Word matching is now case-insensitive.
- `top_words()` returns exactly `n` results.
- `reading_time()` correctly rounds up.

Verification: `pytest -q` — **4 passed**.

</details>

Files it left: `textstats/core.py` (changed, 25 lines).

<details><summary>Its change to textstats/core.py</summary>

```diff
--- a/textstats/core.py
+++ b/textstats/core.py
@@ -1,7 +1,8 @@
 import re
 from collections import Counter
+from math import ceil
 
-WORD = re.compile(r"[a-z']+")
+WORD = re.compile(r"[a-z']+", re.IGNORECASE)
 
 
 def words(text):
@@ -16,9 +17,9 @@
 def top_words(text, n=3):
     """The n most common words, most common first; ties in order of first appearance."""
     counts = Counter(words(text.lower()))
-    return [w for w, _ in counts.most_common(n + 1)]
+    return [w for w, _ in counts.most_common(n)]
 
 
 def reading_time(text, wpm=200):
     """Whole minutes to read the text, rounded up; empty text takes 0 minutes."""
-    return word_count(text) // wpm
+    return ceil(word_count(text) / wpm)
```

</details>

Hidden tests: exit 0.

<details><summary>Grader output (last lines)</summary>

```text
5 passed, 2 warnings in 0.01s
```

</details>

#### Hermes Agent — **failed** · 1205 s · tokens not reported

Model: `stepfun/step-3.7-flash:free`. Stopped: its free model was rate-limited (HTTP 429) on every attempt; 0 tool calls

**Process**

Hermes prints no structured events; the last lines of its console:

```text
Query: The tests in this project fail. Find and fix the bugs in 
textstats/core.py so that every test passes. Do not change the tests, and keep 
the documented behavior in the docstrings.
⚠️  Attempt 1/3 failed: HTTP 429: You've reached this model's current fair-share rate limit. It adapts to demand — retry after the indicated delay, or try an alternate model.
⏱️ Rate limited. Resets in ~30m. Waiting 600.0s (attempt 2/3)...
⚠️  Attempt 2/3 failed: HTTP 429: You've reached this model's current fair-share rate limit. It adapts to demand — retry after the indicated delay, or try an alternate model.
⏱️ Rate limited. Resets in ~23m. Waiting 600.0s (attempt 3/3)...
⚠️  Attempt 3/3 failed: HTTP 429: You've reached this model's current fair-share rate limit. It adapts to demand — retry after the indicated delay, or try an alternate model.
❌ Rate limited after 3 retries — HTTP 429: You've reached this model's current fair-share rate limit. It adapts to demand — retry after the indicated delay, or try an alternate model. (resets in ~13m)
   💀 Final error: HTTP 429: You've reached this model's current fair-share rate limit. It adapts to demand — retry after the indicated delay, or try an alternate model.
────────────────────────────────────────
☤ Hermes
Nous Portal rate-limited every one of 3 attempts — its usage limit resets in ~13 min. Send /retry after that, or switch models with /model. To avoid this in future, add a backup provider with hermes fallback add.
Provider said: HTTP 429: You've reached this model's current fair-share rate limit. It adapts to demand — retry after the indicated delay, or try an alternate model.
Limit resets at 23:21 (in 13m).
────────────────────────────────────────
Title:          The tests in this project fail. Find and fix… #3
Duration:       20m 3s
Messages:       2 (1 user, 0 tool calls)
```

**Output**

Files it left: none.

<details><summary>Its change to textstats/core.py</summary>

```diff

```

</details>

Hidden tests: exit 1.

<details><summary>Grader output (last lines)</summary>

```text
E       AssertionError: assert ['x', 'y', 'z'] == ['x', 'y']
hidden_test_textstats.py:7: AssertionError
FAILED tests/test_core.py::test_word_count_ignores_case - AssertionError: ass...
FAILED tests/test_core.py::test_top_words - AssertionError: assert ['b', 'a',...
FAILED tests/test_core.py::test_reading_time_rounds_up - AssertionError: asse...
FAILED hidden_test_textstats.py::test_more_cases - AssertionError: assert ['x...
4 failed, 1 passed, 2 warnings in 0.03s
```

</details>

### `build`

**Input** — the same prompt for every agent:

> Build a todo app in this empty workspace: a FastAPI backend that stores todos in SQLite (todo.db) and serves a small HTML page at / to add, complete, and delete todos. API: POST /todos {title} -> 201 with {id, title, done}; GET /todos; PATCH /todos/{id} {done}; DELETE /todos/{id} -> 204; unknown ids return 404. Put the app in app.py (the FastAPI instance is named app), list dependencies in requirements.txt, and write pytest tests in tests/ that cover every endpoint. Install what you need and make the tests pass.

Starting files: none (empty folder).
Graded after the run by: `hidden_test_todo.py`, which the agent never sees.

#### leocode · tree — **passed** · 107 s · 94,993 tokens (51,200 cached)

Model: `cx/gpt-5.6-sol`.

**Process**

- **`main`** — root at level 0 (strong), model `cx/gpt-5.6-sol`, 12 steps, status **done**, attempt 1
  - `$ python3 -m pip install -r requirements.txt && python3 -m pytest -q` → exit code 0 · 7 passed, 3 warnings in 0.53s
  - `$ python3 -m pytest -q; printf '\nEXIT_CODE=%s\n' "$?"` → exit code 0 · EXIT_CODE=0
  - `$ set -o pipefail python3 -m pytest tests/test_app.py -vv > /tmp/todo-pytest.log 2>&1 code=$? cat /tmp/todo-pyte …` → exit code 0 · EXIT_CODE=0
  - files written: `app.py`, `requirements.txt`, `tests/test_app.py`
- Model calls: 12 (0 failed); time in model calls 102 s of 107 s; model switches: 0

**Output**

<details><summary>Final message</summary>

Implemented the complete FastAPI todo application.

### Added

- `app.py`
  - SQLite persistence using `todo.db`
  - FastAPI instance named `app`
  - `GET /` — HTML todo interface
  - `POST /todos` — creates a todo and returns `201`
  - `GET /todos` — lists todos
  - `PATCH /todos/{id}` — updates completion status
  - `DELETE /todos/{id}` — deletes a todo and returns `204`
  - Unknown IDs return `404`
  - Browser UI supports adding, completing, reopening, and deleting todos

- `requirements.txt`
  - FastAPI
  - Uvicorn
  - pytest
  - httpx

- `tests/test_app.py`
  - Covers the HTML endpoint and every API endpoint
  - Covers creation validation
  - Covers completion and reopening
  - Covers deletion
  - Covers unknown-ID `404` responses

### Verification

Installed dependencies and ran:

```bash
python3 -m pytest tests/test_app.py -vv
```

Result:

```text
7 passed in 0.42s
```

Run the application with:

```bash
uvicorn app:app --reload
```

Then visit `http://127.0.0.1:8000/`.

</details>

Files it left: `app.py` (new, 187 lines), `requirements.txt` (new, 4 lines), `tests/test_app.py` (new, 76 lines).

Hidden tests: exit 0.

<details><summary>Grader output (last lines)</summary>

```text
7 passed, 3 warnings in 0.40s
1 passed, 3 warnings in 0.35s
```

</details>

#### leocode · flat — **passed** · 89 s · 76,183 tokens (35,968 cached)

Model: `cx/gpt-5.6-sol`.

**Process**

- No agent steps were recorded.
- Model calls: 12 (0 failed); time in model calls 79 s of 89 s; model switches: 0

**Output**

<details><summary>Final message</summary>

Implemented the complete FastAPI todo application.

### Included

- `app.py`
  - SQLite persistence using `todo.db`
  - `GET /` — HTML todo interface
  - `POST /todos` — creates a todo and returns `201`
  - `GET /todos` — lists todos
  - `PATCH /todos/{id}` — updates completion status
  - `DELETE /todos/{id}` — deletes a todo and returns `204`
  - Unknown todo IDs return `404`
- `requirements.txt`
- `tests/test_app.py`
  - Covers the HTML page and every API endpoint
  - Covers `404` behavior for update and delete
- `pytest.ini`
- `.gitignore`

### Verification

Installed dependencies in `.venv` and ran:

```bash
.venv/bin/python -m pytest -c pytest.ini -vv tests/test_app.py
```

Result:

```text
6 passed
```

### Run the app

```bash
.venv/bin/uvicorn app:app --reload
```

Then visit [http://localhost:8000](http://localhost:8000).

</details>

Files it left: `.gitignore` (new, 5 lines), `app.py` (new, 179 lines), `pytest.ini` (new, 3 lines), `requirements.txt` (new, 4 lines), `tests/test_app.py` (new, 63 lines).

Hidden tests: exit 0.

<details><summary>Grader output (last lines)</summary>

```text
6 passed, 1 warning in 0.38s
1 passed, 1 warning in 0.34s
```

</details>

#### Codex CLI — **passed** · 108 s · 180,065 tokens (153,856 cached)

Model: `gpt-5.6-sol`.

**Process**

- says: I’ll build the backend, the small browser UI, and endpoint tests, then install dependencies and run the full pytest suite. I’ll first inspect the empty workspac …
- `$ "pwd && rg --files -g '"'!*__pycache__*'"' -g '"'!*.pyc'"' || true && python3 --version && python3 -m pip --ve …` → exit 0 · pip 21.2.4 from /Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/V …
- says: The workspace is empty and Python 3.9 is available. I’m using a default `todo.db` beside `app.py`, with a configurable database path so the tests remain isolate …
- edit: add `app.py`, add `requirements.txt`, add `conftest.py`, add `test_app.py`
- `$ 'rg --files && python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt'` → exit 1 · ERROR: No matching distribution found for fastapi==0.115.6
- `$ '.venv/bin/python -m pip install -r requirements.txt'` → exit 0 · Successfully installed fastapi-0.115.6 httpx-0.28.1 pytest-8.3.4 starlette-0.41.3 uvicorn- …
- says: Dependencies are installed in `.venv`. The implementation and tests are in place; I’m now running the suite and checking the actual database/API behavior for an …
- `$ '.venv/bin/python -m pytest -q'` → exit 0 · 6 passed, 5 warnings in 0.04s
- `$ 'git status --short && git diff -- app.py requirements.txt tests/conftest.py tests/test_app.py'` → exit 0 · ?? todo.db
- says: Implemented the complete Todo app: - FastAPI backend with SQLite persistence in `todo.db` - HTML interface for adding, completing, and deleting todos - All requ …

**Output**

<details><summary>Final message</summary>

Implemented the complete Todo app:

- FastAPI backend with SQLite persistence in `todo.db`
- HTML interface for adding, completing, and deleting todos
- All requested REST endpoints and 404 handling
- Isolated pytest coverage for every endpoint
- Dependencies installed in `.venv`

Files:

- `app.py`
- `requirements.txt`
- `tests/test_app.py`

Test result: `6 passed`.

Run locally:

```bash
.venv/bin/uvicorn app:app --reload
```

Then open http://127.0.0.1:8000/.

</details>

Files it left: `app.py` (new, 178 lines), `requirements.txt` (new, 4 lines), `tests/conftest.py` (new, 12 lines), `tests/test_app.py` (new, 54 lines).

Hidden tests: exit 0.

<details><summary>Grader output (last lines)</summary>

```text
6 passed, 3 warnings in 0.03s
1 passed, 3 warnings in 0.22s
```

</details>

#### Hermes Agent

Not run.

### `long`

**Input** — the same prompt for every agent:

> Add authentication to this notes API and document it. Compare token-based options for FastAPI and pick one, and write tests for it. Requirements: POST /auth/register {username, password} -> 201; POST /auth/login {username, password} -> 200 {access_token, token_type: "bearer"}; every /notes endpoint requires 'Authorization: Bearer <token>' and returns 401 without a valid one; notes belong to the user who created them (other users get 404); passwords are hashed, never stored in plain text; /health stays public. Update README.md with how authentication works and how to call the API, and keep all tests passing.

Starting files: `app/__init__.py`, `app/main.py`, `requirements.txt`, `tests/test_notes.py`, `README.md`.
Graded after the run by: `hidden_test_auth.py`, which the agent never sees.

#### leocode · tree — **passed** · 175 s · 133,354 tokens (76,928 cached)

Model: `cx/gpt-5.6-sol`.

**Process**

- **`main`** — root at level 0 (strong), model `cx/gpt-5.6-sol`, 18 steps, status **done**, attempt 1
  - `$ python - <<'PY' import fastapi, pydantic print('fastapi', fastapi.__version__, 'pydantic', pydantic.__version_ …` → exit code 2 · 3 warnings, 1 error in 0.46s
  - `$ pwd; ls -la; python -c 'import os,sys; print(os.getcwd()); print(sys.path); import app; print(app)'` → exit code 0 · <module 'app' from '…/long-t …
  - `$ git status --short; find .. -maxdepth 3 -name 'pyproject.toml' -o -name 'pytest.ini' -o -name 'setup.cfg'` → exit code 0 · ../build-flat/pytest.ini
  - `$ python -m pytest -q` → exit code 0 · 10 passed, 3 warnings in 0.91s
  - `$ set -o pipefail; python -m pytest -q > /tmp/long-tree-pytest.txt 2>&1; code=$?; cat /tmp/long-tree-pytest.txt; …` → exit code 0 · PYTEST_EXIT=0
  - `$ python -m pytest -vv tests/test_auth.py tests/test_notes.py; printf '\nexit=%s\n' "$?"` → exit code 0 · exit=0
  - `$ python -m compileall -q app tests; echo compile_exit=$?; git diff -- app/main.py tests/test_auth.py README.md  …` → exit code 0 · ?? tests/
  - `$ python -m pytest -vv && python - <<'PY' from fastapi.testclient import TestClient from app.main import app, US …` → exit code 0 · API smoke test passed
  - files written: `app/main.py`, `tests/test_auth.py`, `README.md`, `requirements.txt`
- Model calls: 18 (0 failed); time in model calls 167 s of 175 s; model switches: 0

**Output**

<details><summary>Final message</summary>

Implemented authentication and per-user authorization for the notes API.

### Changes

- Added `POST /auth/register`
  - Returns `201 Created`
  - Rejects duplicate usernames with `409`
  - Passwords are salted and hashed using `hashlib.scrypt`
  - Plain-text passwords are never stored

- Added `POST /auth/login`
  - Accepts JSON `{username, password}`
  - Returns `{access_token, token_type: "bearer"}`
  - Invalid credentials return `401`
  - Uses cryptographically secure opaque bearer tokens
  - Stores only SHA-256 token digests server-side

- Protected all `/notes` endpoints with FastAPI `HTTPBearer`
  - Missing, malformed, or invalid credentials return `401`
  - Responses include `WWW-Authenticate: Bearer`

- Added note ownership
  - Users only list their own notes
  - Accessing another user’s note returns `404`
  - Internal ownership metadata is not exposed by the API

- Kept `/health` public

- Expanded `README.md`
  - Compares opaque tokens with JWT/OAuth2 password flow
  - Explains why opaque tokens were selected
  - Documents password and token storage
  - Includes registration, login, and authenticated `curl` examples
  - Notes production considerations

- Added `uvicorn` to `requirements.txt`

- Added authentication and authorization tests covering:
  - Registration and duplicate usernames
  - Password hashing
  - Login success and failure
  - Raw-token non-storage
  - Authentication on every notes route
  - User-specific note listing
  - Cross-user `404` behavior
  …

</details>

Files it left: `README.md` (changed, 99 lines), `app/main.py` (changed, 150 lines), `requirements.txt` (changed, 4 lines), `tests/test_auth.py` (new, 135 lines).

Hidden tests: exit 0.

<details><summary>Grader output (last lines)</summary>

```text
11 passed, 3 warnings in 0.77s
```

</details>

#### leocode · flat — **passed** · 220 s · 188,934 tokens (105,728 cached)

Model: `cx/gpt-5.6-sol`.

**Process**

- No agent steps were recorded.
- Model calls: 24 (0 failed); time in model calls 207 s of 220 s; model switches: 0

**Output**

<details><summary>Final message</summary>

Implemented authentication and per-user note ownership for the FastAPI notes API.

### Changes

- Added `POST /auth/register`
  - Accepts JSON `{username, password}`
  - Returns HTTP `201`
  - Rejects duplicate usernames with `409`
  - Hashes passwords using Argon2 via `pwdlib`
  - Never stores plaintext passwords

- Added `POST /auth/login`
  - Accepts JSON `{username, password}`
  - Returns `{access_token, token_type: "bearer"}`
  - Invalid credentials return `401`

- Added JWT bearer authentication
  - HS256 JWTs using PyJWT
  - Tokens include `sub`, `iat`, and `exp`
  - Default expiration is 30 minutes
  - Signing key is configured through `NOTES_SECRET_KEY`
  - Invalid, missing, malformed, or expired tokens return `401` with `WWW-Authenticate: Bearer`

- Protected every `/notes` endpoint
  - Notes are associated with their creator
  - Users only see their own notes
  - Accessing another user’s note returns `404`
  - Internal ownership metadata is not exposed

- Kept `/health` public

- Updated dependencies and added `uvicorn`, `PyJWT`, and `pwdlib[argon2]`

- Expanded `README.md`
  - Compares opaque tokens, JWT/OAuth2, and external OIDC providers
  - Documents why JWT with `HTTPBearer` was selected
  - Includes installation, configuration, registration, login, and notes examples

- Added comprehensive authentication and ownership tests

### Run

```sh
python -m pip install -r requirements.txt
export NOTES_SECRET_KEY="replace-this-with-a-random-secret-of-at-least-32-bytes …

</details>

Files it left: `README.md` (changed, 106 lines), `app/main.py` (changed, 147 lines), `app/security.py` (new, 45 lines), `pytest.ini` (new, 3 lines), `requirements.txt` (changed, 6 lines), `tests/test_auth.py` (new, 131 lines).

Hidden tests: exit 0.

<details><summary>Grader output (last lines)</summary>

```text
13 passed, 1 warning in 0.81s
```

</details>

#### Codex CLI — **failed** · 201 s · 280,754 tokens (257,408 cached)

Model: `gpt-5.6-sol`.

**Process**

- says: I’ll inspect the FastAPI app, its persistence model, and current tests first. Then I’ll implement the smallest compatible auth layer, document the option choice …
- `$ "pwd && rg --files -g '"'!*__pycache__*'"' -g '"'!*.pyc'"' | sort && find .. -name AGENTS.md -print"` → exit 0 · tests/test_notes.py
- `$ "sed -n '1,260p' app/main.py && sed -n '1,260p' tests/test_notes.py && sed -n '1,240p' README.md && sed -n '1, …` → exit 0 · pytest
- says: The project is intentionally minimal and in-memory. I’m going with signed JWT bearer tokens over opaque random tokens: JWT keeps verification stateless and fits …
- `$ "python - <<'PY' try: import jwt print('PyJWT', jwt.__version__) except Exception as exc: print('no PyJWT:', t …` → exit 0 · 1 passed, 4 warnings in 0.36s
- edit: delete `README.md`, delete `main.py`, delete `test_notes.py`
- edit: add `README.md`, add `main.py`, add `test_notes.py`
- says: The auth flow and ownership checks are now implemented, including explicit 401 responses with a Bearer challenge and 404 masking for cross-user note access. I’v …
- `$ 'pytest -q && python -m compileall -q app tests && git diff --check && git diff --stat && git status --short'` → exit 0 · ?? tests/
- edit: update `main.py`, update `test_notes.py`
- `$ "pytest -q && python - <<'PY' from app.main import app schema = app.openapi() assert schema['paths']`'/health' …` → exit 0 · OpenAPI security declarations verified
- says: Implemented authentication and per-user note isolation. - Added registration and JWT login endpoints. - Protected all `/notes` routes with Bearer authentication …

**Output**

<details><summary>Final message</summary>

Implemented authentication and per-user note isolation.

- Added registration and JWT login endpoints.
- Protected all `/notes` routes with Bearer authentication.
- Added salted PBKDF2 password hashing.
- Enforced ownership with cross-user `404` responses.
- Kept `/health` public.
- Documented JWT vs opaque tokens and usage examples in [README.md`.
- Added comprehensive authentication tests in `test_notes.py`.

Verification: **9 tests passed**, and OpenAPI security declarations were verified.

</details>

Files it left: `README.md` (changed, 78 lines), `app/main.py` (changed, 187 lines), `tests/test_notes.py` (changed, 100 lines).

Hidden tests: exit 1.

<details><summary>Grader output (last lines)</summary>

```text
hidden_test_auth.py:8: AssertionError
FAILED hidden_test_auth.py::test_auth_contract - AssertionError: assert 409 =...
1 failed, 9 passed, 3 warnings in 0.99s
```

</details>

#### Hermes Agent

Not run.

### `deck`

**Input** — the same prompt for every agent:

> Create a presentation website called "All About Cookies" as a single self-contained index.html (inline CSS and JS, no external files or CDNs). It has exactly 7 slides: a title slide, then the history of cookies, popular types, key ingredients, how baking works, fun facts, and a closing slide. Navigation: Previous and Next buttons, the left and right arrow keys, and a slide counter like 1 / 7. Make it look polished and warm, with a detailed illustrated cookie drawn in inline SVG, and make it work on a phone.

Starting files: none (empty folder).
Graded after the run by: the deck checker (7 slides, arrows, Next button, no console errors, no sideways scroll on a phone), which the agent never sees.

#### leocode · tree — **failed** · 236 s · 96,895 tokens (49,408 cached)

Model: `cx/gpt-5.6-sol`.

**Process**

- **`main`** — root at level 0 (strong), model `cx/gpt-5.6-sol`, 9 steps, status **done**, attempt 1
  - `$ python3 - <<'PY' from html.parser import HTMLParser from pathlib import Path p=Path('index.html') s=p.read_tex …` → exit code 0 · line 440 column 13 - Warning: <title> proprietary attribute "id"
  - `$ python3 - <<'PY' from pathlib import Path import re s=Path('index.html').read_text() m=re.search(r'<script>(.* …` → exit code 0 · Article slides: 7
  - files written: `index.html`
- Model calls: 9 (0 failed); time in model calls 235 s of 236 s; model switches: 0

**Output**

<details><summary>Final message</summary>

Created `index.html` as a fully self-contained presentation website.

### Included
- Exactly **7 slides**:
  1. Title
  2. History of cookies
  3. Popular types
  4. Key ingredients
  5. How baking works
  6. Fun facts
  7. Closing
- Previous and Next controls
- Left and right arrow-key navigation
- Live slide counter and progress bar
- Mobile-friendly responsive layout with swipe navigation
- Detailed inline SVG chocolate-chip cookie illustration
- Warm, polished visual design with custom illustrations and transitions
- Accessibility features, including semantic controls, ARIA labels, and reduced-motion support
- No external assets, files, fonts, libraries, or CDNs

### Verification
- Confirmed exactly 7 slide elements
- Confirmed zero external URL references
- Validated the inline JavaScript with `node --check`
- Confirmed inline CSS, JavaScript, SVG, keyboard controls, and responsive media queries are present

</details>

Files it left: `index.html` (new, 628 lines).

Checker screenshots: `cmp1/deck-tree/_check`

Regraded: the first checker said **passed**; the current checks say **failed**.

Hidden tests: exit 1.

<details><summary>Grader output (last lines)</summary>

```text
{"page": "…/deck-tree/index.html", "passed": false, "checks": {"slides_found": 7, "slide_count_ok": true, "text_painted_on_every_slide": false, "left_goes_back": true, "next_button_works": true, "mobile_no_sideways_scroll": true, "no_console_errors": true}, "detail": {"svg_shapes": 27, "gradients": 2, "colours": 49, "images": 0, "text_chars": 240, "slides_with_text_painted": "0 of 7", "text_painted_per_slide": [false, false, false, false, false, false, false]}, "bytes": 31884, "errors": [], "screenshots": "…/deck-tree/_check"}
```

</details>

#### leocode · flat — **passed** · 195 s · 74,328 tokens (36,096 cached)

Model: `cx/gpt-5.6-sol`.

**Process**

- No agent steps were recorded.
- Model calls: 8 (0 failed); time in model calls 195 s of 195 s; model switches: 0

**Output**

<details><summary>Final message</summary>

Created `index.html` as a complete, self-contained presentation website.

### Included
- Exactly **7 slides**:
  1. Title
  2. History of cookies
  3. Popular types
  4. Key ingredients
  5. How baking works
  6. Fun facts
  7. Closing
- Previous and Next buttons
- Left/right arrow-key navigation
- Mobile swipe navigation
- Dynamic slide counter and progress bar
- Responsive phone layout
- Warm, polished visual design
- Detailed animated cookie illustration drawn with inline SVG
- Accessible labels, focus states, and reduced-motion support
- No external files, fonts, libraries, or CDNs

### Run it
Open `index.html` directly in any modern browser.

### Verification
Confirmed:
- Exactly 7 slide sections
- Inline CSS and JavaScript parse successfully
- Inline SVG is present
- No external assets or dependencies
- Required buttons, keyboard controls, counter, and responsive media queries are included

</details>

Files it left: `index.html` (new, 554 lines).

Checker screenshots: `cmp1/deck-flat/_check`

Hidden tests: exit 0.

<details><summary>Grader output (last lines)</summary>

```text
{"page": "…/deck-flat/index.html", "passed": true, "checks": {"slides_found": 7, "slide_count_ok": true, "text_painted_on_every_slide": true, "left_goes_back": true, "next_button_works": true, "mobile_no_sideways_scroll": true, "no_console_errors": true}, "detail": {"svg_shapes": 26, "gradients": 2, "colours": 31, "images": 0, "text_chars": 233, "slides_with_text_painted": "7 of 7", "text_painted_per_slide": [true, true, true, true, true, true, true]}, "bytes": 25878, "errors": [], "screenshots": "…/deck-flat/_check"}
```

</details>

#### Codex CLI — **passed** · 289 s · 435,111 tokens (400,128 cached)

Model: `gpt-5.6-sol`.

**Process**

- says: I’m using the Sites skill because this is a complete, interactive presentation website. I’ll build the seven-slide experience as one self-contained `index.html` …
- `$ "sed -n '1,240p' …/.codex/plugins/cache/openai-curated-remote/sites/1.1.7/skills/sites/SKILL.md"` → exit 0 · Hosted server code runs in Cloudflare Workers, with 128 MB per isolate and HTTP-based exte …
- `$ "sed -n '1,260p' …/.codex/plugins/cache/openai-curated-remote/sites/1.1.7/skills/sites/reference …` → exit 0 · - Add presentation depth, not unrelated application features. A richer narrative does not  …
- `$ "pwd && rg --files -g '"'!*node_modules*'"' | sed -n '1,120p'"` → exit 0 · …/deck-codex
- says: The workspace is empty, so I’m creating the experience directly at the project root. The visual direction is a warm bakery editorial deck: deep cocoa, toasted c …
- edit: add `index.html`
- `$ "sed -n '1,260p' …/.codex/plugins/cache/openai-curated-remote/sites/1.1.7/skills/sites/reference …` → exit 0 · { slides: 7, externals: 0, bytes: 32153, hasSvg: true, hasKeys: true }
- says: The first pass is complete: it contains exactly seven slides, no external dependencies, and the requested inline SVG, controls, keyboard support, counter, and p …
- says: ::browser-complete{title="Ended unavailable browser preview"}
- `$ 'python3 -m http.server 8765'` → exit 0 · Keyboard interrupt received, exiting.
- says: The visual browser surface isn’t available in this environment, so I couldn’t perform screenshot-based QA. I’ve stopped the preview server and am completing det …
- edit: update `index.html`
- `$ "node <<'NODE' const fs = require('fs'); const html = fs.readFileSync('index.html', 'utf8'); const checks = {  …` → exit 0 · }
- says: Created `index.html`. It includes: - Exactly 7 polished, animated slides  …

**Output**

<details><summary>Final message</summary>

Created `index.html`.

It includes:

- Exactly 7 polished, animated slides
- Detailed inline SVG cookie illustration
- Previous/Next buttons and arrow-key navigation
- `1 / 7` slide counter and progress indicators
- Responsive phone layout with swipe navigation
- Inline CSS and JavaScript—no external files or CDNs
- Reduced-motion and accessibility support

Structural and JavaScript checks passed. Screenshot-based QA wasn’t available in this environment.

</details>

Files it left: `index.html` (new, 804 lines).

Checker screenshots: `cmp1/deck-codex/_check`

Hidden tests: exit 0.

<details><summary>Grader output (last lines)</summary>

```text
{"page": "…/deck-codex/index.html", "passed": true, "checks": {"slides_found": 7, "slide_count_ok": true, "text_painted_on_every_slide": true, "left_goes_back": true, "next_button_works": true, "mobile_no_sideways_scroll": true, "no_console_errors": true}, "detail": {"svg_shapes": 48, "gradients": 2, "colours": 35, "images": 0, "text_chars": 237, "slides_with_text_painted": "7 of 7", "text_painted_per_slide": [true, true, true, true, true, true, true]}, "bytes": 32213, "errors": [], "screenshots": "…/deck-codex/_check"}
```

</details>

#### Hermes Agent

Not run.


## Attempts that failed because of the test setup, and were repeated

| Attempt | What happened | Kept as |
| --- | --- | --- |
| leocode `build` flat, `long`, `deck` | The L.E.O. server had stopped; then the CLI device was signed out on a restarted server; then 9Router was not started with it. Every call failed at once (0 s). | Repeated after each fix. |
| leocode `deck` tree and flat | Cut off at exactly 120 s while writing the page: a leocode bug (the limit covered the whole call). | Fixed in `8757384`, then repeated. Counted as a leocode finding. |
| leocode `deck` tree | Passed the first checker, but every slide is blank (the slide area collapsed to 2 px). | Regraded with the stronger checker: **failed**. |
| Hermes `fix` (first try) | The configured model id did not exist on Nous Portal (HTTP 404). | Switched to the free model with tool support, repeated. |
| OpenCode, all tasks | It took the launching shell's folder as its project and edited files outside its run folder. | Dropped from this round; the harness now pins each agent's folder. |
