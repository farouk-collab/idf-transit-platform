<script setup lang="ts">
const props = defineProps<{ modelValue: string }>();
const emit = defineEmits<{ "update:modelValue": [v: string]; close: [] }>();

const THEMES = [
  { id: "minuit", name: "Minuit", desc: "Graphite, citron & violet", bg: "#14161d", fg: "#f7f8fb", a: "#c0fa64", b: "#b393ff", pane: "#232633" },
  { id: "riviera", name: "Riviera", desc: "Porcelaine, bleu & turquoise", bg: "#edf3ff", fg: "#102342", a: "#1455dc", b: "#0f8f80", pane: "#cfe6ee" },
  { id: "crepuscule", name: "Crépuscule", desc: "Indigo, corail & lilas", bg: "#2a2146", fg: "#fff5ee", a: "#ffad8b", b: "#d7a6ff", pane: "#433666" },
] as const;

function pick(id: string) { emit("update:modelValue", id); emit("close"); }
onMounted(() => {
  const esc = (e: KeyboardEvent) => { if (e.key === "Escape") emit("close"); };
  window.addEventListener("keydown", esc);
  onBeforeUnmount(() => window.removeEventListener("keydown", esc));
});
</script>

<template>
  <div class="scrim" @click.self="emit('close')">
    <div class="modal" role="dialog" aria-modal="true" aria-labelledby="amb-title">
      <header>
        <h3 id="amb-title">Ambiance</h3>
        <button class="close" aria-label="Fermer" @click="emit('close')">✕</button>
      </header>
      <button v-for="t in THEMES" :key="t.id" :class="['ambiance', props.modelValue === t.id && 'on']"
              :style="{ background: t.bg, color: t.fg }" @click="pick(t.id)">
        <strong>{{ t.name }}</strong>
        <small>{{ t.desc }}</small>
        <svg viewBox="0 0 110 90" aria-hidden="true">
          <rect x="40" y="0" width="70" height="90" :fill="t.pane" />
          <path d="M0 90 L52 38 L110 38" :stroke="t.a" stroke-width="7" fill="none" />
          <path d="M52 0 V38 L90 90" :stroke="t.b" stroke-width="7" fill="none" />
          <circle cx="52" cy="38" r="7" fill="#fff" stroke="#102342" stroke-width="3" />
          <circle cx="92" cy="38" r="5" fill="#fff" stroke="#102342" stroke-width="3" />
        </svg>
      </button>
      <p>Ton choix est enregistré sur cet appareil.</p>
    </div>
  </div>
</template>
