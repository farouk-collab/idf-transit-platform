<script setup lang="ts">
/** Carte du réseau réel (tracés GTFS) : état en direct des lignes, ligne choisie, itinéraire, station. */
import "leaflet/dist/leaflet.css";
import L from "leaflet";
import type { Line } from "~/utils/lines";
import type { JourneyLeg, NetworkLine, Stop } from "~/composables/useNetwork";

const props = defineProps<{
  network: NetworkLine[];
  lines: Line[];
  selected: string | null;
  stop: Stop | null;
  journey: JourneyLeg[] | null;
  path?: { points: [number, number][]; color: string; label: string } | null;
  mode: "trajet" | "reseau";
  theme: string;
}>();
const emit = defineEmits<{ select: [lineRef: string] }>();

const el = ref<HTMLDivElement | null>(null);
let map: L.Map | null = null;
let layer: L.LayerGroup | null = null;
let focusLayer: L.LayerGroup | null = null;

const cssVar = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const stateOf = (ref: string) => props.lines.find((l) => l.line_ref === ref)?.state ?? "normal";

function endpoint(p: [number, number], name: string, permanent = true) {
  const accent = cssVar("--primary");
  L.circleMarker(p, { radius: 15, weight: 0, fillColor: accent, fillOpacity: 0.2 }).addTo(focusLayer!);
  L.circleMarker(p, { radius: 7, color: cssVar("--card"), weight: 3, fillColor: accent, fillOpacity: 1 })
    .bindTooltip(name, { permanent, direction: "right", className: "chip end", offset: [10, 0] })
    .addTo(focusLayer!);
}

// Redessins regroupés (le flux en direct envoie un état par ligne chaque minute) ; la carte n'est
// recentrée que si la sélection change, pas à chaque mise à jour d'état.
let pending: ReturnType<typeof setTimeout> | undefined;
let refit = true;
function schedule(fit = false) {
  refit ||= fit;
  clearTimeout(pending);
  pending = setTimeout(draw, 250);
}

function draw() {
  if (!map || !layer || !focusLayer) return;
  const fit = refit;
  refit = false;
  layer.clearLayers();
  focusLayer.clearLayers();
  const journey = props.mode === "trajet" ? props.journey : null;
  const focus = props.mode === "trajet" && !journey ? props.selected : null;
  const dimOthers = Boolean(journey || focus || (props.mode === "trajet" && props.path));

  for (const line of props.network) {
    if (line.stops.length < 2 || line.line_ref === focus) continue;
    const state = stateOf(line.line_ref);
    L.polyline(line.stops.map((s) => [s.lat, s.lon] as [number, number]), {
      color: line.color ? `#${line.color}` : "#8b93a7",
      weight: 3,
      opacity: dimOthers ? 0.16 : 0.85,
      dashArray: state === "interrompu" ? "6 8" : undefined,
      className: !dimOthers && (state === "perturbe" || state === "interrompu") ? "pulse" : "",
    }).on("click", () => emit("select", line.line_ref)).addTo(layer);
  }

  const card = cssVar("--card");
  const outline = cssVar("--text");
  const legs: { color: string; walk?: boolean; pts: { name: string; lat: number; lon: number }[] }[] = journey
    ? journey.map((l) => ({ color: l.mode === "walk" ? "#7c8aa5" : l.mode === "bike" ? "#16a34a" : l.color ? `#${l.color}` : cssVar("--primary"), walk: l.mode === "walk" || l.mode === "bike", pts: l.stops }))
    : focus
      ? props.network.filter((l) => l.line_ref === focus).map((l) => ({ color: l.color ? `#${l.color}` : cssVar("--primary"), pts: l.stops }))
      : [];
  const all: [number, number][] = [];
  legs.forEach((leg, i) => {
    const pts = leg.pts.map((s) => [s.lat, s.lon] as [number, number]);
    all.push(...pts);
    if (leg.walk) {
      L.polyline(pts, { color: leg.color, weight: 5, opacity: 1, dashArray: "1 9", lineCap: "round", interactive: false }).addTo(focusLayer!);
    } else {
      L.polyline(pts, { color: outline, weight: 10, opacity: 0.9, interactive: false }).addTo(focusLayer!);
      L.polyline(pts, { color: leg.color, weight: 6, opacity: 1, interactive: false }).addTo(focusLayer!);
    }
    leg.pts.forEach((s, j) => {
      const isEnd = (i === 0 && j === 0) || (i === legs.length - 1 && j === leg.pts.length - 1);
      if (isEnd) return;
      const hub = journey && (j === 0 || j === leg.pts.length - 1);
      L.circleMarker([s.lat, s.lon], { radius: hub ? 6 : 4, color: outline, weight: 2, fillColor: card, fillOpacity: 1 })
        .bindTooltip(s.name, { permanent: Boolean(hub), direction: "right", className: "chip", offset: [8, 0] })
        .addTo(focusLayer!);
    });
  });
  if (legs.length) {
    const first = legs[0].pts[0];
    const lastLeg = legs[legs.length - 1].pts;
    const last = lastLeg[lastLeg.length - 1];
    endpoint([first.lat, first.lon], first.name);
    endpoint([last.lat, last.lon], last.name);
    if (fit) map.flyToBounds(L.latLngBounds(all), { padding: [80, 80], duration: 0.8, maxZoom: 14 });
  }

  if (props.path && props.path.points.length > 1) {
    const pts = props.path.points;
    L.polyline(pts, { color: outline, weight: 9, opacity: 0.85, interactive: false }).addTo(focusLayer);
    L.polyline(pts, { color: props.path.color, weight: 5, opacity: 1, dashArray: "1 9", lineCap: "round", interactive: false }).addTo(focusLayer);
    endpoint(pts[0], props.path.label);
    endpoint(pts[pts.length - 1], "Arrivée");
    if (fit) map.flyToBounds(L.latLngBounds(pts), { padding: [80, 80], duration: 0.8, maxZoom: 15 });
  }

  if (props.stop && !legs.length) {
    const p: [number, number] = [props.stop.lat, props.stop.lon];
    endpoint(p, props.stop.name);
    if (fit) map.flyTo(p, 15, { duration: 0.8 });
  }
}

