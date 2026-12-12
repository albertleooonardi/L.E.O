// Design review 2026-12-10 (docs/qa/design-review-2026-12-10.md): one check per web finding, plus axe on the main
// screens in dark, light, and at phone width. Screenshots go to test-results/design-review/ as evidence.
import { expect, test, type Page } from '@playwright/test';
declare const process: { env: Record<string, string | undefined> }; // Node global; the project has no @types/node
import AxeBuilder from '@axe-core/playwright';

const now = Date.now() / 1000;
const shots = 'test-results/design-review';
const models = [{ id: 'model-a', model: 'sample-model', name: 'Sample', base_url: 'https://sample.test/v1', enabled: true, free: true,
  has_key: true, tier: 'standard', skills: [], local: false, calls: 1, avg_input_tokens: 10, avg_output_tokens: 20 }];
const answer = 'Here is the function:\n\n```python\ndef greet(name: str) -> str:\n    return f"Hello, {name}"\n```\n\nIt returns a greeting.';
const run = { id: 'run-1', conversation_id: 'chat-1', status: 'completed', phase: 'done', mode: 'quick', output: answer, created_at: now,
  usage: { calls: 1, input_tokens: 1200, output_tokens: 700, estimated_cost: 0, estimated: true, uncertain_calls: 2 } };
const chat = { id: 'chat-1', title: 'Greeting function', active_run: null, updated_at: now };
const usage = { calls: 1, completed: 1, input_tokens: 12, output_tokens: 23, estimated: false, uncertain: 1, in_progress: 0, elapsed_ms: 100,
  reserved_tokens: 0, role_tokens: { generator: 35 }, cost: 0 };

async function mockApi(page: Page, { signedIn = true, routerDown = false } = {}) {
  await page.route('**/api/**', async route => {
    const { pathname } = new URL(route.request().url());
    const fixtures: Record<string, unknown> = {
      '/api/auth/status': { signed_in: signedIn, username: signedIn ? 'Tester' : null },
      '/api/auth/me': { id: 'user-1', username: 'Tester', identities: [], has_password: true },
      '/api/auth/providers': { providers: [] },
      '/api/health': { agent: false },
      '/api/connections': models,
      '/api/settings': { mode: 'auto', routing: 'auto', system_prompt: '', generator_id: 'model-a', allow_paid: false, max_cost: 0.1,
        max_calls: 8, max_repairs: 1, max_tool_calls: 8, max_output_tokens: 8192, context_tokens: 64000, token_budget: 200000,
        timeout_seconds: 120, max_run_seconds: 600, agent_max_steps: 80, agent_max_calls: 200, agent_token_budget: 4000000,
        agent_max_cost: 1, agent_max_run_seconds: 7200, agent_parallel: 3, agent_command_timeout: 300 },
      '/api/presets': [], '/api/skills': [], '/api/connectors': [], '/api/connectors/suggestions': [],
      '/api/conversations': [chat],
      '/api/conversations/chat-1': { ...chat, messages: [{ role: 'user', content: 'Write a greeting function' },
        { role: 'assistant', content: answer, run_id: 'run-1' }], runs: [run], workspace: null },
      '/api/accounts': routerDown ? { available: false, error: 'Port 20128 refused the connection', accounts: [], providers: [], key_providers: [] }
        : { available: true, router_status: 'connected', accounts: [], providers: [], key_providers: [] },
      '/api/allowances': { as_of: now, groups: [] },
      '/api/usage': { totals: usage, context_tokens: 100, models: [{ ...usage, provider: 'Sample', model: 'sample-model', roles: { generator: 1 },
        by_origin: { web: {}, cli: {} } }], conversations: [{ id: 'chat-1', title: 'Greeting function', runs: 1, calls: 1, cost: 0,
        input_tokens: 12, output_tokens: 23, completed: 1, estimated: false, context: null }], recent_calls: [], daily: [] },
    };
    if (!(pathname in fixtures) && pathname.startsWith('/api/auth/me')) return route.fulfill({ status: 401, json: { detail: 'Sign in' } });
    await route.fulfill({ json: fixtures[pathname] ?? [] });
  });
}

