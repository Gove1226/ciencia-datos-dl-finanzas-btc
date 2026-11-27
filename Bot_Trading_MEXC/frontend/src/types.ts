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
  };
  ciclos_live: number;
  avisos_telegram?: boolean;
  replay: { estado: string; n?: number; hecho?: number; mensaje?: string; metricas?: Record<string, Metricas> };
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
