<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { api, borrarClave, ErrorApi } from "../api";
import { num, pct, usd } from "../formato";
import type { Decision, ErrorEvento, Estado, Metricas, PuntoPatrimonio } from "../types";
import Sparkline from "./Sparkline.vue";
import Tarjeta from "./Tarjeta.vue";

const emit = defineEmits<{ (e: "salir"): void }>();

const estado = ref<Estado | null>(null);
const decisiones = ref<Decision[]>([]);
const errores = ref<ErrorEvento[]>([]);
const patrimonio = ref<PuntoPatrimonio[]>([]);
const aviso = ref("");
const ocupado = ref(false);
let reloj: ReturnType<typeof setInterval> | undefined;

async function cargar() {
  try {
    const [e, d, er, p] = await Promise.all([
      api<Estado>("/estado"),
      api<Decision[]>("/decisiones?modo=live&limite=10"),
      api<ErrorEvento[]>("/errores?limite=8"),
      api<PuntoPatrimonio[]>("/patrimonio?modo=live&limite=200"),
    ]);
    estado.value = e;
    decisiones.value = d;
    errores.value = er;
    patrimonio.value = p;
  } catch (e) {
    if (e instanceof ErrorApi && e.estado === 401) salir();
    else aviso.value = `Sin conexión con el backend: ${(e as Error).message}`;
  }
}

function salir() {
  borrarClave();
  emit("salir");
}

async function accion(ruta: string, etiqueta: string, confirmar?: string) {
  if (confirmar && !window.confirm(confirmar)) return;
  ocupado.value = true;
  aviso.value = "";
  try {
    const r = await api<Record<string, unknown>>(ruta, "POST");
    aviso.value = `${etiqueta}: ${(r.nota as string) ?? (r.mensaje as string) ?? (r.estado as string) ?? "ok"}`;
  } catch (e) {
    aviso.value = `${etiqueta} falló: ${(e as Error).message}`;
  }
  ocupado.value = false;
  cargar();
}

async function replay() {
  ocupado.value = true;
  try {
    await api("/replay", "POST", { n: 20, con_llm: true });
    aviso.value = "Replay histórico iniciado (cuentas separadas de la conexión actual).";
  } catch (e) {
    aviso.value = `Replay falló: ${(e as Error).message}`;
  }
  ocupado.value = false;
  cargar();
}

onMounted(() => {
  cargar();
  reloj = setInterval(cargar, 5000);
});
onUnmounted(() => clearInterval(reloj));

const u = computed(() => estado.value?.ultimo_ciclo ?? null);
const riesgo = computed(() => u.value?.riesgo ?? null);
const filasReplay = computed<[string, Metricas][]>(() => Object.entries(estado.value?.replay.metricas ?? {}));
const nombreEstrategia = (k: string) =>
  k === "replay_llm" ? "Agente con LLM" : k === "replay_modelo" ? "Modelo sin LLM" : "Comprar y mantener";
</script>

