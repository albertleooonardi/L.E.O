'use strict';

// Keeps a copy of the page for offline reloads. API calls are left alone, so
// the page always learns the real outcome of a reservation.
const CACHE = 'inventory-page';
const PAGES = ['/', '/style.css', '/app.js'];

self.addEventListener('install', (event) => {
  self.skipWaiting();
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(PAGES)));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});

async function networkFirst(request, path) {
  const cache = await caches.open(CACHE);
  try {
    const response = await fetch(request, { signal: AbortSignal.timeout(3000) });
    if (!response.ok) throw new Error(`Status ${response.status}`);
    await cache.put(path, response.clone());
    return response;
  } catch (error) {
    const saved = await cache.match(path);
    if (saved) return saved;
    throw error;
  }
}

self.addEventListener('fetch', (event) => {
  const { origin, pathname } = new URL(event.request.url);
  if (event.request.method === 'GET' && origin === location.origin && PAGES.includes(pathname)) {
    event.respondWith(networkFirst(event.request, pathname));
  }
});
