<script setup lang="ts">
import { computed } from "vue";
import type { PuntoPatrimonio } from "../types";

const props = defineProps<{ puntos: PuntoPatrimonio[]; base: number }>();
const W = 320;
const H = 70;

const linea = computed(() => {
  const ys = props.puntos.map((p) => p.patrimonio);
  const lo = Math.min(...ys, props.base);
  const hi = Math.max(...ys, props.base);
  const sy = (y: number) => H - ((y - lo) / (hi - lo || 1)) * H;
  const sx = (i: number) => (i / (props.puntos.length - 1)) * W;
  return {
    base: sy(props.base),
    puntos: props.puntos.map((p, i) => `${sx(i)},${sy(p.patrimonio)}`).join(" "),
  };
});
</script>

<template>
  <p v-if="puntos.length < 2" class="mudo">Aún no hay suficientes valoraciones.</p>
  <svg v-else :viewBox="`0 0 ${W} ${H}`" class="spark" role="img" aria-label="Patrimonio">
    <line x1="0" :x2="W" :y1="linea.base" :y2="linea.base" stroke="#999" stroke-dasharray="3 3" />
    <polyline fill="none" stroke="#1769e0" stroke-width="2" :points="linea.puntos" />
  </svg>
</template>
