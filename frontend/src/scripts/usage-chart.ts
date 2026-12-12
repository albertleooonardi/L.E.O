import uPlot from 'uplot';
import 'uplot/dist/uPlot.min.css';

export type Daily = { day: string; model: string; calls: number; input_tokens: number; output_tokens: number; cost: number };
type Metric = 'tokens' | 'calls' | 'cost';
const palette = ['#489ce9', '#ba83ef', '#47ac8f', '#dfaa56', '#dc7788', '#939ba7'];
const value = (row: Daily, metric: Metric) => metric === 'tokens' ? row.input_tokens + row.output_tokens : row[metric];
let plot: uPlot | undefined;
let observer: ResizeObserver | undefined;

export function renderUsageChart(host: HTMLElement, summary: HTMLElement, rows: Daily[], metric: Metric, range: string) {
  observer?.disconnect();
  plot?.destroy();
  host.replaceChildren();
  if (!rows.length) {
    summary.textContent = 'No model calls in this range.';
    return;
  }
  const totals = new Map<string, number>();
  for (const row of rows) totals.set(row.model, (totals.get(row.model) || 0) + value(row, metric));
  const models = [...totals.keys()].sort((a, b) => totals.get(b)! - totals.get(a)!);
  const top = models.slice(0, 5);
  const names = models.length > 5 ? [...top, 'Other models'] : top;
  const days = { today: 1, '7d': 7, '30d': 30 }[range] || 30;
  const today = Math.floor(Date.now() / 86400000);
  const labels = Array.from({ length: days }, (_, i) => new Date((today - days + 1 + i) * 86400000).toISOString().slice(0, 10));
  const buckets = names.map(() => labels.map(() => 0));
  const dayIndex = new Map(labels.map((day, index) => [day, index]));
  for (const row of rows) {
    const day = dayIndex.get(row.day);
    if (day === undefined) continue;
    const index = top.indexOf(row.model);
    buckets[index < 0 ? top.length : index][day] += value(row, metric);
  }
  const running: number[] = labels.map(() => 0);
  // Draw the cumulative totals back to front, leaving only each model's segment visible.
  const cumulative = buckets.map(series => series.map((n, day) => running[day] += n));
  const chart = document.createElement('div');
  chart.setAttribute('aria-hidden', 'true');
  const legend = document.createElement('ul');
  legend.className = 'allowance-chart-legend';
  for (const [i, name] of names.entries()) {
    const item = document.createElement('li');
    const swatch = document.createElement('span');
    swatch.style.backgroundColor = palette[i];
    item.append(swatch, name);
    legend.append(item);
  }
  host.append(chart, legend);
  const options: uPlot.Options = {
    width: Math.max(200, host.clientWidth), height: 220,
    scales: { x: { time: false, range: [-.6, days - .4] }, y: { range: (_u, _min, max) => [0, max > 0 ? max * 1.08 : 1] } },
    cursor: { show: false }, legend: { show: false },
    axes: [
      { stroke: '#939ba7', splits: () => labels.flatMap((_, i) => i % Math.ceil(days / 7) === 0 ? [i] : []), values: (_u, splits) => splits.map(i => labels[i]?.slice(5) || '') },
      { stroke: '#939ba7', values: (_u, splits) => splits.map(n => metric === 'cost' ? `$${n.toFixed(2)}` : n.toLocaleString()) },
    ],
    series: [{}, ...names.map((_, i) => ({ fill: palette[i], paths: uPlot.paths.bars!({ size: [.76] }), points: { show: false } })).reverse()],
  };
  plot = new uPlot(options, [labels.map((_, i) => i), ...cumulative.reverse()], chart);
  observer = new ResizeObserver(() => plot?.setSize({ width: Math.max(200, host.clientWidth), height: 220 }));
  observer.observe(host);
  summary.textContent = `Daily ${metric} in UTC. ${names.length} series. ${models[0]} has the highest total. See the models table for totals.`;
}
