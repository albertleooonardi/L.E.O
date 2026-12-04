"""Drawing the tree of agents: in the prompt while it works, and in full in /usage."""
from prompt_toolkit.utils import get_cwidth
from rich.console import Console

from leo_cli import theme, treeview
from leo_cli.ui import glyphs

G = glyphs(unicode=True)


def node(node_id, parent='main', status='working', task=None, model='light-m', kind='worker'):
    return {'id': node_id, 'parent': parent, 'kind': kind, 'level': 1, 'task': task or f'task {node_id}', 'model': model, 'status': status, 'attempt': 1}


def tree(*children, root_status='planning'):
    nodes = {'main': node('main', None, root_status, 'the task', 'strong-m', 'root')}
    for child in children:
        nodes[child['id']] = child
    return nodes


def lines(fragments):
    text = ''.join(t for _, t in fragments)
    assert not fragments or text.endswith('\n')
    return text.splitlines()


def full_text(nodes, usage=None, **kwargs):
    console = theme.apply(Console(record=True, width=120, color_system=None))
    console.print(treeview.full(nodes, usage or {}, G, **kwargs))
    return console.export_text()


def test_rows_nest_with_branches_and_order():
    nodes = tree(node('a', status='accepted', task='Auth module', kind='manager'), node('a1', 'a', 'accepted', 'Login route'), node('a2', 'a', 'working', 'Tests'),
                 node('b', status='waiting', task='Docs'))
    out = lines(treeview.live(nodes, {}, 100, 60, G, 0, {'a2': 'bash(pytest)'}))
    assert out[0].startswith(f'{G.agent} strong-m')
    assert out[1].startswith(f'{G.tee} {G.ok} Auth module') and out[2].startswith(f'{G.pipe}{G.tee} {G.ok} Login route')
    assert out[3].startswith(f'{G.pipe}{G.elbow} ') and 'Tests' in out[3] and 'bash(pytest)' in out[3]
    assert out[4].startswith(f'{G.elbow} {G.idle} Docs') and 'waiting' in out[4]


def test_a_parent_with_work_to_judge_reads_reviewing():
    out = lines(treeview.live(tree(node('a', status='in_review')), {}, 100, 60, G, 0))
    assert 'reviewing' in out[0] and 'in review' in out[1]


def test_usage_appears_on_the_rows():
    out = lines(treeview.live(tree(node('a')), {'a': {'calls': 2, 'input_tokens': 3000, 'output_tokens': 400, 'cost': 0}}, 100, 60, G, 0))
    assert '3.4K' in out[1]


def test_finished_branches_collapse_first():
    many = [node(f'f{n}', status='accepted') for n in range(3)] + [node(f'w{n}', status='waiting') for n in range(2)] + [node('now')]
    out = lines(treeview.live(tree(*many), {}, 100, 15, G, 0))  # 5 lines.
    assert len(out) == 5 and '3 finished' in out[1] and 'task w0' in out[2] and 'task now' in out[4]
    assert not any('task f0' in line for line in out)
    out = lines(treeview.live(tree(*many), {}, 100, 12, G, 0))  # 4 lines: the waiting ones go too.
    assert len(out) == 4 and '3 finished' in out[1] and '2 waiting' in out[2] and 'task now' in out[3]


def test_a_finished_parent_of_working_children_stays():
    out = lines(treeview.live(tree(node('a', status='planning', kind='manager'), node('a1', 'a', 'accepted'), node('a2', 'a', 'accepted'), node('a3', 'a', 'working')), {}, 100, 12, G, 0))
    assert any('task a3' in line for line in out) and any('task a ' in line or line.endswith('planning') for line in out)


def test_the_tree_fits_short_and_narrow_terminals():
    nodes = tree(*[node(f'n{i}', task='a very long task description that cannot possibly fit on the line') for i in range(12)])
    out = lines(treeview.live(nodes, {'n0': {'calls': 1, 'input_tokens': 900, 'output_tokens': 9, 'cost': 0}}, 50, 10, G, 0, {'n0': 'bash(a very long command that also cannot fit at all)'}))
    assert len(out) == 3 and all(get_cwidth(line) <= 50 for line in out), out
    assert 'more' in out[-1]


def test_a_narrow_row_keeps_its_status_and_clips_the_task():
    out = lines(treeview.live(tree(node('a', status='retrying', task='x' * 80)), {}, 50, 60, G, 0))
    assert 'retrying' in out[1] and 'xxx' in out[1] and G.ellipsis in out[1] and get_cwidth(out[1]) <= 50


def test_never_more_than_ten_lines():
    assert len(lines(treeview.live(tree(*[node(f'n{i}') for i in range(12)]), {}, 100, 100, G, 0))) == 10