onMounted(() => {
  map = L.map(el.value!, { zoomControl: false, attributionControl: true }).setView([48.8566, 2.3522], 12);
  // Tuiles OpenStreetMap, teintées selon l'ambiance par un filtre CSS (variable --tile-filter).
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> · Données IDFM',
    maxZoom: 19, className: "themed-tiles",
  }).addTo(map);
  layer = L.layerGroup().addTo(map);
  focusLayer = L.layerGroup().addTo(map);
  draw();
});
onBeforeUnmount(() => { clearTimeout(pending); map?.remove(); });

watch(() => [props.selected, props.mode, props.journey, props.stop, props.path], () => schedule(true));
watch(() => [props.network, props.theme], () => schedule());
watch(() => props.lines.map((l) => l.state).join(), () => schedule());

const zoom = (d: number) => map?.setZoom(map.getZoom() + d);
const recenter = () => map?.flyTo([48.8566, 2.3522], 12, { duration: 0.6 });
</script>

<template>
  <div class="map-wrap">
    <div ref="el" class="map" />
    <div class="map-ctrl zoom">
      <button aria-label="Zoomer" @click="zoom(1)">+</button>
      <button aria-label="Dézoomer" @click="zoom(-1)">−</button>
    </div>
    <button class="map-ctrl locate" aria-label="Recentrer sur Paris" @click="recenter">
      <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="7" /><circle cx="12" cy="12" r="2" /><path d="M12 2v3M12 19v3M2 12h3M19 12h3" /></svg>
    </button>
    <slot />
  </div>
</template>

<style>
.map-wrap { position: relative; height: 100%; }
.map { position: absolute; inset: 0; background: var(--map-bg); }
.leaflet-container { font-family: inherit; background: var(--map-bg); }
.themed-tiles { filter: var(--tile-filter); transition: filter .3s; }
.leaflet-control-attribution { background: color-mix(in srgb, var(--card) 85%, transparent) !important; color: var(--muted) !important; font-size: 11px; border-radius: 8px 0 0 0; }
.leaflet-control-attribution a { color: var(--muted) !important; }
.leaflet-tooltip.chip { background: var(--card); color: var(--text); border: 1px solid var(--line); border-radius: 8px; font-weight: 600; font-size: 12px; box-shadow: var(--shadow); padding: 3px 8px; }
.leaflet-tooltip.chip.end { font-size: 14px; font-weight: 700; padding: 6px 12px; }
.leaflet-tooltip.chip::before { display: none; }
.pulse { animation: pulse 1.6s ease-in-out infinite; }
@keyframes pulse { 50% { opacity: .35; } }
@media (prefers-reduced-motion: reduce) { .pulse { animation: none; } }
.map-ctrl { position: absolute; z-index: 500; background: var(--card); border: 1px solid var(--line); color: var(--text); border-radius: 14px; box-shadow: var(--shadow); }
.map-ctrl.zoom { right: 22px; bottom: 80px; display: grid; }
.map-ctrl.zoom button { width: 44px; height: 44px; background: none; border: 0; color: inherit; font-size: 22px; cursor: pointer; }
.map-ctrl.zoom button + button { border-top: 1px solid var(--line); }
.map-ctrl.locate { right: 22px; top: 22px; width: 44px; height: 44px; display: grid; place-items: center; cursor: pointer; }
@media (max-width: 900px) { .map-ctrl.zoom { bottom: 22px; } }
</style>
