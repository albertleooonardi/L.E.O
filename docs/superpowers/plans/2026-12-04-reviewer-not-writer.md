# The Reviewer Is Never the Writer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** no answer or child's work is ever reviewed by the model that wrote it; when no other model can review, the work is kept and labelled unreviewed.

**Architecture:** `Orchestrator.candidates()` gains a hard `exclude` (models dropped, not sorted last); the chat reviewer always excludes `state["last_generator"]`, even when assigned in Settings. `execute()` skips the review when no reviewer is left. In the tree, `tool_review_work` routes the verdict to another model when the parent ran on the child's model, or marks the child `not_reviewed`.

**Tech Stack:** Python 3, FastAPI backend, pytest (async), httpx MockTransport; Astro/TS frontend.

**Spec:** Part 2 of `docs/superpowers/plans/2026-12-04-cover-the-weaknesses.md` (untracked, in the main checkout).

## Global Constraints

- Branch `reviewer-not-writer` from `main`. No database schema changes (usage is JSON, so new usage keys are fine).
- Event text, verbatim: `Not reviewed: no model other than the writer is available.`
- Tests: `uv run pytest -v` (root) and `cd leo-cli && uv run pytest -v`.

## Review Focus

- A run resumed after its review completed must replay the review, not skip it because candidates changed.
- A repair written by a different fallback model changes `last_generator`: the next review excludes the new writer.
- Planner/agent roles keep today's ordering; only `reviewer` and explicit `exclude` drop models.
- The tree's second-opinion call must not count as the parent's own model switch (no pin move).
- Old sessions with `self_reviewed` nodes still render in the CLI tree view.

---

### Task 1: Chat reviewer drops the writer

**Files:** Modify `backend/orchestrator.py` (`candidates`, `call`, review loop in `execute`, `usage`); Test `tests/test_orchestrator.py`.

**Interfaces:** Produces `candidates(..., exclude=None)` and `call(..., exclude=None)`; `exclude` is an iterable of model names removed from the choices. `usage()["unreviewed"]: bool`.

- [ ] Tests: `test_one_model_skips_the_review_and_labels_the_answer` (one provider, reviewed mode → 1 call, `usage["unreviewed"] is True`, event message equals the constant); `test_two_models_reviewer_differs_from_writer` (review request model != generator model); `test_assigned_reviewer_equal_to_writer_is_replaced` (`reviewer_id` = writer → the other connection reviews).
- [ ] Run, see them fail.
- [ ] Implement: in `candidates`, for `role == "reviewer"` add `last_generator` to `exclude` and filter choices; in `execute`, before an unreplayed `reviewing_{attempt}`, if `candidates("reviewer")` is empty, set `state["unreviewed"]=True`, emit a `warning` event with the constant, break.
- [ ] Fix existing tests that relied on a single model reviewing itself (give them a second connection).
- [ ] Run suite, commit.

### Task 2: Tree review never by the child's model

**Files:** Modify `backend/tree.py` (`tool_review_work`, `run` summary); Test `leo-cli/tests/test_tree.py`.

- [ ] Tests: when the parent's step ran on the child's model and another model exists, a second-opinion call (`second_review_<agent>`) on a model outside the child's models decides the verdict; when none exists, the child is `not_reviewed` and the warning equals the constant. Replace the `self_reviewed` assertions.
- [ ] Implement with `self.o.call(stage, "reviewer", prompt, system=<JSON verdict>, exclude=child models)`; `parse_review` gives the verdict; issues become reject feedback.
- [ ] Run, commit.

### Task 3: UI label, README

**Files:** `frontend/src/scripts/chat.ts` (label `unreviewed` in message meta and run status), `backend/mcp_server.py` footer, `README.md` Not done list.

- [ ] Add the label, remove the README defect line, run both suites, commit, push, PR.
