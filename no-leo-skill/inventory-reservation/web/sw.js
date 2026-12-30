"use strict";

// Lets the page itself load offline. It never touches /api, so stock and
// reservation answers always come from the server.
const CACHE = "inventory-page";
const FILES = ["/", "/style.css", "/app.js"];

self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(FILES)));
});

self.addEventListener("fetch", event => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== location.origin) return;
  if (!FILES.includes(url.pathname)) return;
  event.respondWith(fromNetworkOrCache(event.request, url.pathname));
});

// Network first, so an updated page shows up on the next online load.
async function fromNetworkOrCache(request, path) {
  const cache = await caches.open(CACHE);
  try {
    const response = await fetch(request);
    if (response.ok) await cache.put(path, response.clone());
    return response;
  } catch (error) {
    const saved = await cache.match(path);
    if (saved) return saved;
    throw error;
  }
}