def test_ascii_terminals_get_ascii():
    plain = glyphs(unicode=False)
    nodes = tree(node('a', status='accepted'), node('b', status='failed'), node('c', status='waiting'), node('d'), node('e', status='retrying'))
    text = ''.join(t for _, t in treeview.live(nodes, {}, 100, 60, plain, 3))
    assert text.isascii(), text
    console = theme.apply(Console(record=True, width=120, color_system=None))
    console.print(treeview.full(nodes, {}, plain))
    assert console.export_text().isascii()


def test_model_names_are_shortened():
    assert treeview.short_model('nvidia/nemotron-3-ultra:free') == 'nemotron-3-ultra' and treeview.short_model(None) == ''


def test_usage_adds_up_from_the_ledger():
    def row(stage, status='completed', tokens=(100, 10), cost=0.5):
        return {'stage': stage, 'status': status, 'input_tokens': tokens[0], 'output_tokens': tokens[1], 'cost': cost}

    usage = treeview.agent_usage([row('agent:main:1'), row('agent:main:2'), row('agent:sub-1:1'), row('agent:compact:1'), row('agent:sub-1:2', 'failed'),
                                  row('agent:compact:sub-1:2')])
    assert usage['main'] == {'calls': 2, 'input_tokens': 200, 'output_tokens': 20, 'cost': 1.0}
    assert usage['sub-1']['calls'] == 1 and usage['compact']['calls'] == 2, 'a failed call is not counted; summaries count apart from agents'


def test_the_full_view_shows_every_agent_with_its_usage():
    many = [node(f'n{i}', status='accepted', task=f'piece {i}') for i in range(12)]
    usage = {'n3': {'calls': 2, 'input_tokens': 3000, 'output_tokens': 400, 'cost': 0.25}, 'compact': {'calls': 1, 'input_tokens': 10, 'output_tokens': 5, 'cost': 0}}
    out = full_text(tree(*many, root_status='done'), usage)
    assert all(f'piece {i}' in out for i in range(12)) and '3.4K' in out and '$0.2500' in out and 'context summaries' in out


def test_a_stopped_run_does_not_show_working():
    nodes = tree(node('a'), node('b', status='retrying'), node('c', status='accepted'))
    out = full_text(nodes, run_status='cancelled')
    assert 'stopped' in out and 'working' not in out and 'retrying' not in out and 'accepted' in out


# -- the ASCII graph -----------------------------------------------------------------------------

def art(nodes, usage=None, width=100, **kwargs):
    found = treeview.graph(nodes, usage or {}, width, **kwargs)
    return found.plain.splitlines() if found is not None else None


def test_a_root_alone_is_still_drawn():
    usage = {'main': {'calls': 3, 'input_tokens': 10600, 'output_tokens': 3300, 'cost': 0}}
    out = art(tree(root_status='done'), usage)
    assert out[0].startswith('╭─ ◆ ROOT') and out[0].endswith('✔ done ─╮') and out[-1].startswith('╰─') and out[-1].endswith('╯')
    assert len(out) == treeview.BOX_HEIGHT and len({len(line) for line in out}) == 1, 'a closed box, every row the same width'
    text = '\n'.join(out)
    assert 'the task' in text and 'strong-m' in text and '3 calls' in text and '13.9K' in text and 'free' in text


def test_children_hang_under_their_parent_with_connectors():
    nodes = tree(node('a', status='accepted', task='Auth module', kind='manager', model='standard-m'), node('a1', 'a', 'accepted', 'Login route'),
                 node('a2', 'a', 'working', 'Tests'), node('b', status='waiting', task='Docs', model=None))
    out = art(nodes, width=100)
    text = '\n'.join(out)
    assert all(word in text for word in ('ROOT', 'MANAGER', 'WORKER', 'Auth module', 'Login route', 'Tests', 'Docs', 'accepted', 'working', 'waiting'))
    assert all(len(line) <= 100 for line in out)
    row = lambda word: next(i for i, line in enumerate(out) if word in line)  # noqa: E731
    assert row('the task') < row('Auth module') == row('Docs') < row('Login route') == row('Tests')
    column = lambda word: out[row(word)].index(word)  # noqa: E731
    assert column('Login route') < column('Auth module') < column('Tests')
    bars = [i for i, line in enumerate(out) if '╭' in line and '┴' in line and '╮' in line and '│' not in line]
    assert len(bars) == 2, 'a branch joins each set of siblings'
    assert '┬' in out[bars[0] - 1], 'it leaves from under the parent'
    assert out[bars[0] + 1].count('▾') == 2 and out[bars[1] + 1].count('▾') == 2, 'an arrow into every child'


