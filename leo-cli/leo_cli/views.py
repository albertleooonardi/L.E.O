"""Small terminal views that adapt to the width available at render time."""
import time
from collections import OrderedDict
from datetime import datetime

from rich.console import Group
from rich.table import Table
from rich.text import Text

from backend.allowances import WINDOW_SECONDS, fresh
from backend.providers import quota_group


def allowance_label(row, compact=False):
    left, limit = row["left"], row["limit"]
    unit = {"requests": "req", "tokens": "tok", "input_tokens": "input tok",
            "output_tokens": "output tok"}.get(row["unit"], row["unit"]) if compact else row["unit"].replace("_", " ")
    prefix = "~" if row["source"] == "counted" else ""
    if left is None:
        return f"${row['used']:g} used" if row["unit"] == "dollars" and row["used"] is not None else "limits not reported"
    if row["unit"] == "percent":
        return f"{prefix}{left:g}%{'' if compact else ' left'} {row['window'].replace('_', ' ')}"
    if row["unit"] == "dollars":
        return f"{prefix}${left:g} left"
    amount = f"{left:g}/{limit:g}" if limit else f"{left:g}"
    return f"{prefix}{amount} {unit}{'' if compact else ' left'}"


def current_allowances(group):
    now = time.time()
    return [a for a in group.get("allowances", []) if fresh(a, now)]


def used_percent(row):
    """Share of the limit already used (0-100), or None when the reading has no limit to compare against."""
    if row["unit"] == "percent" and row["left"] is not None:
        return min(100, max(0, 100 - row["left"]))
    limit = row["limit"]
    if not limit:
        return None
    used = row["used"] if row["used"] is not None else (limit - row["left"] if row["left"] is not None else None)
    return None if used is None else min(100, max(0, 100 * used / limit))


def elapsed_percent(row, now=None):
    """Share of the allowance window that has passed, so use can be judged against time."""
    length = WINDOW_SECONDS.get(row["window"])
    if not length or not row["resets_at"]:
        return None
    now = time.time() if now is None else now
    return min(100, max(0, 100 * (1 - (row["resets_at"] - now) / length)))


def resets_in(seconds):
    if seconds <= 0:
        return "now"
    minutes = round(seconds / 60)
    days, hours = divmod(minutes, 1440)[0], minutes % 1440 // 60
    if days:
        return f"{days}d {hours}h"
    return f"{hours}h {minutes % 60}m" if hours else f"{minutes}m" if minutes else f"{round(seconds)}s"


def allowance_group(report, model):
    return next((g for g in (report or {}).get("groups", []) if model in g["models"]), {})


