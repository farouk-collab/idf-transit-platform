<script setup lang="ts">
/** En-tête illustré : ciel, soleil, tour Eiffel, toits et rame, aux couleurs de l'ambiance. */
const today = new Intl.DateTimeFormat("fr-FR", { weekday: "long", day: "numeric", month: "long", timeZone: "Europe/Paris" }).format(new Date());
</script>

<template>
  <div class="hero">
    <div class="copy">
      <small>Paris · {{ today }}</small>
      <h1>Où va-t-on ?</h1>
    </div>
    <svg class="art" viewBox="0 0 240 120" aria-hidden="true">
      <circle cx="170" cy="50" r="36" fill="var(--primary)" opacity=".9" />
      <path d="M58 30l6-4 6 4M76 20l5-3 5 3" stroke="var(--text)" stroke-width="2" fill="none" opacity=".55" />
      <g fill="var(--accent)" opacity=".55">
        <rect x="8" y="70" width="34" height="40" rx="2" />
        <rect x="46" y="58" width="26" height="52" rx="2" />
        <rect x="76" y="66" width="30" height="44" rx="2" />
        <rect x="196" y="62" width="34" height="48" rx="2" />
      </g>
      <g fill="var(--text)">
        <path d="M168 18h4l3 28h-10z" />
        <path d="M163 46h14l4 22h-22z" opacity=".95" />
        <path d="M157 68h26l9 40h-12l-8-22h-4l-8 22h-12z" />
        <rect x="160" y="66" width="20" height="3" />
      </g>
      <path d="M0 96 L240 78 L240 92 L0 112 Z" fill="var(--accent)" />
      <path d="M0 104 L240 86" stroke="var(--card)" stroke-width="5" stroke-dasharray="10 6" />
    </svg>
  </div>
</template>

<style scoped>
.hero { position: relative; overflow: hidden; border-radius: 18px; padding: 20px 18px 34px; background: linear-gradient(135deg, var(--card), var(--card-2)); border: 1px solid var(--line); min-height: 118px; }
.copy { position: relative; z-index: 1; }
.copy small { color: var(--muted); font-size: 13px; }
.copy h1 { margin: 6px 0 0; font-size: 32px; }
.art { position: absolute; right: 0; bottom: 0; width: 230px; height: auto; }
</style>
