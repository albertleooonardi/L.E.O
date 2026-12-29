# Codex benchmark

From the L.E.O. repository root, run with Python 3, Git, and an authenticated Codex CLI:

```sh
python3 evals/benchmark.py --model gpt-6.2-sol --pairs 1
```

Use `--pairs 3` for an initial comparison. Each pair runs two fresh Codex sessions with the same model, reasoning effort, task, and fixture. Only the L.E.O. session gets the repository skill and an explicit invocation. The grader stays outside the task workspace until Codex exits. The runner installs the skill in a temporary repository for each L.E.O. run and cleans up afterward. It ignores the user config in both arms. Baseline means the repository copy of L.E.O. is absent, so run from a Codex profile without a user-level L.E.O. installation.

JSONL output separates grading outcomes from infrastructure failures. Use input plus output tokens for total spend. Cached input is a subset of input. Report tokens per pass only if usage is available for all attempts in the group and at least one passed.

The paired fixture measures Quick mode on a parser fix.

## Full Codex mode suite

```sh
PYTHONDONTWRITEBYTECODE=1 python3 evals/features.py --model gpt-6.2-sol
```

Quick and Multitask have baseline comparisons. Long Run, Status, Compact, and Resume run in separate ephemeral sessions over a shared disposable workspace. Before Resume, the runner changes a dependency and confirms the earlier integration check now fails. Review and Review Plan use seeded problems and verify that the reviewed files remain unchanged.

The suite checks Markdown compaction across fresh sessions and sequential Multitask execution. Native context compaction, worker swarms, and exact context ceilings require separate host-level instrumentation. The command traces, outcome checks, and usage counts are included in the feature-suite JSONL.

## Full-app comparison

```sh
PYTHONDONTWRITEBYTECODE=1 python3 evals/full_app.py --model gpt-6.2-sol --artifacts /tmp/leo-reading-list
```

Both arms build a reading-list web app from the same specification in fresh repositories. L.E.O. runs in Long Run mode. The external WSGI grader checks SQLite persistence, the JSON API, input validation, HTML escaping, form submission, and the presence of labeled controls. The optional artifact directory receives both generated apps and their run instructions. The pair runs concurrently, so treat elapsed times as observational.

## Animated landing-page comparison

```sh
PYTHONDONTWRITEBYTECODE=1 python3 evals/landing_page.py --model gpt-6.2-sol --artifacts /tmp/leo-canopy-sites
node evals/grade_landing_page.mjs /tmp/leo-canopy-sites
```

The first command installs a shared Astro and Tailwind starter, gives both Codex sessions the same brief, and saves their source and built sites. The second needs Chrome. Set `CHROME_BIN` if Chrome is installed outside the default macOS application path. The browser grader captures desktop and mobile and checks working navigation targets, layout overflow, animation, and reduced motion. The automated score is functional. Use the screenshots to compare the visual output separately.

## Inventory reservation API comparison

```sh
PYTHONDONTWRITEBYTECODE=1 python3 evals/reservations.py --model gpt-6.2-sol --artifacts /tmp/leo-reservation-apps
```

Both agents build a SQLite inventory API from the same empty starter and spec. The external grader drives the public WSGI interface, reopens the database, and starts batches of concurrent requests. It checks that stock cannot be oversold, replayed orders share one reservation, and repeated cancellations restore stock once. The optional artifact directory saves each implementation. Both builds run concurrently.

The updated fixture also injects a real SQLite write failure, checks that stock is unchanged, removes the fault, and retries the same request. To reproduce the three-way comparison with the prior entrypoint and the same reference files:

```sh
prior_dir=$(mktemp -d)
cp -R skills/leo "$prior_dir/leo"
cp evals/fixtures/prior-leo/SKILL.md "$prior_dir/leo/SKILL.md"
PYTHONDONTWRITEBYTECODE=1 python3 evals/reservations.py --model gpt-6.2-sol \
  --prior-skill "$prior_dir/leo" --artifacts /tmp/leo-reservation-retest
```

## Animated ASCII koi pond

```sh
PYTHONDONTWRITEBYTECODE=1 python3 evals/koi_pond.py --model gpt-6.2-sol --artifacts /tmp/leo-koi-ponds
node evals/grade_koi_pond.mjs /tmp/leo-koi-ponds
```

The first command sends the supplied brief to both Codex sessions and saves their standalone HTML. The second uses local headless Chrome to sample both canvases for a minute, exercise controls and reduced motion, and make a silent, labeled side-by-side WebM. Its motion and control probes use the saved apps' JavaScript state names. If regenerated apps use different names, adapt the probes before interpreting their results. Set `CHROME_BIN` for a nondefault Chrome installation.
