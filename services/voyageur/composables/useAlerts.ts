/** Session voyageur, abonnements et alertes en direct (service d'alertes E7). */
import { pushAlert, type Alert, type Line } from "~/utils/lines";

interface Subscription { lines: string[]; stops: string[]; categories: string[]; notifyRecovery: boolean }

const token = ref<string | null>(null);
const user = ref<string | null>(null);
const alerts = ref<Alert[]>([]);
const connected = ref(false);
let socket: WebSocket | null = null;

export function useAlerts() {
  const cfg = useRuntimeConfig().public;

  function restore() {
    // Retour d'OAuth GitHub : le service d'alertes renvoie vers …/#token=…
    const fromHash = new URLSearchParams(location.hash.slice(1)).get("token");
    if (fromHash) {
      localStorage.setItem("idf-token", fromHash);
      history.replaceState(null, "", location.pathname);
    }
    token.value = localStorage.getItem("idf-token");
  }

  async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
    const res = await fetch(`${cfg.alertsUrl}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...(token.value ? { Authorization: `Bearer ${token.value}` } : {}) },
    });
    if (res.status === 401) { logout(); throw new Error("session expirée"); }
    if (!res.ok) throw new Error(await res.text());
    return res.json() as Promise<T>;
  }

  const loginGithub = () => { location.href = `${cfg.alertsUrl}/auth/github`; };
  async function loginDev(name: string) {
    const r = await call<{ token: string }>("/auth/dev-login", { method: "POST", body: JSON.stringify({ name }) });
    token.value = r.token;
    localStorage.setItem("idf-token", r.token);
  }
  function logout() {
    token.value = null; user.value = null; alerts.value = [];
    localStorage.removeItem("idf-token");
    socket?.close();
  }

  const loadLines = async () => (await fetch(`${cfg.apiUrl}/lines`)).json() as Promise<Line[]>;
  const getSubscription = () => call<Subscription>("/subscriptions");
  const saveSubscription = (s: Subscription) => call<Subscription>("/subscriptions", { method: "PUT", body: JSON.stringify(s) });

  async function start() {
    const me = await call<{ name?: string; sub: string }>("/me");
    user.value = me.name ?? me.sub;
    alerts.value = await call<Alert[]>("/alerts?limit=50");
    connect();
  }

  function connect() {
    if (!token.value) return;
    socket = new WebSocket(`${cfg.alertsUrl.replace(/^http/, "ws")}/ws?token=${token.value}`);
    socket.onopen = () => { connected.value = true; };
    socket.onclose = () => { connected.value = false; if (token.value) setTimeout(connect, 3000); };
    socket.onmessage = (e) => {
      const msg = JSON.parse(e.data);
      if (msg.type !== "alert") return;
      alerts.value = pushAlert(alerts.value, msg.alert);
      notify(msg.alert);
    };
  }

  async function notify(a: Alert) {
    if (Notification?.permission !== "granted" || a.severity === "info") return;
    const reg = await navigator.serviceWorker?.ready;
    reg?.showNotification(a.title, { body: a.message, tag: a.sourceId, icon: "/icon.svg" });
  }

  return { token, user, alerts, connected, restore, loginGithub, loginDev, logout, loadLines, getSubscription,
           saveSubscription, start };
}
