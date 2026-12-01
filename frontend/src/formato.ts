export const usd = (x: number | null | undefined) =>
  x == null ? "—" : x.toLocaleString("es-MX", { style: "currency", currency: "USD" });

export const pct = (x: number | null | undefined, d = 2) => (x == null ? "—" : `${(x * 100).toFixed(d)} %`);

export const num = (x: number | null | undefined, d = 4) => (x == null ? "—" : x.toFixed(d));

export const MOTIVOS: Record<string, string> = {
  entrada: "entrada: señal del modelo",
  sin_senal: "sin señal de entrada",
  posicion_vigente: "posición vigente",
  stop_loss: "stop loss",
  take_profit: "take profit",
  invalidacion: "invalidación del pronóstico",
  tiempo: "tiempo máximo",
  veto_llm: "entrada vetada por el LLM",
  bloqueo_riesgo: "bloqueada por riesgo",
  liquidacion_manual: "liquidación manual",
  fin_periodo: "fin del periodo",
};

/** Qué pasó con el dinero, en palabras claras. */
export const queHizo = (accion: string, motivo: string | null | undefined) => {
  if (accion === "comprar") return "COMPRÓ BTC";
  if (accion === "vender") return "VENDIÓ BTC";
  return motivo === "posicion_vigente" ? "Mantuvo su BTC" : "Siguió en efectivo";
};
