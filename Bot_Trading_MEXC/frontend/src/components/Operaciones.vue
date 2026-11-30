<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from "vue";
import { api } from "../api";
import { MOTIVOS, pct, usd } from "../formato";
import type { Operacion } from "../types";
import Tarjeta from "./Tarjeta.vue";

const modo = ref("live");
const filas = ref<Operacion[]>([]);
let reloj: ReturnType<typeof setInterval> | undefined;

async function cargar() {
  try {
    filas.value = await api<Operacion[]>(`/operaciones?modo=${modo.value}&limite=100`);
  } catch {
    filas.value = [];
  }
}

watch(modo, cargar);
onMounted(() => {
  cargar();
  reloj = setInterval(cargar, 5000);
});
onUnmounted(() => clearInterval(reloj));
</script>

<template>
  <Tarjeta titulo="Operaciones: plan de entrada y salida">
    <label class="mudo">Cuenta:
      <select v-model="modo">
        <option value="live">Conexión actual</option>
        <option value="replay_llm">Replay: agente con LLM</option>
        <option value="replay_modelo">Replay: solo reglas</option>
        <option value="replay_bh">Replay: comprar y mantener</option>
      </select>
    </label>
    <table>
      <thead>
        <tr><th>Entrada</th><th>Precio</th><th>Tamaño</th><th>Stop</th><th>Objetivo</th><th>Salida</th><th>Precio</th><th>Motivo</th><th>Resultado neto</th></tr>
      </thead>
      <tbody>
        <tr v-for="o in filas" :key="o.id">
          <td>{{ o.fecha_entrada }}</td>
          <td>{{ usd(o.precio_entrada) }}</td>
          <td>{{ usd(o.monto_usdt) }}</td>
          <td>{{ usd(o.stop) }}</td>
          <td>{{ usd(o.objetivo) }}</td>
          <td>{{ o.fecha_salida ?? "abierta" }}</td>
          <td>{{ usd(o.precio_salida) }}</td>
          <td>{{ o.motivo_salida ? (MOTIVOS[o.motivo_salida] ?? o.motivo_salida) : "—" }}</td>
          <td :class="(o.pnl_usdt ?? 0) < 0 ? 'mal' : 'bien'">{{ o.pnl_usdt == null ? "—" : `${usd(o.pnl_usdt)} (${pct(o.rendimiento)})` }}</td>
        </tr>
        <tr v-if="filas.length === 0"><td colspan="9" class="mudo">Sin operaciones en esta cuenta.</td></tr>
      </tbody>
    </table>
  </Tarjeta>
</template>
