export interface Indicadores {
  close: number;
  sma20: number | null;
  dist_sma20: number | null;
  vol20: number | null;
  rsi14: number | null;
  ret_ultimo: number | null;
}

export interface EstadoRiesgo {
  patrimonio: number;
  exposicion_actual: number;
  exposicion_max: number;
  perdida_diaria: number;
  perdida_diaria_max: number;
  bloqueado: boolean;
  motivo_bloqueo: string;
  nivel: "OK" | "BLOQUEADO";
}

export interface UltimoCiclo {
  fecha_vela: string;
  pronostico: number;
  senal_modelo: boolean;
  indicadores: Indicadores;
  accion_propuesta: string;
  justificacion: string;
  accion_final: string;
  riesgo_ok: boolean;
  riesgo_motivos: string[];
  riesgo: EstadoRiesgo;
  latencia_llm_ms: number | null;
  precio_ejecucion: number;
  motivo_regla?: string;
}

export interface Estrategia {
  umbral_entrada: number;
  stop_loss: number;
  take_profit: number;
  riesgo_por_operacion: number;
  umbral_invalidacion: number;
  max_dias: number;
}

export interface Operacion {
  id: number;
  fecha_entrada: string;
  precio_entrada: number;
  cantidad: number;
  monto_usdt: number;
  stop: number | null;
  objetivo: number | null;
  fecha_salida: string | null;
  precio_salida: number | null;
  motivo_salida: string | null;
  pnl_usdt: number | null;
  rendimiento: number | null;
}

export interface DecisionDetalle extends Decision {
  registro: {
    version_bot: string;
    vela: { open: number; high: number; low: number; close: number };
    modelo: { modelo: string; sha256: string };
    pronostico: number;
    cuenta_antes: { efectivo: number; btc: number; patrimonio: number };
    regla: { accion: string; descripcion: string; plan: Record<string, unknown> };
    llm: { modelo: string; intentos: number | null; error: string | null; traza: unknown } | null;
    riesgo_veredicto: { motivos: string[] };
    ejecucion: unknown;
    estrategia: unknown;
    riesgo: unknown;
  } | null;
}

export interface Metricas {
  modo: string;
  ciclos: number;
  patrimonio_final?: number;
  rendimiento_neto?: number;
  max_drawdown?: number;
  operaciones_cerradas?: number;
  win_rate?: number | null;
  latencia_media_ms?: number | null;
  acciones_rechazadas?: number;
  profit_factor?: number | null;
  costos_totales?: number;
  vetos_llm?: number;
  salidas?: Record<string, number>;
}

export interface Estado {
  version: string;
  activo: string;
  fuente_datos: string;
  modo: string;
  estado_agente: "detenido" | "ejecutando" | "pausado";
  ordenes_reales: string;
  modelo: {
    modelo: string;
    tipo: string;
    variables: string[];
    delta: number;
    entrenado_hasta: string;
    entrenado_en_T4: boolean | null;
  };
  llm: { modelo: string; disponible: boolean };
  ultimo_ciclo: UltimoCiclo | null;
  ultimo_error: { tipo: string; mensaje: string; utc: string } | null;
  cuenta: {
    efectivo: number;
    btc: number;
    capital_inicial: number;
    patrimonio: number;
    rendimiento: number;
    precio_valoracion: number | null;
    costos_acum?: number;
  };
  ciclos_live: number;
  avisos_telegram?: boolean;
  estrategia?: Estrategia;
  operacion_abierta?: Operacion | null;
  riesgo_config: Record<string, number>;
  replay: { estado: string; n?: number; hecho?: number; mensaje?: string; desde?: string; hasta?: string; metricas?: Record<string, Metricas> };
}

export interface Decision {
  id: number;
  fecha_vela: string;
  pronostico: number;
  accion_propuesta: string;
  accion_final: string;
  riesgo_ok: number;
  riesgo_motivos: string;
  justificacion: string;
  motivo_regla?: string | null;
}

export interface ErrorEvento {
  id: number;
  tipo: string;
  mensaje: string;
  creado_utc: string;
}

export interface PuntoPatrimonio {
  fecha: string;
  patrimonio: number;
}
