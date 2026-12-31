const CACHE_NAME = "focusdeck-v103";
const ASSETS = [
  "/",
  "/css/style.css",
  "/css/desk.css",
  "/css/corner.css",
  "/js/db.js",
  "/js/session.js",
  "/js/logic/daylock.js",
  "/js/desktop.js",
  "/js/logic/today.js",
  "/js/logic/session-count.js",
  "/js/logic/daily-plan.js",
  "/js/logic/card-grade.js",
  "/js/logic/quiz-run.js",
  "/js/logic/typed-grade.js",
  "/js/logic/subject-color.js",
  "/js/logic/known-percent.js",
  "/js/logic/boss.js",
  "/js/logic/rail.js",
  "/js/sync.js",
  "/js/icons.js",
  "/js/motion.js",
  "/js/flame.js",
  "/js/sounds.js",
  "/js/music.js",
  "/js/flame-voice.js",
  "/js/flashcard.js",
  "/js/studycards.js",
  "/js/study-session.js",
  "/js/views/home.js",
  "/js/views/lesson.js",
  "/js/views/answer-kinds.js",
  "/js/views/quiz.js",
  "/js/views/report.js",
  "/js/views/boss-scene.js",
  "/js/views/boss-win.js",
  "/js/views/boss.js",
  "/js/views/path.js",
  "/js/views/notes.js",
  "/js/views/file-drop.js",
  "/js/views/confirm.js",
  "/js/views/guide.js",
  "/js/views/documents.js",
  "/js/views/review.js",
  "/js/views/stats.js",
  "/js/views/progress.js",
  "/js/views/account.js",
  "/js/views/done-today.js",
  "/js/views/sound-settings.js",
  "/js/lua.js",
  "/js/views/desk.js",
  "/js/views/opening.js",
  "/js/views/corner.js",
  "/js/views/profile-page.js",
  "/js/views/new-account.js",
  "/js/device-role.js",
  "/js/one-tab.js",
  "/js/warm.js",
  "/js/app.js",
  "/js/new-day.js",
  "/js/placeholder-ui.js",
  "/manifest.json",
  "/icon.svg",
  "/fonts/be-vietnam-pro-400-vietnamese.woff2",
  "/fonts/be-vietnam-pro-400-latin-ext.woff2",
  "/fonts/be-vietnam-pro-400-latin.woff2",
  "/fonts/be-vietnam-pro-500-vietnamese.woff2",
  "/fonts/be-vietnam-pro-500-latin-ext.woff2",
  "/fonts/be-vietnam-pro-500-latin.woff2",
  "/fonts/be-vietnam-pro-600-vietnamese.woff2",
  "/fonts/be-vietnam-pro-600-latin-ext.woff2",
  "/fonts/be-vietnam-pro-600-latin.woff2",
  "/fonts/be-vietnam-pro-700-vietnamese.woff2",
  "/fonts/be-vietnam-pro-700-latin-ext.woff2",
  "/fonts/be-vietnam-pro-700-latin.woff2",
  "/fonts/boss/PlaypenSans-latin.woff2",
  "/fonts/boss/PlaypenSans-vietnamese.woff2",
  "/fonts/boss/PottaOne-latin.woff2",
  "/fonts/boss/PottaOne-vietnamese.woff2",
  "/assets/boss/attack.webp",
  "/assets/boss/defeated.webp",
  "/assets/boss/defeated-small.webp",
  "/assets/boss/hit.webp",
  "/assets/boss/idle.webp",
  "/assets/boss/knockback.webp",
  "/assets/boss/shadow.webp",
  "/assets/boss/shadow-small.webp",
  "/assets/boss/taunt.webp",
  "/assets/boss/weakened.webp",
  "/assets/boss/windup.webp",
  "/assets/brand/logo-ngang.svg",
  "/assets/fx/glow.webp",
  "/assets/fx/impact.webp",
  "/assets/fx/sand.webp",
  "/assets/fx/slash.webp"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(ASSETS))
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) => {
      const oldKeys = keys.filter((k) => k.startsWith("focusdeck-") && k !== CACHE_NAME);
      const hadPreviousCache = oldKeys.length > 0;
      return Promise.all(oldKeys.map((k) => caches.delete(k))).then(() => hadPreviousCache);
    }).then((hadPreviousCache) => {
      return self.clients.claim().then(() => {
        if (!hadPreviousCache) return;
        return self.clients.matchAll().then((clients) => {
          clients.forEach((client) => {
            client.postMessage({ type: "SW_UPDATED", version: CACHE_NAME });
          });
        });
      });
    })
  );
});

self.addEventListener("fetch", (event) => {
  // Tuyệt đối không cache API hay Sync endpoints - dữ liệu đã nằm trong IndexedDB
  if (event.request.url.includes("/api/") || event.request.url.includes("/sync/")) {
    return;
  }

  if (event.request.method !== "GET") return;

  // App shell: mạng trước (server nằm ngay trên máy), cache chỉ dùng khi server tắt.
  event.respondWith(
    fetch(event.request, { cache: "no-cache" })
      .then((res) => {
        if (res.ok) {
          const copy = res.clone();
          event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.put(event.request, copy)));
        }
        return res;
      })
      .catch(() =>
        caches.match(event.request).then(
          (cached) => cached || (event.request.mode === "navigate" ? caches.match("/") : Response.error())
        )
      )
  );
});
