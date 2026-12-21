<script setup lang="ts">
import { roundelShape, textOn } from "~/utils/lines";

const props = defineProps<{ mode: "metro" | "rail" | "tram" | "bus" | null; label: string | null; color: string | null; size?: number }>();
const style = computed(() => {
  const size = props.size ?? 30;
  return {
    background: props.color ? `#${props.color}` : "#3a3f4b",
    color: textOn(props.color),
    height: `${size}px`,
    minWidth: `${size}px`,
    fontSize: `${Math.round(size * (String(props.label ?? "").length > 2 ? 0.36 : 0.46))}px`,
  };
});
</script>

<template>
  <span :class="['badge', roundelShape(props.mode ?? 'metro')]" :style="style" aria-hidden="true">{{ props.label }}</span>
</template>

<style scoped>
.badge { display: inline-grid; place-items: center; font-weight: 800; letter-spacing: -0.02em; padding: 0 6px; flex: none; }
.circle { border-radius: 999px; padding: 0; }
.square { border-radius: 7px; }
.pill { border-radius: 999px; }
.bus { border-radius: 4px; padding: 0 5px; }
</style>
