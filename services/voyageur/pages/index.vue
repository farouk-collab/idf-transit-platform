<script setup lang="ts">
import { CATEGORIES, MODE_LABEL, groupByMode, lineLabel, timeAgo, type Line } from "~/utils/lines";

const { token, user, alerts, connected, restore, loginGithub, loginDev, logout, loadLines, getSubscription,
        saveSubscription, start } = useAlerts();
const tab = ref<"alertes" | "lignes">("alertes");
const lines = ref<Line[]>([]);
const chosen = ref<string[]>([]);
const categories = ref<string[]>([]);
const notifyRecovery = ref(true);
const devName = ref("");
const message = ref("");
const error = ref("");
const now = ref(Date.now());
const notifState = ref(typeof Notification === "undefined" ? "unsupported" : Notification.permission);
const groups = computed(() => groupByMode(lines.value));

async function init() {
  try {
    lines.value = await loadLines();
    if (!token.value) return;
    await start();
    const sub = await getSubscription();
    chosen.value = sub.lines; categories.value = sub.categories; notifyRecovery.value = sub.notifyRecovery;
    if (!sub.lines.length) tab.value = "lignes";
  } catch (e) { error.value = String(e); }
}

onMounted(() => { restore(); init(); setInterval(() => { now.value = Date.now(); }, 30_000); });

async function devLogin() {
  if (!devName.value.trim()) return;
  await loginDev(devName.value.trim());
  await init();
}

async function save() {
  try {
    await saveSubscription({ lines: chosen.value, stops: [], categories: categories.value, notifyRecovery: notifyRecovery.value });
    message.value = `Abonnement enregistré : ${chosen.value.length} ligne(s).`;
    setTimeout(() => { message.value = ""; }, 4000);
  } catch (e) { error.value = String(e); }
}

async function askNotifications() {
  notifState.value = await Notification.requestPermission();
}

const nameOf = (ref: string) => { const l = lines.value.find((x) => x.line_ref === ref); return l ? lineLabel(l) : ref; };
</script>

<template>
  <div class="page">
    <header>
      <h1>IDF Transit <span>mes alertes</span></h1>
      <div v-if="token" class="who">
        <span :class="['dot', connected && 'on']" :title="connected ? 'en direct' : 'reconnexion…'" />
        {{ user }} · <a href="#" @click.prevent="logout">déconnexion</a>
      </div>
    </header>

    <main v-if="!token" class="login card">
      <h2>Soyez prévenu avant de partir</h2>
      <p>Travaux, grèves, manifestations, accidents, trafic interrompu : recevez en direct les alertes de <b>vos</b> lignes.</p>
      <button class="primary" @click="loginGithub">Se connecter avec GitHub</button>
      <form class="dev" @submit.prevent="devLogin">
        <input v-model="devName" placeholder="ou un pseudo (mode développement)" maxlength="40">
        <button>Entrer</button>
      </form>
      <p v-if="error" class="error">{{ error }}</p>
    </main>

    <main v-else>
      <nav>
        <button :class="{ active: tab === 'alertes' }" @click="tab = 'alertes'">Mes alertes <b v-if="alerts.length">{{ alerts.length }}</b></button>
        <button :class="{ active: tab === 'lignes' }" @click="tab = 'lignes'">Mes lignes <b>{{ chosen.length }}</b></button>
      </nav>

      <section v-if="tab === 'alertes'">
        <p v-if="notifState === 'default'" class="card hint">
          Recevoir les alertes même quand l'application est fermée ?
          <button @click="askNotifications">Activer les notifications</button>
        </p>
        <p v-if="!alerts.length" class="card empty">
          Aucune alerte pour l'instant sur {{ chosen.length ? chosen.map(nameOf).join(", ") : "vos lignes" }}.
        </p>
        <article v-for="a in alerts" :key="a.sourceId" :class="['card', 'alert', a.severity, a.kind]">
          <div class="meta"><span class="line">{{ a.lineName }}</span><time>{{ timeAgo(a.createdAt, now) }}</time></div>
          <h3>{{ a.title }}</h3>
          <p>{{ a.message }}</p>
        </article>
      </section>

      <section v-else class="card">
        <div v-for="[mode, ls] in groups" :key="mode" class="group">
          <h3>{{ MODE_LABEL[mode] }}</h3>
          <label v-for="l in ls" :key="l.line_ref" class="chip" :style="chosen.includes(l.line_ref) ? { background: `#${l.color ?? '1d2433'}`, color: '#fff' } : {}">
            <input v-model="chosen" type="checkbox" :value="l.line_ref">{{ l.short_name }}
          </label>
        </div>
        <h3>Types d'alertes <small>(aucun coché = tout)</small></h3>
        <label v-for="(label, key) in CATEGORIES" :key="key" class="check">
          <input v-model="categories" type="checkbox" :value="key"> {{ label }}
        </label>
        <label class="check"><input v-model="notifyRecovery" type="checkbox"> Me prévenir aussi du retour à la normale</label>
        <button class="primary" :disabled="chosen.length > 30" @click="save">Enregistrer</button>
        <p v-if="message" class="ok">{{ message }}</p>
        <p v-if="error" class="error">{{ error }}</p>
      </section>
    </main>
    <p class="credit">Ayinde Farouk SALAMI</p>
  </div>
