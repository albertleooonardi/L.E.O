import { allowanceCard, allowanceText, stateLabel, worst, type AllowanceReport } from './allowances';
import { renderUsageChart, type Daily } from './usage-chart';
import { LEVELS, breakdowns, levelMeter, levelOf, money, node, plural, percent, seconds, share, shareBar, successRate, tokens, type Report } from './usage-ui';

// The floating header lifts off the page once content scrolls under it.
const syncScrolled = () => document.body.classList.toggle('scrolled', window.scrollY > 4);
window.addEventListener('scroll', syncScrolled, { passive: true }); syncScrolled();

const el = (id: string) => document.getElementById(id) as HTMLElement;
const time = (value: number) => new Date(value * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
const ROLE_LABELS: Record<string, string> = { agent: 'Lead agent', subagent: 'Sub-agent', compactor: 'Context compactor' };
const roleLabel = (role: string) => ROLE_LABELS[role] || role;

function row(cells: (string | HTMLElement)[], numeric: number[] = []) {
  const tr = document.createElement('tr');
  cells.forEach((cell, index) => { const td = document.createElement('td'); if (numeric.includes(index)) td.className = 'num'; typeof cell === 'string' ? td.textContent = cell : td.append(cell); tr.append(td); });
  return tr;
}
function empty(body: HTMLElement, columns: number, text: string) {
  const tr = document.createElement('tr'); const td = node('td', text, 'empty-cell') as HTMLTableCellElement; td.colSpan = columns; tr.append(td); body.replaceChildren(tr);
}
function modelCell(provider: string, model: string) {
  const wrap = node('div', '', 'model-cell'); wrap.append(node('strong', model), node('small', provider)); return wrap;
}
function inlineShare(value: number, series: string) {
  const wrap = node('div', '', 'inline-share');
  const bar = node('span', '', 'inline-bar'); bar.dataset.series = series;
  const fill = node('span'); fill.style.width = `${Math.min(value, 100)}%`; bar.append(fill);
  wrap.append(bar, node('strong', percent(value))); return wrap;
}

function renderTiles(report: Report) {
  const t = report.totals, all = t.input_tokens + t.output_tokens;
  const chats = report.conversations.filter(c => c.context);
  const busiest = chats.reduce<number>((max, c) => Math.max(max, c.context!.percent), 0);
  const tiles: [string, string, string, number | null, string?][] = [
    ['Tokens', tokens(all, t.estimated), `${percent(share(t.input_tokens, all))} input, ${percent(share(t.output_tokens, all))} output`, share(t.input_tokens, all), '0'],
    ['Call success', percent(successRate(t)), `${t.completed} of ${t.calls - (t.in_progress ?? 0)} finished calls completed${t.uncertain ? `, ${t.uncertain} uncertain` : ''}${t.in_progress ? `, ${t.in_progress} running` : ''}`, successRate(t), 'ok'],
    ['Fullest context', chats.length ? percent(busiest) : '—', chats.length ? `${levelOf(busiest).name} level, ${plural(chats.length, 'chat')} measured` : 'No completed calls yet', chats.length ? busiest : null, `lv-${levelOf(busiest).key}`],
    ['Estimated cost', money(t.cost), `${plural(report.models.length, 'model')}, ${t.completed ? seconds(Math.round(t.elapsed_ms / t.completed)) : '—'} average call`, null],
  ];
  el('usage-tiles').replaceChildren(...tiles.map(([label, value, detail, bar, series]) => {
    const tile = node('div', '', 'usage-tile');
    tile.append(node('span', label, 'tile-label'), node('strong', value, 'tile-value'));
    if (bar != null) { const track = node('span', '', 'inline-bar tile-bar'); track.dataset.series = series ?? '0'; const fill = node('span'); fill.style.width = `${Math.min(bar, 100)}%`; track.append(fill); tile.append(track); }
    tile.append(node('small', detail)); return tile;
  }));
}
function renderOverview(report: Report) {
  // Percentage of conversations at each context level.
  const levels = LEVELS.map(l => {
    const chats = report.conversations.filter(c => c.context && levelOf(c.context.percent).key === l.key).length;
    return { label: l.name, value: chats, detail: `${plural(chats, 'chat')} with context ${l.range}`, series: `lv-${l.key}` };
  });
  el('usage-overview').replaceChildren(shareBar('Chats by context level', levels, 'chats', true), ...breakdowns(report));
}
type AccountReport = Report & { daily?: Daily[] };
let allowances: AllowanceReport | undefined;
let daily: Daily[] = [];
const range = el('usage-range') as HTMLSelectElement;
const metric = el('usage-metric') as HTMLSelectElement;
function renderChart() {
  renderUsageChart(el('usage-chart'), el('usage-chart-summary'), daily, metric.value as 'tokens' | 'calls' | 'cost', range.value);
}

function renderModels(report: AccountReport) {
  const body = el('models-body'), all = report.totals.input_tokens + report.totals.output_tokens;
  if (!report.models.length) return empty(body, 10, 'No model calls yet. Send a message to see usage.');
  const ranked = [...report.models].sort((a, b) => (b.input_tokens + b.output_tokens) - (a.input_tokens + a.output_tokens));
  body.replaceChildren(...ranked.map((model, i) => {
    const m = model as typeof model & { by_origin?: { web?: unknown; cli?: unknown } };
    const group = allowances?.groups.find(g => g.models.includes(m.model));
    const reading = worst(group);
    return row([
    modelCell(m.provider, m.model),
    Object.entries(m.roles || {}).map(([role, count]) => `${roleLabel(role)} ×${count}`).join(', '),
    inlineShare(share(m.input_tokens + m.output_tokens, all), String(i % 6)),
    `${percent(successRate(m))} (${m.completed}/${m.calls - (m.in_progress ?? 0)})`,
    tokens(m.input_tokens, m.estimated), tokens(m.output_tokens, m.estimated),
    m.completed ? seconds(Math.round(m.elapsed_ms / m.completed)) : '—', money(m.cost),
    reading ? allowanceText(reading) : stateLabel(group),
    m.by_origin?.cli ? m.by_origin.web ? 'Both' : 'Leocode' : 'Web',
  ], [3, 4, 5, 6, 7]); }));
}
type CliModel = { model: string; calls: number; input_tokens: number; output_tokens: number; cost: number; estimated: boolean };
function renderCli(report: Report & { cli?: { models: CliModel[] } }) {
  const models = report.cli?.models || [];
  el('cli-section').hidden = !models.length;
  el('cli-body').replaceChildren(...models.map(m => row([m.model, String(m.calls), tokens(m.input_tokens, m.estimated), tokens(m.output_tokens, m.estimated), money(m.cost)], [1, 2, 3, 4])));
}
function renderContext(report: Report) {
  const list = el('context-list');
  if (!report.conversations.length) { list.replaceChildren(node('p', 'No conversations with model calls yet.', 'field-hint')); return; }
  list.replaceChildren(...report.conversations.map(chat => {
    const card = document.createElement('a'); card.className = 'context-card'; card.href = '/';
    card.addEventListener('click', () => { try { localStorage.setItem('leo-active-chat', chat.id); } catch {} });
    const heading = node('div', '', 'context-heading');
    heading.append(node('strong', chat.title || 'Untitled conversation'), node('span', `${plural(chat.runs, 'run')}, ${plural(chat.calls, 'call')}, ${money(chat.cost)}`));
    const all = chat.input_tokens + chat.output_tokens;
    card.append(heading, levelMeter(chat.context),
      node('small', `${tokens(all, chat.estimated)} tokens this chat: ${percent(share(chat.input_tokens, all))} input, ${percent(share(chat.output_tokens, all))} output. ${percent(share(chat.completed, chat.calls))} of calls completed.`));
    return card;
  }));
}
function renderCalls(report: Report) {
  const body = el('calls-body');
  if (!report.recent_calls.length) return empty(body, 7, 'No calls recorded yet.');
  body.replaceChildren(...report.recent_calls.map(c => {
    const status = node('span', c.status, 'call-status'); status.dataset.status = c.status;
    return row([time(c.created_at), c.conversation || '—', `${c.stage} · ${roleLabel(c.role)}`, modelCell(c.provider, c.model), status,
      c.status === 'completed' ? `${tokens(c.input_tokens, c.estimated)} / ${tokens(c.output_tokens, c.estimated)}` : 'reserved', c.elapsed_ms ? seconds(c.elapsed_ms) : '—'], [5, 6]);
  }));
}

let timer: ReturnType<typeof setTimeout> | undefined;
let requestId = 0;
async function load() {
  clearTimeout(timer);
  const request = ++requestId;
  try {
    const [response, limits] = await Promise.all([
      fetch(`/api/usage?range=${range.value}`),
      fetch('/api/allowances').catch(() => null),
    ]);
    if (request !== requestId) return;
    if (response.status === 401) throw new Error('Sign in from the chat page to view usage');
    if (!response.ok) throw new Error(`Usage request failed (${response.status})`);
    const report: AccountReport = await response.json();
    allowances = limits?.ok ? await limits.json() : undefined;
    if (request !== requestId) return;
    const cards = allowances?.groups.map(allowanceCard) || [];
    el('allowances-list').replaceChildren(...(cards.length ? cards : [node('p', 'No allowances reported.')]));
    if (JSON.stringify(daily) !== JSON.stringify(report.daily || []) || el('usage-chart').childElementCount === 0) {
      daily = report.daily || [];
      renderChart();
    }
    renderTiles(report); renderOverview(report); renderModels(report); renderCli(report); renderContext(report); renderCalls(report);
    el('usage-updated').textContent = `Updated ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}`;
    el('toast').hidden = true;
  } catch (error) {
    if (request !== requestId) return; // A newer request owns the page; its result is what the user sees.
    el('toast').textContent = error instanceof Error ? error.message : 'Unable to load usage'; el('toast').hidden = false;
  }
  // Refresh while visible so running conversations update without polling in the background.
  if (request === requestId && !document.hidden) timer = setTimeout(load, 5000);
}
range.addEventListener('change', () => { daily = []; el('usage-chart').replaceChildren(); void load(); });
metric.addEventListener('change', renderChart);
el('usage-refresh').addEventListener('click', () => void load());
document.addEventListener('visibilitychange', () => { if (!document.hidden) void load(); });
void load();
