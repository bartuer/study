const CACHE = "study-runtime-bench-v1";
const STATIC = ["bench.html", "bench.js", "bench-metrics.js"];
const runs = new Map();
const pending = new Set();

self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(STATIC)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));

function allowed(url) {
  return url.origin === self.location.origin && STATIC.some(name => url.pathname.endsWith("/" + name)) ||
    ["https://cdn.jsdelivr.net", "https://huggingface.co", "https://cdn-lfs.huggingface.co",
      "https://cdn-lfs-us-1.hf.co", "https://cas-bridge.xethub.hf.co"].includes(url.origin);
}

self.addEventListener("fetch", event => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || !allowed(url)) return;
  event.respondWith((async () => {
    const cache = await caches.open(CACHE);
    const key = url.origin === self.location.origin ? url.origin + url.pathname : event.request;
    const cached = await cache.match(key);
    const response = cached || await fetch(event.request);
    if (!response.ok || response.type === "opaque") return response;
    const measured = response.clone();
    const stored = cached ? null : response.clone();
    const work = (async () => {
      const size = (await measured.blob()).size;
      const row = runs.get(event.clientId);
      if (row) row.resources.set(url.href, {
        bytes: size, cached: Boolean(cached) && row.resources.get(url.href)?.cached !== false
      });
      if (!cached) await cache.put(key, stored);
    })();
    pending.add(work);
    work.catch(() => { if (runs.has(event.clientId)) runs.get(event.clientId).failed = true; })
      .finally(() => pending.delete(work));
    event.waitUntil(work);
    return response;
  })());
});

self.addEventListener("message", event => {
  if (event.data.kind === "reset") {
    runs.set(event.source.id, { resources: new Map(), model: event.data.model, failed: false });
    event.ports[0].postMessage({ ok: true });
  } else if (event.data.kind === "stats") {
    event.waitUntil((async () => {
      const settled = await Promise.allSettled([...pending]);
      const row = runs.get(event.source.id);
      // Kokoro's bundled Transformers.js can read its own cache without issuing fetch.
      if (row?.model && (await caches.keys()).includes("transformers-cache")) {
        const cache = await caches.open("transformers-cache");
        for (const request of await cache.keys()) {
          if (request.url.startsWith("https://huggingface.co/" + row.model + "/") &&
              !row.resources.has(request.url)) {
            const response = await cache.match(request);
            row.resources.set(request.url, { bytes: (await response.blob()).size, cached: true });
          }
        }
      }
      const resources = [...(row?.resources.values() || [])];
      event.ports[0].postMessage({
        network_body_bytes: resources.filter(row => !row.cached).reduce((n, row) => n + row.bytes, 0),
        cached_body_bytes: resources.filter(row => row.cached).reduce((n, row) => n + row.bytes, 0),
        resources: resources.length,
        byte_measurement: row?.failed || settled.some(row => row.status === "rejected") ? "incomplete" : "response-body"
      });
    })().catch(() => event.ports[0].postMessage({ byte_measurement: "unavailable" })));
  }
});
