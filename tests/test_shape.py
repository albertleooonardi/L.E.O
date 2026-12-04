"""leocode's flat/tree choice, calibrated on the agent benchmark: flat won `build` and `deck`, the tree won `long`."""
from backend.tree import SMALL_REPO_FILES, choose_shape
from benchmarks.agent_tasks import AGENT_TASKS, NOTES_APP, TEXTSTATS

PROMPTS = {task["id"]: task["prompt"] for task in AGENT_TASKS}
DECK = ('Create a presentation website called "All About Cookies" as a single self-contained index.html (inline CSS and JS, '
        'no external files or CDNs). It has exactly 7 slides. Navigation: Previous and Next buttons and the arrow keys.')
SPLIT = "Do these:\n- add a CSV export to reports.py\n- add dark mode to the settings page\n- write tests for the login form"


def test_one_named_file_is_flat():
    shape, reason = choose_shape(PROMPTS["fix"], len(TEXTSTATS))
    assert shape == "flat" and "textstats/core.py" in reason


def test_an_empty_workspace_is_flat():
    assert choose_shape(PROMPTS["build"], 0)[0] == "flat"
    assert choose_shape(DECK, 0)[0] == "flat"


def test_separate_kinds_of_work_make_a_tree():
    shape, reason = choose_shape(PROMPTS["long"], len(NOTES_APP))
    assert shape == "tree" and "independent parts" in reason, "long names only README.md but has code, tests, docs and research"


def test_a_list_of_tasks_makes_a_tree_unless_the_repo_is_small():
    assert choose_shape(SPLIT, 10)[0] == "tree"
    shape, reason = choose_shape(SPLIT, SMALL_REPO_FILES)
    assert shape == "flat" and "small repo" in reason


def test_an_unknown_repo_size_still_decides():
    assert choose_shape("Fix the off-by-one in pager.py", None)[0] == "flat"
    assert choose_shape(SPLIT, None)[0] == "tree"
