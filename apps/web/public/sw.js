/* DrinkX CRM service worker — Web Push only.
 *
 * No offline cache on purpose: pages and API answers always come from the
 * network, so a stale CRM screen can't be served from here. The worker
 * shows pushes and opens the right screen on tap.
 */

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = { title: event.data ? event.data.text() : "" };
  }
  const title = data.title || "DrinkX CRM";
  event.waitUntil(
    self.registration.showNotification(title, {
      body: data.body || "",
      tag: data.tag || undefined,
      icon: "/icons/icon-192.png",
      badge: "/icons/icon-192.png",
      data: { url: data.url || "/today" },
    }),
  );
});

// Куда вести по тапу. Адрес приходит в теле push, и без проверки тап
// открывал бы любой сайт: принимаем только страницы самой CRM.
function notificationTarget(path, origin) {
  const fallback = new URL("/today", origin).href;
  try {
    const parsed = new URL(String(path), origin);
    return parsed.origin === origin ? parsed.href : fallback;
  } catch {
    return fallback;
  }
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const path = (event.notification.data && event.notification.data.url) || "/today";
  const target = notificationTarget(path, self.location.origin);
  event.waitUntil(
    (async () => {
      const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      for (const client of windows) {
        if (new URL(client.url).origin === self.location.origin && "focus" in client) {
          await client.focus();
          if ("navigate" in client) await client.navigate(target);
          return;
        }
      }
      await self.clients.openWindow(target);
    })(),
  );
});
