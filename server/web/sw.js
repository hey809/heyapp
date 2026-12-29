/* Hey service worker: caches ONLY the public app shell (built JS/CSS, fonts, icons, manifest, ONNX runtime/model).
 * It never touches /api/* (messages, keys, attachments, avatars), WebSockets, requests with an Authorization header,
 * or anything cross-origin, so no encrypted data or token ever lands in Cache Storage.
 * The build (vite.config.js → hey-pwa-sw) replaces the two placeholders below with the build id and the shell list. */
const BUILD = "2d40e369caf2-d4";
const PRECACHE = ["/apple-touch-icon.png","/assets/index-CBFQXtD6.js","/assets/index-DZqDTl6L.css","/assets/jsQR-D0n7UJdf.js","/assets/ort.wasm.min-CV6Tfapx.js","/favicon.svg","/fonts/bricolage_bold.ttf","/fonts/figtree_medium.ttf","/fonts/figtree_regular.ttf","/fonts/figtree_semibold.ttf","/fonts/jetbrains_mono_medium.ttf","/icons/icon-192.png","/icons/icon-512.png","/icons/icon-maskable-512.png","/manifest.webmanifest"];
const CACHE = `hey-shell-${BUILD}`;
const PREFIX = "hey-shell-";
const INDEX = "/index.html";

// Paths the worker may cache (same origin only). Everything else goes straight to the network, untouched.
const SHELL_DIRS = ["/assets/", "/fonts/", "/icons/", "/ort/", "/models/"];
const SHELL_FILES = new Set(["/manifest.webmanifest", "/favicon.svg", "/apple-touch-icon.png"]);
// Night 5 (N5-A6-1): /admin and /legal are pages the SERVER renders. Without them here, the page rule below stored
// the operator's review pages (sent no-store) and the legal pages as the app shell.
const NEVER = ["/api/", "/docs", "/redoc", "/openapi.json", "/admin", "/legal"];

const isShell = (p) => SHELL_FILES.has(p) || SHELL_DIRS.some((d) => p.startsWith(d));
const isNever = (p) => NEVER.some((d) => p === d || p.startsWith(d));
const noStore = (res) => /no-store/i.test(res.headers.get("cache-control") || "");

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    // index.html too, so a cold start offline still opens the app (it holds no user data).
    await cache.addAll([INDEX, ...PRECACHE].map((u) => new Request(u, { cache: "reload" })));
  })());
  // No skipWaiting here: the page shows "Update available" and asks us to take over (message below).
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter((k) => k.startsWith(PREFIX) && k !== CACHE).map((k) => caches.delete(k)));
    // N5-A6-1: an earlier worker may have left an /admin or /legal page behind as the shell. Fetch the real one
    // again; with no network, at least drop a copy that was sent no-store.
    const cache = await caches.open(CACHE);
    try {
      await cache.add(new Request(INDEX, { cache: "reload" }));
    } catch (e) {
      const old = await cache.match(INDEX);
      if (old && noStore(old)) await cache.delete(INDEX);
    }
    await self.clients.claim();
  })());
});

self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "SKIP_WAITING") self.skipWaiting();
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  if (req.headers.has("authorization")) return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (isNever(url.pathname)) return;

  // Pages: network first (always the newest index.html), the cached shell only when offline.
  if (req.mode === "navigate") {
    event.respondWith((async () => {
      try {
        const res = await fetch(req);
        if (res.ok && (res.headers.get("content-type") || "").includes("text/html") && !noStore(res)) {
          const copy = res.clone();
          caches.open(CACHE).then((c) => c.put(INDEX, copy)).catch(() => {});
        }
        return res;
      } catch (e) {
        const hit = await caches.match(INDEX, { cacheName: CACHE });
        if (hit) return hit;
        throw e;
      }
    })());
    return;
  }

  if (!isShell(url.pathname)) return;
  // Shell files are content-hashed or versioned with the build: cache first, fill on miss (ort/models load lazily).
  event.respondWith((async () => {
    const cache = await caches.open(CACHE);
    const hit = await cache.match(req, { ignoreSearch: true });
    if (hit) return hit;
    const res = await fetch(req);
    if (res.ok && res.type === "basic" && !res.headers.has("set-cookie")) cache.put(req, res.clone()).catch(() => {});
    return res;
  })());
});
