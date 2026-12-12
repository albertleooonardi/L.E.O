import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const now = Date.now() / 1000;
const models = [{ id: 'model-a', model: 'sample-model', name: 'Sample', base_url: 'https://sample.test/v1',
  enabled: true, free: true, has_key: true, tier: 'standard', skills: [], local: false }];
const usage = { calls: 1, completed: 1, input_tokens: 12, output_tokens: 23, estimated: false, uncertain: 0,
  in_progress: 0, elapsed_ms: 100, reserved_tokens: 0, role_tokens: {}, cost: .01 };
const chat = { id: 'chat-1', title: 'Test chat', active_run: 'run-1', updated_at: now };
const run = { id: 'run-1', conversation_id: chat.id, status: 'running', mode: 'quick', usage: {}, created_at: now };

async function mockApi(page: Page, state: () => 'low' | 'blocked' | 'unknown', running = false) {
  await page.route('**/api/**', async route => {
    const { pathname, searchParams } = new URL(route.request().url());
    const reading = state();
    if (pathname === '/api/runs/run-1/events') {
      return route.fulfill({ contentType: 'text/event-stream', body:
        'id: 1\nevent: budget\ndata: {"calls":[3,8],"tokens":[12000,200000],"cost":[0.01,0.5],"seconds":[42,600]}\n\n' });
    }
    const fixtures: Record<string, unknown> = {
      '/api/auth/me': { id: 'user-1', username: 'Tester', identities: [] },
      '/api/auth/status': { signed_in: true, username: 'Tester' },
      '/api/auth/providers': { providers: [] },
      '/api/health': { agent: false },
      '/api/connections': models,
      '/api/settings': { mode: 'auto', routing: 'auto', system_prompt: '', generator_id: 'model-a' },
      '/api/presets': [],
      '/api/skills': [],
      '/api/conversations': running ? [chat] : [],
      '/api/conversations/chat-1': { ...chat, conversation: chat, messages: [], runs: [run] },
      '/api/runs/run-1': run,
      '/api/accounts': { accounts: [], providers: [] },
      '/api/allowances': { as_of: now, groups: [{ scope: 'model:model-a', label: 'Sample', models: ['sample-model'],
        connections: ['model-a'], state: reading, allowances: reading === 'unknown' ? [] : [{
          unit: 'requests', window: 'day', left: reading === 'blocked' ? 0 : 9, limit: 50, used: 41,
          resets_at: now + 3600, source: 'counted', as_of: now, state: reading,
        }] }] },
      '/api/usage': { totals: usage, context_tokens: 100, models: [{ ...usage, provider: 'Sample',
        model: 'sample-model', roles: {}, by_origin: { web: {}, cli: {} } }], conversations: [], recent_calls: [],
        daily: [{ day: new Date().toISOString().slice(0, 10), model: 'sample-model',
          calls: searchParams.get('range') === 'today' ? 1 : 2, cost: .01, input_tokens: 12, output_tokens: 23 }] },
    };
    await route.fulfill({ json: fixtures[pathname] ?? [] });
  });
}

test('account usage shows an accessible allowance meter, origins, and history', async ({ page }) => {
  await mockApi(page, () => 'low');
  await page.goto('/usage/');
  const section = page.getByRole('region', { name: 'Allowances' });
  const meter = section.getByRole('meter', { name: 'requests used' });
  await expect(meter).toHaveAttribute('aria-valuetext', '9 of 50 requests left today');
  await expect(page.getByRole('cell', { name: 'Both' })).toBeVisible();
  await expect(page.locator('#usage-chart canvas')).toBeVisible();
  const updated = page.waitForResponse(response => response.url().includes('/api/usage?range=today'));
  await page.getByLabel('Date range').selectOption('today');
  await updated;
  await page.getByLabel('Measure').selectOption('calls');
  await expect(page.locator('#usage-chart-summary')).toContainText('Daily calls in UTC');
  expect((await new AxeBuilder({ page }).include('#allowances-list').analyze()).violations).toEqual([]);
});

test('composer shows low and blocked states and hides unreported values', async ({ page }) => {
  let state: 'low' | 'blocked' | 'unknown' = 'low';
  await mockApi(page, () => state);
  await page.goto('/');
  const chip = page.locator('#allowance-toggle');
  await expect(chip).toContainText('~9 left');
  await chip.click();
  await expect(page.locator('#allowance-popover').getByRole('meter')).toBeVisible();
  await page.getByRole('button', { name: 'Dismiss' }).click();
  await expect(page.getByRole('link', { name: 'View allowances' })).toBeHidden();
  state = 'blocked';
  await page.reload();
  await expect(chip).toContainText('Blocked until');
  state = 'unknown';
  await page.reload();
  await expect(chip).toBeHidden();
});

test('run renders the live budget event', async ({ page }) => {
  await mockApi(page, () => 'low', true);
  await page.addInitScript(() => localStorage.setItem('leo-active-chat', 'chat-1'));
  await page.goto('/');
  const budget = page.locator('#run-live .run-budget');
  await expect(budget).toContainText('3 of 8 calls');
  await expect(budget).toContainText('0:42 of 10:00');
});

test('a failed older usage request does not show an error over newer data', async ({ page }) => {
  await mockApi(page, () => 'low');
  await page.goto('/usage/');
  await expect(page.locator('#usage-updated')).toContainText('Updated');
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  await page.route('**/api/usage?range=30d', async route => { await gate; await route.fulfill({ status: 500, json: { detail: 'late failure' } }); });
  await page.getByLabel('Date range').selectOption('30d'); // Held back until the newer request has finished.
  const newer = page.waitForResponse(response => response.url().includes('/api/usage?range=today'));
  await page.getByLabel('Date range').selectOption('today');
  await newer;
  await expect(page.locator('#toast')).toBeHidden();
  const older = page.waitForResponse(response => response.url().includes('range=30d'));
  release();
  await older;
  await page.waitForTimeout(200);
  await expect(page.locator('#toast')).toBeHidden();
});
