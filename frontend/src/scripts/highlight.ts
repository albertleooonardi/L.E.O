// W14: syntax highlighting for code blocks with Shiki, loaded lazily on the first closed code block.
// Shiki returns tokens, and each token becomes a <span> with textContent, so model output still never becomes HTML.
import type { HighlighterCore, ThemedToken } from 'shiki/core';

const THEMES = { light: 'github-light', dark: 'github-dark-dimmed' } as const;
const LANGS: Record<string, () => Promise<unknown>> = {
  bash: () => import('shiki/langs/bash.mjs'), c: () => import('shiki/langs/c.mjs'), cpp: () => import('shiki/langs/cpp.mjs'),
  csharp: () => import('shiki/langs/csharp.mjs'), css: () => import('shiki/langs/css.mjs'), diff: () => import('shiki/langs/diff.mjs'),
  dockerfile: () => import('shiki/langs/dockerfile.mjs'), go: () => import('shiki/langs/go.mjs'), html: () => import('shiki/langs/html.mjs'),
  java: () => import('shiki/langs/java.mjs'), javascript: () => import('shiki/langs/javascript.mjs'), json: () => import('shiki/langs/json.mjs'),
  jsx: () => import('shiki/langs/jsx.mjs'), kotlin: () => import('shiki/langs/kotlin.mjs'), markdown: () => import('shiki/langs/markdown.mjs'),
  php: () => import('shiki/langs/php.mjs'), python: () => import('shiki/langs/python.mjs'), ruby: () => import('shiki/langs/ruby.mjs'),
  rust: () => import('shiki/langs/rust.mjs'), sql: () => import('shiki/langs/sql.mjs'), swift: () => import('shiki/langs/swift.mjs'),
  toml: () => import('shiki/langs/toml.mjs'), tsx: () => import('shiki/langs/tsx.mjs'), typescript: () => import('shiki/langs/typescript.mjs'),
  yaml: () => import('shiki/langs/yaml.mjs'),
};
const ALIASES: Record<string, string> = { sh: 'bash', shell: 'bash', zsh: 'bash', console: 'bash', js: 'javascript', mjs: 'javascript',
  ts: 'typescript', py: 'python', rb: 'ruby', rs: 'rust', yml: 'yaml', md: 'markdown', 'c++': 'cpp', cs: 'csharp', docker: 'dockerfile',
  kt: 'kotlin', golang: 'go', htm: 'html', patch: 'diff' };

export function languageOf(name: string) { const key = name.toLowerCase(); const lang = ALIASES[key] || key; return lang in LANGS ? lang : null; }

let core: Promise<HighlighterCore> | null = null;
const loaded = new Set<string>();
function highlighter() {
  core ??= (async () => {
    const [{ createHighlighterCore }, { createJavaScriptRegexEngine }, light, dark] = await Promise.all([
      import('shiki/core'), import('shiki/engine/javascript'), import('shiki/themes/github-light.mjs'), import('shiki/themes/github-dark-dimmed.mjs')]);
    return createHighlighterCore({ themes: [light.default, dark.default], langs: [], engine: createJavaScriptRegexEngine() });
  })();
  return core;
}

// Theme colours are tuned for the theme's own background. On ours some miss 4.5:1 (GitHub light's red and orange on
// #fafafa), so a colour that does is darkened (light) or lightened (dark) in small steps until it passes.
const BACKGROUNDS = { light: '#fafafa', dark: '#121212' } as const;
const fixed = new Map<string, string>();
function channels(hex: string) { const h = hex.length === 4 ? hex.replace(/[0-9a-f]/gi, c => c + c).slice(1) : hex.slice(1, 7); return [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16)); }
function luminance(rgb: number[]) { const [r, g, b] = rgb.map(v => { const c = v / 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; }
function ratio(a: number[], b: number[]) { const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); }
export function readable(hex: string, theme: keyof typeof BACKGROUNDS) {
  const key = `${theme}${hex}`; const known = fixed.get(key); if (known) return known;
  const bg = channels(BACKGROUNDS[theme]); let rgb = channels(hex); const target = theme === 'light' ? 0 : 255;
  for (let step = 0; step < 20 && ratio(rgb, bg) < 4.5; step++) rgb = rgb.map(v => Math.round(v + (target - v) * 0.08));
  const out = `#${rgb.map(v => v.toString(16).padStart(2, '0')).join('')}`; fixed.set(key, out); return out;
}

type Lines = ThemedToken[][];
const cache = new Map<string, Lines>();
const key = (lang: string, code: string) => `${lang}\u0000${code}`;

function paint(code: HTMLElement, lines: Lines) {
  const fragment = document.createDocumentFragment();
  lines.forEach((line, index) => {
    for (const token of line) {
      const span = document.createElement('span');
      span.textContent = token.content;
      // Dual themes with defaultColor false give { '--shiki-light': '#…', '--shiki-dark': '#…' }; only hex values are applied.
      const style = token.htmlStyle ?? {}, light = style['--shiki-light'], dark = style['--shiki-dark'];
      if (light && /^#[0-9a-f]{3,8}$/i.test(light)) span.style.setProperty('--hl-light', readable(light, 'light'));
      if (dark && /^#[0-9a-f]{3,8}$/i.test(dark)) span.style.setProperty('--hl-dark', readable(dark, 'dark'));
      fragment.append(span);
    }
    if (index < lines.length - 1) fragment.append('\n');
  });
  code.replaceChildren(fragment);
  code.classList.add('highlighted');
}

/** Colour a finished code block. Cached tokens paint at once, so re-rendering a streamed answer does not flicker. */
export function highlight(code: HTMLElement, language: string, text: string) {
  const lang = languageOf(language);
  if (!lang || text.length > 60_000) return;
  const cached = cache.get(key(lang, text));
  if (cached) { paint(code, cached); return; }
  void (async () => {
    const shiki = await highlighter();
    if (!loaded.has(lang)) { await shiki.loadLanguage((await LANGS[lang]()) as never); loaded.add(lang); }
    const lines = shiki.codeToTokens(text, { lang, themes: THEMES, defaultColor: false }).tokens;
    cache.set(key(lang, text), lines);
    if (cache.size > 200) cache.delete(cache.keys().next().value!);
    if (code.isConnected && code.textContent === text) paint(code, lines);
  })().catch(() => { /* Highlighting is optional: plain text stays. */ });
}
