// Service worker : application installable et utilisable hors ligne (coquille en cache), notifications.
export default defineNuxtPlugin(() => {
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
});