<template>
  <main v-if="!estado"><p class="mudo">Conectando con el backend… {{ aviso }}</p></main>
  <main v-else>
    <header>
      <div>
        <h1>{{ estado.activo }} <small>· velas diarias · {{ estado.fuente_datos }}</small></h1>
        <span class="badge version">v{{ estado.version }}</span>
        <span :class="['badge', estado.estado_agente]">{{ estado.estado_agente.toUpperCase() }}</span>
        <span class="badge paper">PAPER · órdenes reales {{ estado.ordenes_reales }}</span>
        <span class="badge llm">LLM local · {{ estado.llm.modelo }}</span>
        <span v-if="estado.modelo.entrenado_en_T4" class="badge ok">Modelo entrenado en T4</span>
        <span v-else-if="estado.modelo.entrenado_en_T4 === false" class="badge aviso">Modelo provisional (no T4)</span>
        <span v-if="!estado.llm.disponible" class="badge error">Ollama no disponible</span>
        <span v-if="estado.avisos_telegram !== undefined" :class="['badge', estado.avisos_telegram ? 'ok' : '']">
          Avisos Telegram: {{ estado.avisos_telegram ? "activos" : "sin configurar" }}
        </span>
      </div>
      <button class="secundario" @click="salir">Salir</button>
    </header>

    <div v-if="estado.ultimo_error" class="alerta" role="alert">
      <b>{{ estado.ultimo_error.tipo }}:</b> {{ estado.ultimo_error.mensaje }}
    </div>
    <div v-if="aviso" class="info">{{ aviso }}</div>

    <div class="controles">
      <button :disabled="ocupado || estado.estado_agente === 'ejecutando'" @click="accion('/agente/iniciar', 'Iniciar')">▶ Iniciar</button>
      <button :disabled="ocupado || estado.estado_agente !== 'ejecutando'" @click="accion('/agente/pausar', 'Pausar')">⏸ Pausar</button>
      <button class="peligro" :disabled="ocupado || estado.estado_agente === 'detenido'" @click="accion('/agente/detener', 'Detener')">⏹ Detener</button>
      <button class="secundario" :disabled="ocupado" @click="accion('/agente/ciclo', 'Ciclo')">Ejecutar ciclo ahora</button>
      <button
        class="secundario"
        :disabled="ocupado || estado.cuenta.btc <= 0"
        @click="accion('/agente/liquidar', 'Liquidar', '¿Vender toda la posición Paper? (Detener NO liquida; esto sí.)')"
      >Liquidar posición</button>
    </div>

    <div class="rejilla">
      <Tarjeta titulo="Datos de mercado">
        <div class="fila"><span>Activo</span><b>{{ estado.activo }}</b></div>
        <div class="fila"><span>Fecha de la vela cerrada</span><b>{{ u?.fecha_vela ?? "—" }}</b></div>
        <div class="fila"><span>Cierre</span><b>{{ usd(u?.indicadores.close) }}</b></div>
        <div class="fila"><span>Precio de ejecución (apertura sig.)</span><b>{{ usd(u?.precio_ejecucion) }}</b></div>
      </Tarjeta>

      <Tarjeta titulo="Pronóstico del modelo">
        <div class="fila"><span>Rend. estimado (t+1)</span><b>{{ pct(u?.pronostico, 3) }}</b></div>
        <div class="fila"><span>Umbral δ</span><b>{{ pct(estado.modelo.delta, 2) }}</b></div>
        <div class="fila"><span>Señal del modelo</span><b>{{ u ? (u.senal_modelo ? "COMPRAR" : "efectivo") : "—" }}</b></div>
        <div class="fila"><span>Modelo</span><b>{{ estado.modelo.modelo }} ({{ estado.modelo.tipo }})</b></div>
        <div class="fila"><span>Entrenado hasta</span><b>{{ estado.modelo.entrenado_hasta }}</b></div>
      </Tarjeta>

      <Tarjeta titulo="Indicadores">
        <div class="fila"><span>SMA20</span><b>{{ usd(u?.indicadores.sma20) }}</b></div>
        <div class="fila"><span>Distancia a SMA20</span><b>{{ pct(u?.indicadores.dist_sma20) }}</b></div>
        <div class="fila"><span>Volatilidad 20</span><b>{{ pct(u?.indicadores.vol20) }}</b></div>
        <div class="fila"><span>RSI 14</span><b>{{ num(u?.indicadores.rsi14, 1) }}</b></div>
      </Tarjeta>

      <Tarjeta :titulo="`Acción propuesta (${estado.llm.modelo})`">
        <div class="fila"><span>Propuesta del LLM</span><b>{{ u?.accion_propuesta ?? "—" }}</b></div>
        <div class="fila"><span>Acción final (tras riesgo)</span><b>{{ u?.accion_final ?? "—" }}</b></div>
        <p class="motivo">{{ u?.justificacion ?? "Aún no hay decisiones." }}</p>
        <div class="fila"><span>Latencia LLM</span><b>{{ u?.latencia_llm_ms ? `${(u.latencia_llm_ms / 1000).toFixed(1)} s` : "—" }}</b></div>
      </Tarjeta>

      <Tarjeta titulo="Estado de riesgo">
        <div class="fila"><span>Nivel</span><b :class="riesgo?.bloqueado ? 'mal' : 'bien'">{{ riesgo?.nivel ?? "—" }}</b></div>
        <div class="fila"><span>Exposición</span><b>{{ pct(riesgo?.exposicion_actual, 1) }} / máx {{ pct(riesgo?.exposicion_max, 0) }}</b></div>
        <div class="fila"><span>Pérdida diaria</span><b>{{ pct(riesgo?.perdida_diaria) }} / máx {{ pct(riesgo?.perdida_diaria_max, 0) }}</b></div>
        <p v-if="u && !u.riesgo_ok" class="motivo mal">Rechazada: {{ u.riesgo_motivos.join("; ") }}</p>
      </Tarjeta>

      <Tarjeta titulo="Posición y patrimonio">
        <div class="fila"><span>Efectivo</span><b>{{ usd(estado.cuenta.efectivo) }}</b></div>
        <div class="fila"><span>BTC en posición</span><b>{{ estado.cuenta.btc.toFixed(6) }}</b></div>
        <div class="fila"><span>Patrimonio</span><b>{{ usd(estado.cuenta.patrimonio) }}</b></div>
        <div class="fila"><span>Rendimiento</span><b>{{ pct(estado.cuenta.rendimiento) }}</b></div>
        <div class="fila"><span>Ciclos en vivo</span><b>{{ estado.ciclos_live }}</b></div>
        <Sparkline :puntos="patrimonio" :base="estado.cuenta.capital_inicial" />
      </Tarjeta>
    </div>

    <Tarjeta titulo="Decisiones recientes (conexión actual)">
      <table>
        <thead><tr><th>Vela</th><th>Pronóstico</th><th>Propuesta</th><th>Final</th><th>Riesgo</th><th>Motivo</th></tr></thead>
        <tbody>
          <tr v-for="d in decisiones" :key="d.id">
            <td>{{ d.fecha_vela }}</td>
            <td>{{ pct(d.pronostico, 3) }}</td>
            <td>{{ d.accion_propuesta }}</td>
            <td>{{ d.accion_final }}</td>
            <td><span v-if="d.riesgo_ok">ok</span><span v-else class="mal">{{ d.riesgo_motivos }}</span></td>
            <td class="mudo">{{ d.justificacion }}</td>
          </tr>
          <tr v-if="decisiones.length === 0">
            <td colspan="6" class="mudo">Aún no hay decisiones en vivo. Pulsa «Iniciar» o «Ejecutar ciclo ahora».</td>
          </tr>
        </tbody>
      </table>
    </Tarjeta>

    <Tarjeta titulo="Eventos y errores">
      <table>
        <tbody>
          <tr v-for="e in errores" :key="e.id"><td>{{ e.creado_utc }}</td><td><b>{{ e.tipo }}</b></td><td class="mudo">{{ e.mensaje }}</td></tr>
          <tr v-if="errores.length === 0"><td class="mudo">Sin eventos.</td></tr>
        </tbody>
      </table>
    </Tarjeta>

    <Tarjeta titulo="Replay histórico (separado de la conexión actual)">
      <p class="mudo">Repite 20 decisiones diarias con datos históricos de MEXC. No acelera la frecuencia del modelo ni toca la cuenta en vivo.</p>
      <button :disabled="ocupado || estado.replay.estado === 'ejecutando'" @click="replay">Ejecutar replay (20 ciclos)</button>
      <span class="mudo"> Estado: {{ estado.replay.estado }}
        <template v-if="estado.replay.hecho != null && estado.replay.n">({{ estado.replay.hecho }}/{{ estado.replay.n }})</template>
        {{ estado.replay.mensaje }}</span>
      <table v-if="filasReplay.length">
        <thead><tr><th>Estrategia</th><th>Rend. neto</th><th>Max DD</th><th>Operaciones</th><th>Win rate</th><th>Latencia</th><th>Rechazadas</th></tr></thead>
        <tbody>
          <tr v-for="[k, v] in filasReplay" :key="k">
            <td>{{ nombreEstrategia(k) }}</td>
            <td>{{ pct(v.rendimiento_neto) }}</td>
            <td>{{ pct(v.max_drawdown) }}</td>
            <td>{{ v.operaciones_cerradas ?? "—" }}</td>
            <td>{{ v.win_rate == null ? "no definido" : pct(v.win_rate, 0) }}</td>
            <td>{{ v.latencia_media_ms ? `${(v.latencia_media_ms / 1000).toFixed(1)} s` : "—" }}</td>
            <td>{{ v.acciones_rechazadas ?? "—" }}</td>
          </tr>
        </tbody>
      </table>
    </Tarjeta>
  </main>
</template>