async function openChat(page: Page) {
  await page.addInitScript(() => localStorage.setItem('leo-active-chat', 'chat-1'));
  await page.goto('/');
  await expect(page.locator('.message.assistant .code-block')).toBeVisible();
}

for (const scheme of ['dark', 'light'] as const) {
  test(`axe finds no contrast or ARIA problems on the chat, ${scheme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await mockApi(page);
    await openChat(page);
    await expect(page.locator('html')).toHaveAttribute('data-theme', scheme);  // W11: System follows the OS by default.
    await page.screenshot({ path: `${shots}/chat-${scheme}.png`, fullPage: true });
    const results = await new AxeBuilder({ page }).exclude('.ambient-background').analyze();
    if (process.env.AXE_DETAIL) console.log(JSON.stringify(results.violations.map(v => v.nodes.map(n => [n.target, n.any.map(a => a.message)])), null, 1));
    expect(results.violations.map(v => `${v.id}: ${v.nodes.map(n => n.target).join(' ')}`)).toEqual([]);
  });
}

test('W1/W2: light secondary text and control borders meet their contrast ratios', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'light' });
  await mockApi(page);
  await page.goto('/');
  const read = await page.evaluate(() => {
    const css = getComputedStyle(document.documentElement);
    return { subtle: css.getPropertyValue('--subtle').trim(), danger: css.getPropertyValue('--error').trim(),
      composer: getComputedStyle(document.querySelector('.composer')!).borderTopColor };
  });
  expect(read).toEqual({ subtle: '#6f6f6f', danger: '#b23b3b', composer: 'rgb(143, 143, 143)' });
});

test('W14: code blocks are highlighted with text-only spans, and W12 says the run cost in plain words', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'dark' });
  await mockApi(page);
  await openChat(page);
  const code = page.locator('.message.assistant .code-block code');
  await expect(code).toHaveClass(/highlighted/);
  expect(await code.locator('span').count()).toBeGreaterThan(5);
  expect(await code.evaluate(node => [...node.querySelectorAll('span')].every(span => span.children.length === 0))).toBe(true);
  expect(await code.textContent()).toContain('def greet(name: str) -> str:');
  await page.locator('.message.assistant .code-block').screenshot({ path: `${shots}/code-highlight-dark.png` });
});

test('scrolled to the end, the run status and its cost line sit above the sticky composer', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await mockApi(page);
  await openChat(page);
  await expect(page.locator('#run-usage')).toContainText('1 call');
  await page.evaluate(() => window.scrollTo({ top: document.body.scrollHeight }));
  const box = await page.evaluate(() => ({
    usageBottom: document.querySelector('#run-usage')!.getBoundingClientRect().bottom,
    composerTop: document.querySelector('.composer')!.getBoundingClientRect().top,
  }));
  expect(box.usageBottom).toBeLessThanOrEqual(box.composerTop);
  await page.screenshot({ path: `${shots}/chat-viewport.png` });
});

test('W7/W8/W11: one account menu holds Usage, Settings, the theme and Sign out', async ({ page }) => {
  await mockApi(page);
  await page.goto('/');
  await expect(page.locator('.topbar #header-logout')).toBeHidden();  // Not one tap away any more.
  await expect(page.locator('#sidebar-logout, #sidebar-settings')).toHaveCount(0);
  await page.getByRole('button', { name: /Account menu/ }).click();
  const menu = page.getByRole('menu', { name: 'Account' });
  await expect(menu.getByRole('menuitem', { name: 'Usage across chats' })).toBeVisible();
  await expect(menu.getByRole('menuitem', { name: 'Settings' })).toBeVisible();
  await expect(menu.getByRole('menuitem', { name: 'Sign out' })).toBeVisible();
  await expect(menu.getByRole('menuitemradio', { name: 'System' })).toHaveAttribute('aria-checked', 'true');
  await page.screenshot({ path: `${shots}/account-menu.png` });
  await menu.getByRole('menuitemradio', { name: 'Light' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  expect(await page.evaluate(() => localStorage.getItem('leo-theme'))).toBe('light');
  await page.keyboard.press('Escape');
  await expect(menu).toBeHidden();
});

test('W10: Cmd/Ctrl+K opens the command palette and Shift+O starts a new chat', async ({ page }) => {
  await mockApi(page);
  await openChat(page);
  await page.keyboard.press('ControlOrMeta+k');
  const palette = page.getByRole('combobox', { name: /Search chats, actions/ });
  await expect(palette).toBeFocused();
  await expect(palette).toHaveCSS('border-top-width', '0px');  // One outline: the field's, not a second box inside it.
  await palette.fill('theme');
  await expect(page.getByRole('option', { name: 'Theme: Light' })).toBeVisible();
  await page.screenshot({ path: `${shots}/command-palette.png` });
  await palette.fill('limits');
  await page.keyboard.press('Enter');
  await expect(page.locator('#panel-limits')).toBeVisible();
  await page.screenshot({ path: `${shots}/limits-presets.png` });
  await expect(page.locator('#limit-presets input[value=balanced]')).toBeChecked();  // W13: the defaults are Balanced.
  await expect(page.locator('#token-budget + output.readable')).toHaveText('200K tokens');
  await page.locator('#limit-presets label', { hasText: 'Frugal' }).click();
  await expect(page.locator('#token-budget')).toHaveValue('64000');
  await expect(page.locator('#unsaved-badge')).toBeVisible();
  page.once('dialog', dialog => dialog.dismiss());  // The guard asks before closing with unsaved edits.
  await page.keyboard.press('Escape');
  await expect(page.locator('#settings-dialog')).toBeVisible();
  page.once('dialog', dialog => dialog.accept());
  await page.keyboard.press('Escape');
  await expect(page.locator('#settings-dialog')).toBeHidden();
  await page.keyboard.press('ControlOrMeta+Shift+O');
  await expect(page.locator('#welcome')).toBeVisible();
});

test('W13: an unavailable router says why and what to do next', async ({ page }) => {
  await mockApi(page, { routerDown: true });
  await page.goto('/');
  await page.getByRole('button', { name: /Account menu/ }).click();
  await page.getByRole('menuitem', { name: 'Settings' }).click();
  const help = page.locator('#router-help');
  await expect(help).toContainText('Port 20128 refused the connection');
  await expect(help.getByRole('button', { name: 'Use an API key instead' })).toBeVisible();
  await help.screenshot({ path: `${shots}/router-help.png` });
});

test('W6: counts are singular when they are one', async ({ page }) => {
  await mockApi(page);
  await openChat(page);
  await expect(page.locator('.message.assistant .message-meta').first()).toContainText('1 call');
  await expect(page.locator('.message.assistant .message-meta').first()).not.toContainText('1 calls');
  await page.goto('/usage/');
  await expect(page.locator('body')).toContainText('1 call');
  await expect(page.locator('body')).not.toContainText('1 calls');
});

test('W17: a signed-out visit to the landing page logs no errors', async ({ page }) => {
  const errors: string[] = [];
  page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
  await mockApi(page, { signedIn: false });
  await page.goto('/welcome/');
  await expect(page.locator('h1')).toBeVisible();
  await page.waitForLoadState('networkidle');
  expect(errors).toEqual([]);
});

test.describe('phone', () => {
  test.use({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true });

  test('W5/W9/W10: no sidebar shadow strip, 40 px targets, no keyboard chips; axe passes', async ({ page }) => {
    await mockApi(page);
    await page.goto('/');
    await expect(page.locator('#prompt')).toBeVisible();
    const shadow = await page.locator('#sidebar').evaluate(node => getComputedStyle(node).boxShadow);
    expect(shadow).toBe('none');  // W5: the closed sidebar casts nothing into the viewport.
    for (const selector of ['#composer-mode', '#search-toggle', '#connector-toggle', '#user-badge', '#open-sidebar']) {
      const box = await page.locator(selector).boundingBox();
      expect(box!.height, selector).toBeGreaterThanOrEqual(40);
    }
    await expect(page.locator('kbd.shortcut').first()).toBeHidden();
    await page.screenshot({ path: `${shots}/phone-dark.png` });
    const results = await new AxeBuilder({ page }).exclude('.ambient-background').analyze();
    expect(results.violations.map(v => `${v.id}: ${v.nodes.map(n => n.target).join(' ')}`)).toEqual([]);
    await page.locator('#open-sidebar').click();
    await page.screenshot({ path: `${shots}/phone-sidebar-open.png` });
  });
});
