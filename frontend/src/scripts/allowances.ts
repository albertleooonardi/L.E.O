import { node } from './usage-ui';

export type Allowance = {
  unit: string; window: string; source: string; state: State;
  used: number | null; limit: number | null; left: number | null; resets_at: number | null; as_of: number;
};
type State = 'blocked' | 'low' | 'ok' | 'unknown' | 'unlimited';
export type AllowanceGroup = { scope: string; label: string; models: string[]; connections: string[]; state: State; allowances: Allowance[] };
export type AllowanceReport = { as_of: number; groups: AllowanceGroup[] };

export const localTime = (stamp: number) => new Date(stamp * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
const amount = (n: number) => n.toLocaleString(undefined, { maximumFractionDigits: 2 });
const sources: Record<string, string> = { provider: 'reported by provider', headers: 'from response headers', learned: 'from a rate-limit response', counted: 'about · counted by L.E.O.' };
const windows: Record<string, string> = { minute: 'per minute', day: 'today', '5h': 'in this 5-hour window', week: 'this week', review_5h: 'in this 5-hour review window', review_week: 'this review week' };

export function worst(group?: AllowanceGroup) {
  return group?.allowances.find(a => a.state === group.state);
}

export function stateLabel(group?: AllowanceGroup) {
  if (!group || group.state === 'unknown') return 'Limits not reported';
  if (group.state === 'unlimited') return 'Local · no limit';
  const reset = worst(group)?.resets_at;
  if (group.state === 'blocked') return reset ? `Blocked until ${localTime(reset)}` : 'Limit reached';
  return group.state === 'low' ? 'Low' : 'OK';
}

export function allowanceText(a: Allowance) {
  const unit = a.unit.replaceAll('_', ' ');
  if (a.unit === 'dollars') {
    if (a.used != null) return `$${amount(a.used)}${a.limit == null ? '' : ` of $${amount(a.limit)}`} used on this key`;
    if (a.left != null) return `$${amount(a.left)} left`;
  }
  if (a.left == null) return a.limit != null ? `${amount(a.limit)} ${unit} limit` : 'Limits not reported';
  const result = a.unit === 'percent' ? `${amount(a.left)}% left` : `${amount(a.left)}${a.limit == null ? '' : ` of ${amount(a.limit)}`} ${unit} left`;
  return `${result}${windows[a.window] ? ' ' + windows[a.window] : ''}`;
}

const WINDOW_SECONDS: Record<string, number> = { minute: 60, day: 86400, '5h': 18000, week: 604800, review_5h: 18000, review_week: 604800 };
const fromNow = (seconds: number) => {
  if (seconds <= 0) return 'now';
  const m = Math.round(seconds / 60), d = Math.floor(m / 1440), h = Math.floor((m % 1440) / 60);
  return d ? `${d}d ${h}h` : h ? `${h}h ${m % 60}m` : m ? `${m}m` : `${Math.round(seconds)}s`;
};

/** Share of the limit already used (0-100), or null when the reading has no limit to compare against. */
export function usedPercent(a: Allowance) {
  if (a.unit === 'percent' && a.left != null) return Math.min(100, Math.max(0, 100 - a.left));
  if (!a.limit) return null;
  const used = a.used ?? (a.left != null ? a.limit - a.left : null);
  return used == null ? null : Math.min(100, Math.max(0, 100 * used / a.limit));
}

/** Fraction of the allowance window that has passed, so spend can be judged against time. */
export function elapsedPercent(a: Allowance, now = Date.now() / 1000) {
  const length = WINDOW_SECONDS[a.window];
  if (!length || !a.resets_at) return null;
  return Math.min(100, Math.max(0, 100 * (1 - (a.resets_at - now) / length)));
}

export function allowanceMeter(a: Allowance) {
  const text = allowanceText(a);
  const item = node('div', '', 'allowance-reading');
  item.dataset.state = a.state;
  const used = usedPercent(a);
  const head = node('div', '', 'allowance-head');
  head.append(node('span', windows[a.window] ? windows[a.window][0].toUpperCase() + windows[a.window].slice(1) : a.window, 'allowance-window'));
  if (used != null) head.append(node('strong', `${Math.round(used)}% used`, 'allowance-percent'));
  item.append(head);
  if (used != null) {
    const meter = node('div', '', 'meter allowance-meter');
    meter.setAttribute('role', 'meter');
    meter.setAttribute('aria-label', `${a.unit.replaceAll('_', ' ')} used`);
    meter.setAttribute('aria-valuemin', '0');
    meter.setAttribute('aria-valuemax', '100');
    meter.setAttribute('aria-valuenow', String(Math.round(used)));
    meter.setAttribute('aria-valuetext', text);
    const fill = node('span');
    fill.style.width = `${used}%`;
    meter.append(fill);
    const elapsed = elapsedPercent(a);
    if (elapsed != null) {
      const pace = node('i', '', 'allowance-pace');
      pace.style.left = `${elapsed}%`; pace.title = `${Math.round(elapsed)}% of the window has passed`;
      meter.append(pace);
      item.dataset.pace = used > elapsed + 10 ? 'fast' : 'steady';
    }
    item.append(meter);
  }
  item.append(node('span', text));
  const reset = a.resets_at ? `resets in ${fromNow(a.resets_at - Date.now() / 1000)} (${localTime(a.resets_at)}) · ` : '';
  const detail = node('small', `${reset}${sources[a.source] || a.source} · as of ${localTime(a.as_of)}`);
  if (a.resets_at && a.resets_at % 86400 === 0) detail.title = `Resets at 00:00 UTC, ${localTime(a.resets_at)} your time`;
  item.append(detail);
  if (item.dataset.pace === 'fast') item.append(node('small', 'Using the allowance faster than time is passing.', 'allowance-pace-note'));
  return item;
}

export function allowanceCard(group: AllowanceGroup) {
  const card = node('article', '', 'allowance-card');
  card.append(node('strong', group.label), node('small', stateLabel(group)));
  if (group.models.length > 1) card.append(node('small', group.models.join(', ')));
  for (const allowance of group.allowances) card.append(allowanceMeter(allowance));
  return card;
}