def test_one_child_is_a_straight_line():
    out = art(tree(node('a', status='working')))
    joint = next(i for i, line in enumerate(out) if line.strip() == '│')
    assert out[joint + 1].strip() == '▾' and out[joint].index('│') == out[joint + 1].index('▾') == out[joint - 1].index('┬')


def test_boxes_shrink_to_fit_then_it_gives_up():
    many = tree(*[node(f'n{i}', status='accepted', task=f'piece number {i}') for i in range(3)])
    wide, narrow = art(many, width=100), art(many, width=60)
    assert len(wide[0]) > len(narrow[0]) and all(len(line) <= 60 for line in narrow)
    assert art(many, width=30) is None, 'three boxes do not fit in 30 columns'
    assert art(tree(), width=30) is not None and art(tree(), width=8) is None
    for box in treeview.BOX_WIDTHS:  # The smallest box still closes its borders.
        out = art(tree(node('a', status='retrying', kind='manager')), width=box)
        assert out and all(len(line) <= box for line in out)


def test_the_graph_is_ascii_when_the_terminal_is():
    out = '\n'.join(art(tree(node('a', task='修复 the “bug” — now', model='vendor/模型:free')), {'a': {'calls': 1, 'input_tokens': 5}}, unicode=False))
    assert out.isascii() and 'the' in out and '+- * ROOT' in out and '+- o WORKER' in out and 'v' in out
    unicode = '\n'.join(art(tree(node('a', task='修复 the bug'))))
    assert '修' not in unicode, 'wide characters would break the columns'


def test_retries_and_stops_show_in_the_box():
    retrying = dict(node('a', status='retrying'), attempt=2)
    assert 'try 2/3' in '\n'.join(art(tree(retrying)))
    assert 'stopped' in '\n'.join(art(tree(node('a')), run_status='cancelled'))


def test_the_totals_line_counts_agents_and_what_they_used():
    nodes = tree(node('a', status='accepted'), node('b', status='failed'))
    usage = {'main': {'calls': 2, 'input_tokens': 1000, 'output_tokens': 500, 'cost': 0}, 'a': {'calls': 1, 'input_tokens': 100, 'output_tokens': 0, 'cost': 0}}
    assert treeview.totals_line(nodes, usage) == '3 agents · 1 accepted · 1 failed · 3 calls · 1.6K tokens · free'


def test_a_root_alone_has_one_live_line():
    assert len(lines(treeview.live(tree(), {}, 100, 60, G, 0))) == 1
    assert treeview.live({}, {}, 100, 60, G, 0) == []


def test_markers_show_fallback_self_review_and_skips():
    nodes = tree({**node('a', status='working'), 'fell_back_to': 'standard'},
                 {**node('b', status='accepted'), 'self_reviewed': True},
                 {**node('c', status='skipped'), 'after': ['a']})
    for g in (G, glyphs(unicode=False)):
        console = theme.apply(Console(record=True, width=120, color_system=None))
        console.print(treeview.full(nodes, {}, g))
        out = console.export_text()
        assert 'on standard' in out and 'self-reviewed' in out and 'skipped' in out and 'after a' in out
    live = '\n'.join(lines(treeview.live(nodes, {}, 100, 60, G, 0)))
    assert 'on standard' in live and 'skipped' in live


def test_rows_name_the_service():
    nodes = tree({**node('a', model='openrouter/x/yonder:free'), 'service': 'OpenRouter'})
    assert 'OpenRouter · yonder' in full_text(nodes)


def test_the_calls_view_names_agent_service_and_status():
    from leo_cli.panels import calls_view

    def row(at, stage, provider, model, status='completed'):
        return {'created_at': at, 'stage': stage, 'provider': provider, 'model': model, 'status': status, 'input_tokens': 1200, 'output_tokens': 210}

    rows = [row(0, 'agent:main:1', 'OpenRouter · NVIDIA: Nemotron 3 Ultra (free)', 'openrouter/nvidia/nemotron-3-ultra:free'),
            row(1, 'agent:sub-2c3f1949:1', 'OpenRouter · LiquidAI: LFM3', 'openrouter/liquid/lfm-3-1.7b:free', 'failed'),
            row(2, 'agent:compact:sub-2c3f1949:1', 'ChatGPT (Codex) · gpt-6-astra', 'gpt-6-astra')]
    console = theme.apply(Console(record=True, width=140, color_system=None))
    console.print(calls_view(rows, G))
    out = console.export_text()
    assert 'root' in out and 'sub-2c3f1949' in out and 'failed' in out
    assert 'compaction' in out and '(for sub-2c3f1949)' in out and 'ChatGPT (Codex)' in out and 'OpenRouter' in out
    assert '1.2K' in out, 'tokens are shown short, as /usage shows them'
