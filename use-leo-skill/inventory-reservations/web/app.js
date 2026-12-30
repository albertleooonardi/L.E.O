'use strict';

// Each request has its own storage key, so two tabs never overwrite each
// other's entries. It is saved before it is first sent, and keeps its
// operation ID on every retry, so the server applies it at most once.
const REQUEST_KEY = 'request:';
const STOCK_KEY = 'stock';
const REFRESH_MS = 5000;
const TIMEOUT_MS = 10000;

const $ = (id) => document.getElementById(id);
const form = $('reserve');

function loadRequests() {
  return Object.keys(localStorage)
    .filter((key) => key.startsWith(REQUEST_KEY))
    .map((key) => JSON.parse(localStorage.getItem(key)))
    .sort((a, b) => a.created_at - b.created_at);
}

function saveRequest(request) {
  localStorage.setItem(REQUEST_KEY + request.operation_id, JSON.stringify(request));
}

/** Send one request. Returns false if the server gave no final answer. */
async function send(request) {
  const { sku, quantity, operation_id } = request;
  let response;
  let body;
  try {
    response = await fetch('/api/reservations', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sku, quantity, operation_id }),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    body = await response.json();
  } catch {
    return false; // Offline, timed out, or a reply that was cut short.
  }
  if (response.ok && body?.operation_id === operation_id) {
    const { remaining } = body;
    saveRequest({ ...request, status: 'accepted', remaining });
    return true;
  }
  if (response.status >= 400 && response.status < 500 && body?.error?.code) {
    const { code, message, available } = body.error;
    saveRequest({
      ...request,
      status: 'rejected',
      reason: code === 'insufficient_stock'
        ? `Not enough stock: ${available} available when the server checked.`
        : message,
    });
    return true;
  }
  return false; // For example 503. The outcome is unknown, so stay pending.
}

/** Send pending requests, oldest first. One tab does this at a time. */
function sync() {
  return navigator.locks.request('sync', async () => {
    for (const request of loadRequests()) {
      if (request.status !== 'pending') continue;
      if (!(await send(request))) return;
      renderRequests();
    }
  });
}

async function loadStock() {
  try {
    const response = await fetch('/api/stock', { signal: AbortSignal.timeout(TIMEOUT_MS) });
    if (!response.ok) throw new Error(`Status ${response.status}`);
    const { items } = await response.json();
    localStorage.setItem(STOCK_KEY, JSON.stringify({ items, read_at: Date.now() }));
    renderStock(true);
  } catch {
    renderStock(false);
  }
}

let refreshing = false;
let refreshAgain = false;
let timer;

/** Sync, then read stock. Runs on load, on changes, and every few seconds. */
async function refresh() {
  if (refreshing) {
    refreshAgain = true;
    return;
  }
  refreshing = true;
  clearTimeout(timer);
  try {
    do {
      refreshAgain = false;
      await sync();
      await loadStock();
    } while (refreshAgain);
  } finally {
    refreshing = false;
    timer = setTimeout(refresh, REFRESH_MS);
  }
}

function element(tag, text, className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

function setText(node, text) {
  // Leave unchanged text alone so that screen readers do not repeat it.
  if (node.textContent !== text) node.textContent = text;
}

const time = (value) =>
  new Date(value).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });

function renderStock(connected) {
  setText($('connection'), connected ? 'Connected' : 'Offline. Requests are saved on this device.');
  const stock = JSON.parse(localStorage.getItem(STOCK_KEY));
  if (!stock) {
    setText($('stock-note'), 'Stock appears once the server can be reached.');
    return;
  }
  setText($('stock-note'), connected ? '' : `Last known stock, from ${time(stock.read_at)}.`);
  $('stock').replaceChildren(...stock.items.map(({ sku, available }) => {
    const item = document.createElement('div');
    item.append(element('dt', sku), element('dd', available));
    return item;
  }));
  const select = form.elements.sku;
  const known = [...select.options].map((option) => option.value);
  for (const { sku } of stock.items) {
    if (!known.includes(sku)) select.add(new Option(sku));
  }
}

function describe(request) {
  if (request.status === 'accepted') {
    return `Confirmed by the server, with ${request.remaining} left afterwards.`;
  }
  if (request.status === 'rejected') return request.reason;
  return 'Saved on this device. Not confirmed by the server yet.';
}

const STATUS_LABELS = { pending: 'Pending', accepted: 'Accepted', rejected: 'Rejected' };

function renderRequests() {
  const requests = loadRequests().reverse();
  $('empty').hidden = requests.length > 0;
  $('requests').replaceChildren(...requests.map((request) => {
    const item = document.createElement('li');
    item.dataset.operationId = request.operation_id;
    item.append(
      element('span', `${request.quantity} × ${request.sku}`),
      element('span', STATUS_LABELS[request.status], `status ${request.status}`),
      element('p', `${describe(request)} Requested ${time(request.created_at)}.`, 'note'),
    );
    return item;
  }));
}

form.addEventListener('submit', (event) => {
  event.preventDefault();
  try {
    saveRequest({
      operation_id: crypto.randomUUID(),
      sku: form.elements.sku.value,
      quantity: form.elements.quantity.valueAsNumber,
      status: 'pending',
      created_at: Date.now(),
    });
  } catch {
    // Without a saved ID a retry could reserve twice, so do not send it.
    setText($('form-error'), 'This browser could not save the request, so it was not sent.');
    return;
  }
  setText($('form-error'), '');
  form.elements.quantity.value = 1;
  renderRequests();
  refresh();
});

addEventListener('online', refresh);
addEventListener('offline', () => renderStock(false));
addEventListener('storage', renderRequests); // Another tab changed something.

// Keeps the page itself available when it is reloaded without a network.
navigator.serviceWorker?.register('/sw.js').catch((error) => {
  console.warn('This page will not reload offline:', error);
});

renderRequests();
refresh();
