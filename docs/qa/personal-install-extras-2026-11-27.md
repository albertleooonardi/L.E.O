# Built-in search, agent browser, and suggested connectors — 28 November 2026

[← README](../../README.md) · [Configuration](../configuration.md#personal-installation)

This check covers the `personal-install-extras` branch at `67fc8ec`. The run cloned the checkout into a temporary
directory on macOS 27.2 (arm64) with Node 24.13.1 and uv 0.13.5. It used a throwaway data directory, a separate uv
tool directory (so the machine's installed `leocode` was not replaced), and `LEO_OPEN_BROWSER=0`. No model was
connected and no model request was made. The clone and data directory were deleted afterwards.

## Fresh clone: `LEO_OPEN_BROWSER=0 ./start.sh <data dir>`

| Step | Evidence |
| --- | --- |
| Setup | `./setup.sh` ran on first start and completed. It printed `Web search: SearXNG installed in deploy/searxng/runtime` (commit `b5605b8f2fa2`) and `Agent browser: installed in deploy/browser`. The Chromium download was Chrome Headless Shell 159.0.8154.6 (Playwright build 1255), 100.8 MiB, plus a 1.4 MiB FFmpeg. On disk: 116 MB for SearXNG, 209 MB for the browser runtime. |
| Start | `Web search: starting SearXNG on port 8888` and `Agent browser: starting on port 8931`, with no `off` line and no error. The app answered `/api/health` on 127.0.0.1:8000. |
| Browser state | `<data dir>/browser` existed with mode `drwx------`. |
| Account | A throwaway local account registered (201) and signed in (200). |
| Search | `GET /api/settings`: saved `search_url` empty, `default_search_url` `http://127.0.0.1:8888`. `POST /api/search/test` → 200, 5 results. |
| Browser connector | `GET /api/connectors` → one connector, **Browser**, builtin `browser`, status `connected`, 22 tools. Allow: `browser_navigate`, `browser_navigate_back`, `browser_snapshot`, `browser_take_screenshot`, `browser_tabs`, `browser_wait_for`, `browser_console_messages`, `browser_network_requests`. The other 14 tools are at Ask. `browser_run_code_unsafe`, `browser_file_upload` and `browser_drop` were absent. |
| CLI relay | Device sign-in approved, token received. Through `POST /api/cli/connectors/<id>/call` with one scope: `browser_navigate` to https://example.com → page title "Example Domain". `browser_snapshot` in the same scope → still "Example Domain", so the session was kept between calls. `browser_navigate` to http://127.0.0.1:8000/api/health → `HTTP status: 403 Forbidden` from the proxy. `browser_run_code_unsafe` → HTTP 403. |
| Proxy log | `allowed CONNECT example.com:443` and `denied GET 127.0.0.1:8000 (not public)`. |
| Suggested list | `GET /api/connectors/catalog` → 14 entries. Context7, DeepWiki, Microsoft Learn, Cloudflare Docs and Hugging Face: `auth none`, verified. Notion, Linear, Sentry, Atlassian, Vercel, Supabase, Stripe, Canva and Figma: `auth oauth`, not verified (shown as "not tested yet"). |
| Stop | SIGINT to the launcher's process group (as Ctrl+C does) stopped the app, worker, SearXNG, browser and proxy. Ports 8000, 8888, 8931 and 8932 were free afterwards. |

## Both extras off: `LEO_SEARCH=0 LEO_BROWSER=0 ./start.sh <same data dir>`

| Step | Evidence |
| --- | --- |
| Start | Printed `Web search: off (LEO_SEARCH=0)` and `Agent browser: off (LEO_BROWSER=0)`. The app answered on 8000 with no error in the log. Nothing listened on 8888, 8931 or 8932. |
| Search | `default_search_url` empty. `POST /api/search/test` → 400, "Web search is not set up. Add your SearXNG address in Settings → Web search." |
| Browser | `GET /api/connectors` → empty list: the built-in Browser saved by the first run is hidden while the browser is not running. |
| Stop | All processes stopped; port 8000 was free. |

## Test suite

`make check` (Node 24.13.1): **593 passed, 35 skipped** (opt-in live tests), 1 existing Starlette deprecation
warning. Astro check: 16 files, 0 errors, 0 warnings, 2 existing hints.

## Not verified here

- **The nine sign-in connectors.** Nobody signed in to Notion, Linear, Sentry, Atlassian, Vercel, Supabase, Stripe,
  Canva or Figma, and no OAuth client was registered. They stay "not tested yet".
- The five open connectors were not called in this run. They were checked by listing their tools when the catalog was
  built.
- The browser from a chat or from `leocode` with a real model. No model was connected, so the CLI relay that `leocode`
  uses was called directly instead.
- The Settings page in a browser. Only the API was checked.
- Linux and WSL2. Only macOS was run.
- Setup time on an empty machine. npm and uv caches were already warm.
- The browser safety test against all local and private addresses. This run checked only 127.0.0.1:8000. The full
  set is in `tests/test_browser_live.py`, which passed when the browser was built. It is opt-in:
  `deploy/browser/install.sh && LEO_BROWSER_TEST=1 uv run --frozen pytest tests/test_browser_live.py -v`.