</template>

<style>
.credit { margin: 18px 0 8px; font-size: 11px; color: #94a3b8; text-align: center; }
* { box-sizing: border-box; }
body { margin: 0; font-family: system-ui, -apple-system, "Segoe UI", sans-serif; background: #f4f5f7; color: #1d2433; }
.page { max-width: 640px; margin: 0 auto; padding-bottom: 40px; }
header { display: flex; justify-content: space-between; align-items: center; padding: 14px 16px; background: #1d2433; color: #fff; }
header h1 { margin: 0; font-size: 18px; } header h1 span { font-weight: 400; opacity: .7; }
.who { font-size: 13px; } .who a { color: #63e6be; }
.dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: #adb5bd; margin-right: 4px; } .dot.on { background: #63e6be; }
main { padding: 12px; }
.card { background: #fff; border-radius: 12px; padding: 14px; margin-bottom: 10px; box-shadow: 0 1px 3px rgba(0,0,0,.08); }
nav { display: flex; gap: 8px; margin-bottom: 12px; }
nav button { flex: 1; padding: 10px; border: 0; border-radius: 10px; background: #e9ecef; font: inherit; cursor: pointer; }
nav button.active { background: #1d2433; color: #fff; } nav b { background: #63e6be; color: #1d2433; border-radius: 10px; padding: 0 7px; margin-left: 4px; font-size: 12px; }
.alert { border-left: 5px solid #adb5bd; } .alert.major { border-color: #c92a2a; } .alert.minor { border-color: #e3a008; } .alert.info { border-color: #2e9d5b; }
.alert h3 { margin: 4px 0; font-size: 15px; } .alert p { margin: 0; color: #495057; font-size: 14px; }
.meta { display: flex; justify-content: space-between; font-size: 12px; color: #6b7280; } .line { font-weight: 700; color: #1d2433; }
.group h3, section h3 { font-size: 14px; margin: 12px 0 6px; } h3 small { font-weight: 400; color: #6b7280; }
.chip { display: inline-flex; align-items: center; justify-content: center; min-width: 40px; margin: 3px; padding: 6px 8px; border-radius: 8px; background: #e9ecef; font-weight: 700; cursor: pointer; }
.chip input { display: none; }
.check { display: block; padding: 3px 0; font-size: 14px; }
.primary { width: 100%; margin-top: 14px; padding: 12px; border: 0; border-radius: 10px; background: #1d2433; color: #fff; font: inherit; font-weight: 600; cursor: pointer; }
.login { text-align: center; margin-top: 30px; } .dev { display: flex; gap: 6px; margin-top: 12px; }
.dev input { flex: 1; padding: 10px; border: 1px solid #ced4da; border-radius: 8px; font: inherit; } .dev button { padding: 10px 14px; border-radius: 8px; border: 0; background: #e9ecef; }
.hint button { margin-left: 6px; } .empty { color: #6b7280; } .ok { color: #2e9d5b; } .error { color: #c92a2a; }
</style>
