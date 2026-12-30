"use strict";

const SKU = "LAMP";
const RETRY_MS = 5000;
const TIMEOUT_MS = 15000; // Longer than the server's own 10-second database wait.
const MAX_LAMPS = 12;
const REQUEST_PREFIX = "reservation:";
const STOCK_KEY = "stock:" + SKU;

const element = id => document.getElementById(id);

let online = null; // null until the first answer or failure
let stock = readJson(STOCK_KEY); // { available, checkedAt }

// ---- Browser storage ----
// Each request has its own key, so two tabs never overwrite each other's queue.

function readJson(key) {
  try {
    return JSON.parse(localStorage.getItem(key));
  } catch {
    return null;
  }
}

function save(request) {
  localStorage.setItem(REQUEST_PREFIX + request.id, JSON.stringify(request));
}

function allRequests() {
  return Object.keys(localStorage)
    .filter(key => key.startsWith(REQUEST_PREFIX))
    .map(readJson)
    .filter(Boolean)
    .sort((a, b) => a.createdAt - b.createdAt || a.id.localeCompare(b.id));
}

// ---- Server ----

// Resolves to { status, body } only for a real answer from the inventory
// server. Anything else throws, and the caller tries again later.
async function call(path, options) {
  const response = await fetch(path, { ...options, signal: AbortSignal.timeout(TIMEOUT_MS) });
  const body = await response.json();
  if (response.status >= 500) throw new Error("server cannot answer now");
  return { status: response.status, body };
}

async function send(request) {
  const { status, body } = await call("/api/reservations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ operation_id: request.id, sku: request.sku, quantity: request.quantity }),
  });
  if (status === 201 && body.operation_id === request.id) {
    save({ ...request, status: "accepted" });
  } else if (status >= 400 && body.error) {
    save({ ...request, status: "rejected", reason: body.error });
  } else {
    throw new Error("unexpected answer");
  }
}

async function loadStock() {
  const { status, body } = await call("/api/stock/" + SKU);
  if (status !== 200 || !Number.isInteger(body.available)) throw new Error("unexpected answer");
  stock = { available: body.available, checkedAt: Date.now() };
  try {
    localStorage.setItem(STOCK_KEY, JSON.stringify(stock));
  } catch {
    // Only the "last checked" number after an offline reload is lost.
  }
}

let syncing = false;
let syncAgain = false;

// Sends pending requests one at a time, oldest first, then reads the stock.
async function sync() {
  if (syncing) {
    syncAgain = true;
    return;
  }
  syncing = true;
  do {
    syncAgain = false;
    try {
      let next;
      while ((next = allRequests().find(request => request.status === "pending"))) {
        await send(next);
        render();
      }
      await loadStock();
      online = true;
    } catch {
      online = false;
    }
    render();
  } while (syncAgain);
  syncing = false;
}

// ---- Page ----

const time = ms => new Date(ms).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
const lamps = count => count + (count === 1 ? " lamp" : " lamps");

const REASONS = {
  insufficient_stock: "Not enough lamps were left.",
  operation_id_conflict: "This request's ID was already used for a different request.",
  unknown_sku: "The server does not stock this item.",
};

const STATUS = {
  pending: { label: "Pending", detail: () => "Saved on this device. Waiting for the server to confirm." },
  accepted: { label: "Accepted", detail: () => "Confirmed by the server." },
  rejected: {
    label: "Rejected",
    detail: request => REASONS[request.reason] || "The server refused this request.",
  },
};

// Unchanged text is left alone, so screen readers do not repeat it.
function setText(node, text) {
  if (node.textContent !== text) node.textContent = text;
}

function make(tag, className, text) {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

function renderStock() {
  document.body.classList.toggle("live", online === true);
  if (!stock) {
    setText(element("stock"), online === false ? "Stock unknown while offline" : "Checking stock");
    return;
  }
  const count = stock.available === 0 ? "No lamps" : lamps(stock.available);
  setText(element("stock"), online === true
    ? count + " available"
    : count + " available when last checked at " + time(stock.checkedAt));
  const shown = Math.min(stock.available, MAX_LAMPS);
  if (element("lamps").childElementCount !== shown) {
    element("lamps").replaceChildren(...Array.from({ length: shown }, () => make("span", "lamp", "")));
  }
}

function renderRequests() {
  const requests = allRequests().reverse();
  element("empty").hidden = requests.length > 0;
  const list = element("requests");
  const state = JSON.stringify(requests);
  if (list.dataset.state === state) return;
  list.dataset.state = state;
  list.replaceChildren(...requests.map(request => {
    const item = document.createElement("li");
    const { label, detail } = STATUS[request.status];
    item.dataset.id = request.id;
    item.dataset.status = request.status;
    item.append(
      make("span", "what", lamps(request.quantity)),
      make("span", "status", label),
      make("span", "detail", detail(request)),
      make("time", "when", time(request.createdAt)),
    );
    return item;
  }));
}

function render() {
  renderStock();
  renderRequests();
  setText(element("connection"), {
    null: "Connecting",
    true: "Connected",
    false: "Offline. New requests are saved here and sent when the connection returns.",
  }[online]);
}

element("reserve").addEventListener("submit", event => {
  event.preventDefault();
  const quantity = element("quantity").valueAsNumber;
  if (!Number.isSafeInteger(quantity) || quantity < 1) {
    setText(element("problem"), "Enter a whole number of at least 1.");
    return;
  }
  try {
    // Saved before it is sent: if the page closes mid-request, the same ID is retried.
    save({ id: crypto.randomUUID(), sku: SKU, quantity, status: "pending", createdAt: Date.now() });
  } catch {
    setText(element("problem"),
      "Nothing was reserved: this browser could not save the request. Free up storage and try again.");
    return;
  }
  setText(element("problem"), "");
  element("quantity").value = "1";
  render();
  sync();
});

window.addEventListener("online", sync);
window.addEventListener("storage", render); // Another tab changed the queue.
setInterval(sync, RETRY_MS);

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(error => {
    console.warn("This page will not open offline:", error);
  });
}

render();
sync();
