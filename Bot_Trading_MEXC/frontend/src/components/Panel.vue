<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { api, borrarClave, ErrorApi } from "../api";
import { MOTIVOS, num, pct, queHizo, usd } from "../formato";
import type { Decision, DecisionDetalle, ErrorEvento, Estado, Metricas, PuntoPatrimonio } from "../types";
import Detalle from "./Detalle.vue";
import Operaciones from "./Operaciones.vue";
import Sparkline from "./Sparkline.vue";
import Tarjeta from "./Tarjeta.vue";

const emit = defineEmits<{ (e: "salir"): void }>();

const estado = ref<Estado | null>(null);
const decisiones = ref<Decision[]>([]);
const errores = ref<ErrorEvento[]>([]);
const patrimonio = ref<PuntoPatrimonio[]>([]);
const detalle = ref<DecisionDetalle | null>(null);
const cuentaDecisiones = ref("live");
const soloOperaciones = ref(false);
const ciclosReplay = ref(60);
const aviso = ref("");
const ocupado = ref(false);
let reloj: ReturnType<typeof setInterval> | undefined;

async function cargar() {
  try {
    const [e, d, er, p] = await Promise.all([
      api<Estado>("/estado"),
      api<Decision[]>(`/decisiones?modo=${cuentaDecisiones.value}&limite=${soloOperaciones.value ? 500 : 10}`),
      api<ErrorEvento[]>("/errores?limite=8"),
      api<PuntoPatrimonio[]>("/patrimonio?modo=live&limite=200"),
    ]);
    estado.value = e;
    decisiones.value = soloOperaciones.value ? d.filter((x) => x.accion_final !== "mantener") : d;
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

async function verDetalle(id: number) {
  try {
    detalle.value = await api<DecisionDetalle>(`/decisiones/${id}`);
  } catch (e) {
    aviso.value = `No se pudo abrir el detalle: ${(e as Error).message}`;
  }
}

async function replay() {
  ocupado.value = true;
  try {
    await api("/replay", "POST", { n: ciclosReplay.value, con_llm: true });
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
const est = computed(() => estado.value?.estrategia ?? null);
const op = computed(() => estado.value?.operacion_abierta ?? null);
const filasReplay = computed<[string, Metricas][]>(() => Object.entries(estado.value?.replay.metricas ?? {}));
const nombreEstrategia = (k: string) =>
  k === "replay_llm" ? "Agente con LLM" : k === "replay_modelo" ? "Solo reglas (sin LLM)" : "Comprar y mantener";
const salidas = (s?: Record<string, number>) =>
  s && Object.keys(s).length ? Object.entries(s).map(([k, v]) => `${MOTIVOS[k] ?? k}: ${v}`).join(", ") : "—";
</script>

<template>
  <main v-if="!estado"><p class="mudo">Conectando con el backend… {{ aviso }}</p></main>
  <main v-else>
    <header>
      <div>
        <h1>{{ estado.activo }} <small>· velas diarias · {{ estado.fuente_datos }}</small></h1>
        <span class="badge version">v{{ estado.version }}</span>
        <span :class="['badge', estado.estado_agente]">{{ estado.estado_agente.toUpperCase() }}</span>
        <span class="badge paper">SOLO SIMULACIÓN · conexiones reales bloqueadas</span>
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
      <Tarjeta titulo="Última decisión">
        <p class="grande">{{ u ? queHizo(u.accion_final, u.motivo_regla) : "Aún no hay decisiones" }}</p>
        <div class="fila"><span>Vela</span><b>{{ u?.fecha_vela ?? "—" }}</b></div>
        <div class="fila"><span>Regla aplicada</span><b>{{ u?.motivo_regla ? (MOTIVOS[u.motivo_regla] ?? u.motivo_regla) : "—" }}</b></div>
        <div class="fila"><span>Propuesta del LLM</span><b>{{ u?.accion_propuesta ?? "—" }}</b></div>
        <p class="motivo">{{ u?.justificacion ?? "Pulsa «Iniciar» para que el bot decida." }}</p>
        <p v-if="u && !u.riesgo_ok" class="motivo mal">No ejecutado: {{ u.riesgo_motivos.join("; ") }}</p>
      </Tarjeta>

      <Tarjeta titulo="Estrategia (solo largo)">
        <template v-if="est">
          <div class="fila"><span>Entrada: pronóstico mayor que</span><b>{{ pct(est.umbral_entrada) }}</b></div>
          <div class="fila"><span>Stop loss / Take profit</span><b>{{ pct(est.stop_loss, 0) }} / {{ pct(est.take_profit, 0) }}</b></div>
          <div class="fila"><span>Riesgo por operación</span><b>{{ pct(est.riesgo_por_operacion, 1) }} del patrimonio</b></div>
          <div class="fila"><span>Invalidación: pronóstico ≤</span><b>{{ pct(est.umbral_invalidacion) }}</b></div>
          <div class="fila"><span>Tiempo máximo</span><b>{{ est.max_dias }} velas</b></div>
          <div class="fila"><span>Comisión / deslizamiento</span><b>{{ pct(estado.riesgo_config.costo_operacion) }} / {{ estado.riesgo_config.deslizamiento_bps }} pb</b></div>
        </template>
        <p class="mudo">Las reglas deciden; el LLM solo puede vetar una entrada.</p>
      </Tarjeta>

      <Tarjeta titulo="Operación abierta">
        <template v-if="op">
          <div class="fila"><span>Entrada</span><b>{{ op.fecha_entrada }} a {{ usd(op.precio_entrada) }}</b></div>
          <div class="fila"><span>Tamaño</span><b>{{ usd(op.monto_usdt) }} ({{ op.cantidad.toFixed(6) }} BTC)</b></div>
          <div class="fila"><span>Stop loss</span><b class="mal">{{ usd(op.stop) }}</b></div>
          <div class="fila"><span>Take profit</span><b class="bien">{{ usd(op.objetivo) }}</b></div>
        </template>
        <p v-else class="grande mudo">Sin posición: en efectivo</p>
      </Tarjeta>

      <Tarjeta titulo="Pronóstico e indicadores">
        <div class="fila"><span>Rend. estimado (t+1)</span><b>{{ pct(u?.pronostico, 3) }}</b></div>
        <div class="fila"><span>Cierre</span><b>{{ usd(u?.indicadores.close) }}</b></div>
        <div class="fila"><span>SMA20 / distancia</span><b>{{ usd(u?.indicadores.sma20) }} / {{ pct(u?.indicadores.dist_sma20) }}</b></div>
        <div class="fila"><span>Volatilidad 20 / RSI 14</span><b>{{ pct(u?.indicadores.vol20) }} / {{ num(u?.indicadores.rsi14, 1) }}</b></div>
        <div class="fila"><span>Modelo</span><b>{{ estado.modelo.modelo }}, hasta {{ estado.modelo.entrenado_hasta }}</b></div>
      </Tarjeta>

      <Tarjeta titulo="Estado de riesgo">
        <div class="fila"><span>Nivel</span><b :class="riesgo?.bloqueado ? 'mal' : 'bien'">{{ riesgo?.nivel ?? "—" }}</b></div>
        <div class="fila"><span>Exposición</span><b>{{ pct(riesgo?.exposicion_actual, 1) }} / máx {{ pct(riesgo?.exposicion_max, 0) }}</b></div>
        <div class="fila"><span>Pérdida diaria</span><b>{{ pct(riesgo?.perdida_diaria) }} / máx {{ pct(riesgo?.perdida_diaria_max, 0) }}</b></div>
        <div class="fila"><span>Órdenes reales</span><b class="bien">{{ estado.ordenes_reales }}</b></div>
      </Tarjeta>

      <Tarjeta titulo="Posición y patrimonio">
        <div class="fila"><span>Efectivo</span><b>{{ usd(estado.cuenta.efectivo) }}</b></div>
        <div class="fila"><span>BTC en posición</span><b>{{ estado.cuenta.btc.toFixed(6) }}</b></div>
        <div class="fila"><span>Patrimonio</span><b>{{ usd(estado.cuenta.patrimonio) }}</b></div>
        <div class="fila"><span>Rendimiento / comisiones</span><b>{{ pct(estado.cuenta.rendimiento) }} / {{ usd(estado.cuenta.costos_acum) }}</b></div>
        <div class="fila"><span>Ciclos en vivo</span><b>{{ estado.ciclos_live }}</b></div>
        <Sparkline :puntos="patrimonio" :base="estado.cuenta.capital_inicial" />
      </Tarjeta>
    </div>

    <Tarjeta titulo="Decisiones recientes">
      <label class="mudo">Cuenta:
        <select v-model="cuentaDecisiones" @change="cargar">
          <option value="live">Conexión actual</option>
          <option value="replay_llm">Replay: agente con LLM</option>
          <option value="replay_modelo">Replay: solo reglas</option>
        </select>
      </label>
      <label class="mudo"><input v-model="soloOperaciones" type="checkbox" @change="cargar" /> Solo con operación</label>
      <table>
        <thead><tr><th>Vela</th><th>Pronóstico</th><th>LLM propuso</th><th>Qué hizo</th><th>Regla</th><th>Motivo del LLM</th><th></th></tr></thead>
        <tbody>
          <tr v-for="d in decisiones" :key="d.id">
            <td>{{ d.fecha_vela }}</td>
            <td>{{ pct(d.pronostico, 3) }}</td>
            <td>{{ d.accion_propuesta }}</td>
            <td><b>{{ queHizo(d.accion_final, d.motivo_regla) }}</b></td>
            <td>{{ d.motivo_regla ? (MOTIVOS[d.motivo_regla] ?? d.motivo_regla) : "—" }}
              <div v-if="!d.riesgo_ok" class="mal">{{ d.riesgo_motivos }}</div></td>
            <td class="mudo">{{ d.justificacion }}</td>
            <td><button class="secundario mini" @click="verDetalle(d.id)">Ver detalle</button></td>
          </tr>
          <tr v-if="decisiones.length === 0">
            <td colspan="7" class="mudo">Aún no hay decisiones en esta cuenta.</td>
          </tr>
        </tbody>
      </table>
    </Tarjeta>

    <Operaciones />

    <Tarjeta titulo="Replay histórico (separado de la conexión actual)">
      <p class="mudo">Repite decisiones diarias con datos históricos de MEXC y las mismas reglas. No toca la cuenta en vivo.</p>
      <label class="mudo">Ciclos:
        <select v-model.number="ciclosReplay"><option :value="20">20</option><option :value="60">60</option><option :value="120">120</option></select>
      </label>
      <button :disabled="ocupado || estado.replay.estado === 'ejecutando'" @click="replay">Ejecutar replay</button>
      <span class="mudo"> Estado: {{ estado.replay.estado }}
        <template v-if="estado.replay.hecho != null && estado.replay.n">({{ estado.replay.hecho }}/{{ estado.replay.n }})</template>
        <template v-if="estado.replay.desde"> · {{ estado.replay.desde }} → {{ estado.replay.hasta }}</template>
        {{ estado.replay.mensaje }}</span>
      <table v-if="filasReplay.length">
        <thead><tr><th>Estrategia</th><th>Rend. neto</th><th>Máx. caída</th><th>Operaciones</th><th>Win rate</th><th>Profit factor</th><th>Salidas</th><th>Costos</th><th>Vetos</th><th>Latencia</th></tr></thead>
        <tbody>
          <tr v-for="[k, v] in filasReplay" :key="k">
            <td>{{ nombreEstrategia(k) }}</td>
            <td>{{ pct(v.rendimiento_neto) }}</td>
            <td>{{ pct(v.max_drawdown) }}</td>
            <td>{{ v.operaciones_cerradas ?? "—" }}</td>
            <td>{{ v.win_rate == null ? "no definido" : pct(v.win_rate, 0) }}</td>
            <td>{{ v.profit_factor == null ? "no definido" : v.profit_factor.toFixed(2) }}</td>
            <td>{{ salidas(v.salidas) }}</td>
            <td>{{ usd(v.costos_totales) }}</td>
            <td>{{ v.vetos_llm ?? "—" }}</td>
            <td>{{ v.latencia_media_ms ? `${(v.latencia_media_ms / 1000).toFixed(1)} s` : "—" }}</td>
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

    <Detalle v-if="detalle" :decision="detalle" @cerrar="detalle = null" />
  </main>
</template>
