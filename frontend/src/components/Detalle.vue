<script setup lang="ts">
import { computed } from "vue";
import { MOTIVOS, pct, usd } from "../formato";
import type { DecisionDetalle } from "../types";

const props = defineProps<{ decision: DecisionDetalle }>();
defineEmits<{ (e: "cerrar"): void }>();

const r = computed(() => props.decision.registro);
const json = (x: unknown) => JSON.stringify(x, null, 2);
</script>

<template>
  <div class="fondo" @click.self="$emit('cerrar')">
    <section class="ventana" role="dialog" aria-label="Detalle de la decisión">
      <header>
        <h2>Decisión del {{ decision.fecha_vela }}</h2>
        <button class="secundario" @click="$emit('cerrar')">Cerrar</button>
      </header>
      <p v-if="!r" class="mudo">Esta decisión es de una versión anterior y no tiene registro completo.</p>
      <template v-else>
        <h3>1. Datos de entrada</h3>
        <p>Vela: apertura {{ usd(r.vela.open) }} · máximo {{ usd(r.vela.high) }} · mínimo {{ usd(r.vela.low) }} · cierre {{ usd(r.vela.close) }}</p>
        <p>Cuenta antes: efectivo {{ usd(r.cuenta_antes.efectivo) }} · BTC {{ r.cuenta_antes.btc }} · patrimonio {{ usd(r.cuenta_antes.patrimonio) }}</p>
        <h3>2. Modelo</h3>
        <p>{{ r.modelo.modelo }} · pronóstico <b>{{ pct(r.pronostico, 3) }}</b> · huella de los pesos <code>{{ r.modelo.sha256.slice(0, 16) }}…</code> · bot v{{ r.version_bot }}</p>
        <h3>3. Reglas</h3>
        <p><b>{{ r.regla.accion }}</b> — {{ r.regla.descripcion }}</p>
        <pre v-if="Object.keys(r.regla.plan).length">{{ json(r.regla.plan) }}</pre>
        <h3>4. LLM local</h3>
        <p v-if="!r.llm" class="mudo">Esta decisión no consultó al LLM.</p>
        <template v-else>
          <p>{{ r.llm.modelo }} · propuesta <b>{{ decision.accion_propuesta }}</b> · intentos {{ r.llm.intentos ?? "—" }}</p>
          <p class="motivo">{{ decision.justificacion }}</p>
          <p v-if="r.llm.error" class="mal">{{ r.llm.error }}</p>
          <details><summary>Conversación completa (lo enviado y las respuestas originales)</summary><pre>{{ json(r.llm.traza) }}</pre></details>
        </template>
        <h3>5. Control de riesgo y ejecución</h3>
        <p>Acción final: <b>{{ decision.accion_final }}</b> · {{ MOTIVOS[decision.motivo_regla ?? ""] ?? decision.motivo_regla }}</p>
        <p v-if="r.riesgo_veredicto.motivos.length" class="mal">{{ r.riesgo_veredicto.motivos.join("; ") }}</p>
        <pre>{{ json(r.ejecucion) }}</pre>
        <details><summary>Parámetros vigentes (estrategia y riesgo)</summary><pre>{{ json({ estrategia: r.estrategia, riesgo: r.riesgo }) }}</pre></details>
      </template>
    </section>
  </div>
</template>
