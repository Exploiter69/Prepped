/* Prepped Service Worker (Pack B6 + Phase 1 Full Shell Precache)
   Privacy-strict cache strategy:
   - Caches ONLY static application shell assets (HTML/CSS/JS/SVG/PNG/manifest).
   - NEVER caches /api/* requests, learner transcripts, audio, or personal data. */
const CACHE_NAME = "prepped-shell-v30";
const ASSET_V = "atelier-p10f";
const SHELL_ASSETS = [
  "/",
  "/manifest.webmanifest",
  `/static/tokens.css?v=${ASSET_V}`,
  `/static/style.css?v=${ASSET_V}`,
  `/static/motion.css?v=${ASSET_V}`,
  `/static/enhancements.css?v=${ASSET_V}`,
  `/static/audio-visualizer.js?v=${ASSET_V}`,
  `/static/voice.js?v=${ASSET_V}`,
  `/static/app.js?v=${ASSET_V}`,
  `/static/learning.js?v=${ASSET_V}`,
  `/static/memory.js?v=${ASSET_V}`,
  `/static/career.js?v=${ASSET_V}`,
  `/static/charts.js?v=${ASSET_V}`,
  `/static/progress.js?v=${ASSET_V}`,
  `/static/history-memory.js?v=${ASSET_V}`,
  `/static/intelligence.js?v=${ASSET_V}`,
  `/static/dashboard.js?v=${ASSET_V}`,
  `/static/ui-shell.js?v=${ASSET_V}`,
  `/static/command-palette.js?v=${ASSET_V}`,
  `/static/motion.js?v=${ASSET_V}`,
  `/static/enhancements.js?v=${ASSET_V}`,
  `/static/presence-commute.js?v=${ASSET_V}`,
  `/static/packs-peer.js?v=${ASSET_V}`,
  `/static/trust-benchmarks.js?v=${ASSET_V}`,
  `/static/code-canvas.js?v=${ASSET_V}`,
  `/static/learning-domains.js?v=${ASSET_V}`,
  `/static/campus-dossier.js?v=${ASSET_V}`,
  `/static/social-sync.js?v=${ASSET_V}`,
  `/static/voice-screening.js?v=${ASSET_V}`,
  `/static/study-library.js?v=${ASSET_V}`,
  `/static/programs.js?v=${ASSET_V}`,
  `/static/diagnostic-mistakes.js?v=${ASSET_V}`,
  `/static/sme-governance.js?v=${ASSET_V}`,
  "/static/assets/icons.svg",
  "/static/assets/prepped-icon.svg",
  "/static/assets/prepped-icon-192.png",
  "/static/assets/prepped-icon-512.png",
  "/static/assets/prepped-icon-maskable-512.png",
  "/static/assets/prepped-owl-welcome.svg",
  "/static/assets/prepped-owl-thinking.svg",
  "/static/assets/prepped-owl-support.svg",
  "/static/assets/prepped-owl-celebration.svg",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_ASSETS)).catch(() => undefined)
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  // Strictly never intercept or cache private API endpoints or data
  if (url.pathname.startsWith("/api/")) return;

  const isStaticAsset = url.pathname === "/" || url.pathname === "/manifest.webmanifest" || url.pathname.startsWith("/static/");
  if (!isStaticAsset) return;

  event.respondWith(
    fetch(req)
      .then((response) => {
        if (response && response.ok && response.type === "basic") {
          const clone = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(req, clone)).catch(() => undefined);
        }
        return response;
      })
      .catch(() => caches.match(req))
  );
});