class ModelList:
    def __init__(self, connections, glyphs, query='', *, request_quotas=None, synced=None):
        self.connections, self.g, self.query = connections, glyphs, query.strip().lower()
        self.request_quotas, self.synced = request_quotas or {}, synced or {}

    def allowance(self, label, detail, width, percent=None, used=None, pace=None):
        """With `used`, the bar fills with the share used and `pace` marks how much of the window has passed;
        otherwise it fills with `percent` left."""
        style = 'leo.muted' if percent is None else 'leo.error' if percent <= 0 else 'leo.warn' if percent <= 20 else 'leo.ok'
        line = Text('  ')
        if percent is not None and width >= 46:
            share = percent if used is None else used
            filled = min(10, round(share / 10))
            if 0 < share < 100:
                filled = max(1, min(9, filled))
            full, empty = ('█', '░') if self.g.dot == '●' else ('#', '-')
            cells = [full] * filled + [empty] * (10 - filled)
            if pace is not None:
                cells[min(9, int(pace / 10))] = '│' if self.g.dot == '●' else '|'
            line.append(''.join(cells[:filled]), style)
            line.append(''.join(cells[filled:]) + '  ', 'leo.muted')
        line.append(label, style)
        if detail:
            line.append(f' · {detail}', 'leo.muted')
        return line

    def quota_lines(self, provider, route, group, width):
        if self.synced.get("allowances") is not None:
            model_ids = {c["model"] for c in group}
            matched = [g for g in self.synced["allowances"]["groups"] if model_ids.intersection(g["models"])]
            if self.synced.get("allowances_offline"):
                yield self.allowance("offline · this device only", "", width)
            shown = False
            for item in matched:
                for row in current_allowances(item):
                    reset = row["resets_at"]
                    seen = f"as of {datetime.fromtimestamp(row['as_of']):%H:%M}"
                    left, limit = row["left"], row["limit"]
                    percent = 100 * left / limit if left is not None and limit else None
                    used, pace = used_percent(row), elapsed_percent(row)
                    parts = []
                    if used is not None:
                        parts.append(f"{round(used)}% used")
                    if reset:
                        parts.append(f"resets in {resets_in(reset - time.time())} ({datetime.fromtimestamp(reset):%H:%M})")
                    parts.append(seen)
                    if used is not None and pace is not None and used > pace + 10:
                        parts.append("using it faster than time passes")
                    yield self.allowance(allowance_label(row), " · ".join(parts), width, percent,
                                         used if percent is not None else None, pace if percent is not None else None)
                    shown = True
            if not shown:
                label = "local · no limit" if all(c.get("local") for c in group) else "limits not reported"
                yield self.allowance(label, "", width)
            return
        if provider == 'ChatGPT (Codex)' and route == '9Router':
            synced_at = self.synced.get('codex_quota_at')
            seen = f'as of {datetime.fromtimestamp(synced_at):%H:%M}' if synced_at else ''
            now = time.time()
            shown = False
            for window in self.synced.get('codex_quota', []):
                reset = window.get('reset_at')
                if reset is not None and reset <= now:
                    continue
                percent = window['percent_left']
                reset_label = f'resets {datetime.fromtimestamp(reset):%d %b %H:%M}' if reset else ''
                detail = ' · '.join(word for word in (reset_label, seen) if word)
                yield self.allowance(f"{window['window']} {percent:g}% left", detail, width, percent)
                shown = True
            if not shown:
                yield self.allowance('Token balance unavailable', '', width)
        if provider == 'OpenRouter':
            keys = {quota_group(c) for c in group if c['free'] and not c['local']}
            estimates = [self.request_quotas[key] for key in keys if key in self.request_quotas]
            if len(keys) == 1 and estimates:
                used, limit, reset = estimates[0]
                if reset:
                    detail = f'retry {datetime.fromtimestamp(reset):%d %b %H:%M}'
                    yield self.allowance('Free models rate limited', detail, width, 0)
                elif limit:
                    left = max(0, limit - used)
                    yield self.allowance(f'~{left}/{limit} requests left', 'free models · device estimate', width, left / limit * 100)
                else:
                    unit = 'request' if used == 1 else 'requests'
                    yield self.allowance(f'{used} completed {unit} this UTC day', 'this device · limit unavailable', width)
            else:
                yield self.allowance('Request balance unavailable', '', width)

    def __rich_console__(self, console, options):
        width, g = options.max_width, self.g
        models = [c for c in self.connections if self.query in f"{c['name']} {c['model']} {' '.join(c.get('skills') or [])}".lower()]
        enabled = sum(c['enabled'] for c in models)
        yield Text.assemble(('Models', 'leo.title'), (f'  {enabled} enabled / {len(models)} total', 'leo.muted'))
        if not models:
            yield Text('No models match that search.' if self.query else 'No models connected. Use /models add to connect a provider.', style='leo.muted')
            return
        groups = OrderedDict()
        for c in sorted(models, key=lambda c: (c['name'].split(' · ')[0].lower(), not c['enabled'], c['name'].lower())):
            route = '9Router' if '/api/cli/relay/' in c['base_url'] else 'local' if c.get('local') else 'direct'
            provider = c['name'].split(' · ')[0]
            groups.setdefault((provider, route), []).append(c)
        for (provider, route), group in groups.items():
            yield Text('')
            yield Text.assemble((provider, 'bold'), (f'  {route} · {len(group)} model' + ('s' if len(group) != 1 else ''), 'leo.muted'))
            yield from self.quota_lines(provider, route, group, width)
            table = Table(box=None, show_header=width >= 72, padding=(0, 1), width=min(width, 92), expand=True,
                          header_style='leo.muted')
            table.add_column('Model', ratio=1, overflow='fold')
            if width >= 72:
                for name in ('Strength', 'Tools', 'Cost'):
                    table.add_column(name, no_wrap=True)
            for c in group:
                label = c['name'].partition(' · ')[2] or c['model']
                name = Text.assemble((f'{g.dot if c["enabled"] else g.idle} ', 'leo.ok' if c['enabled'] else 'leo.muted'),
                                     (label, '' if c['enabled'] else 'leo.muted'))
                if not c['enabled']:
                    name.append(' · off', style='leo.muted')
                tools = 'yes' if c.get('tools') else 'no' if c.get('tools') is False else 'untested'
                cost = ('free' if c.get('free') or c.get('local') else
                        f"${c.get('input_price') or 0:g}/${c.get('output_price') or 0:g}" if c.get('input_price') is not None and c.get('output_price') is not None else 'price unknown')
                if width >= 72:
                    table.add_row(name, Text(c.get('tier', 'standard'), style='leo.muted'),
                                  Text(tools, style='leo.ok' if tools == 'yes' else 'leo.warn' if tools == 'no' else 'leo.muted'),
                                  Text(cost, style='leo.ok' if cost == 'free' else 'leo.muted'))
                else:
                    name.append(f"\n  {c.get('tier', 'standard')} · tools {tools} · {cost}", style='leo.muted')
                    table.add_row(name)
            yield table
        if any('/api/cli/relay/' in c['base_url'] for c in models):
            yield Text('\n9Router models run via your L.E.O. server.', style='leo.muted')
        if any(not c.get('free') and not c.get('local') and c.get('input_price') is not None for c in models):
            yield Text('Paid prices: input / output per 1M tokens.', style='leo.muted')


def help_section(title, rows, width):
    """Long command syntax gets its own line in small terminals, instead of crushing the explanation."""
    if width < 76:
        parts = [Text(title, style='leo.title')]
        for command, description in rows:
            parts.extend([Text(command, style='leo.accent'), Text('  ' + description, style='leo.muted')])
        return Group(*parts)
    table = Table.grid(padding=(0, 3))
    table.add_column(min_width=26, style='leo.accent')
    table.add_column(style='leo.muted')
    for command, description in rows:
        table.add_row(Text(command), Text(description))
    return Group(Text(title, style='leo.title'), table)
