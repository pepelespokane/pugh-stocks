// Pugh Stocks service worker: network-first app shell, falls back to cache offline.
// Price data (data/*) is never cached here; the app keeps its own last-known copy.
const CACHE_NAME = 'pugh-stocks-v1';
const APP_SHELL = ['./', './index.html', './manifest.webmanifest', './icon-180.png', './icon-192.png'];

self.addEventListener('install', (event) => {
  self.skipWaiting();
  event.waitUntil(caches.open(CACHE_NAME).then(cache => cache.addAll(APP_SHELL)));
});
self.addEventListener('activate', (event) => {
  event.waitUntil(Promise.all([
    clients.claim(),
    caches.keys().then(names => Promise.all(names.filter(n => n !== CACHE_NAME).map(n => caches.delete(n)))),
  ]));
});
self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin || url.pathname.includes('/data/')) return;
  event.respondWith(
    fetch(event.request)
      .then(response => { const clone = response.clone(); caches.open(CACHE_NAME).then(c => c.put(event.request, clone)); return response; })
      .catch(() => caches.match(event.request).then(cached => cached || caches.match('./index.html')))
  );
});
