"""Avisos por Telegram (opcional): decisiones diarias, entradas, salidas y estado del programa.

El token vive solo en el servidor (.env): nunca se registra, no llega a la interfaz ni al LLM.
Si el envío falla, el bot sigue operando y deja constancia del fallo.
"""
from __future__ import annotations

import requests

from .estrategia import NOMBRES_MOTIVO


class NotificadorTelegram:
    URL = "https://api.telegram.org"

    def __init__(self, token: str = "", chat_id: str = "", sesion=None, timeout: float = 10.0):
        self.token, self.chat_id = str(token).strip(), str(chat_id).strip()
        self.s = sesion or requests.Session()
        self.timeout = timeout

    @property
    def activo(self) -> bool:
        return bool(self.token and self.chat_id)

    def enviar(self, texto: str, timeout: float | None = None) -> str | None:
        """Devuelve None si se envió (o si no está configurado). Si falla, devuelve el motivo SIN el token."""
        if not self.activo:
            return None
        try:
            r = self.s.post(f"{self.URL}/bot{self.token}/sendMessage", json={"chat_id": self.chat_id, "text": texto[:4000]},
                            timeout=timeout or self.timeout)
        except requests.RequestException as e:           # el texto de la excepción incluye la URL con el token: no se usa
            return f"sin conexión con Telegram ({type(e).__name__})"
        if r.status_code != 200:
            return f"Telegram respondió HTTP {r.status_code}; revise TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID en .env"
        return None


def mensaje_decision(res: dict, cuenta: dict, simbolo: str, umbral: float) -> str:
    """Texto claro: qué hizo el bot con el dinero (virtual) y por qué regla."""
    accion, propuesta, orden = res["accion_final"], res["accion_propuesta"], res.get("orden")
    tiene_btc = cuenta["cantidad"] > 0
    if orden and orden["estado"] == "ejecutada" and accion == "comprar":
        titular = f"🟢 COMPRÓ {orden['cantidad']:.6f} BTC a {orden['precio']:,.2f} USDT"
    elif orden and orden["estado"] == "ejecutada" and accion == "vender":
        titular = f"🔴 VENDIÓ {orden['cantidad']:.6f} BTC a {orden['precio']:,.2f} USDT"
    elif orden and orden["estado"] == "rechazada":
        titular = f"⚠️ La orden de {accion} fue rechazada: {orden['motivo']}"
    else:
        titular = "⚪ MANTENER: no compró ni vendió; " + ("conservas tu BTC" if tiene_btc else "sigues en efectivo")
    patrimonio = res["patrimonio"]
    lineas = [
        f"Bot {simbolo} · vela {res['fecha_vela']}",
        titular,
        f"Regla: {NOMBRES_MOTIVO.get(res.get('motivo_regla'), res.get('motivo_regla') or '—')}",
        f"Pronóstico: {res['pronostico']:+.3%} (entrada si supera {umbral:.2%})",
        f"Cierre: {res['indicadores']['close']:,.2f} USDT",
    ]
    op = res.get("operacion")
    if op and op.get("stop") and accion == "comprar":
        lineas.append(f"Plan: stop {op['stop']:,.2f} · objetivo {op['objetivo']:,.2f} USDT")
    lineas += [
        f"Patrimonio: {patrimonio:,.2f} USDT ({patrimonio / cuenta['capital_inicial'] - 1:+.2%})",
        f"Efectivo: {cuenta['efectivo']:,.2f} USDT · BTC: {cuenta['cantidad']:.6f}",
        f"Motivo del LLM: {res['justificacion']}",
    ]
    if not res["riesgo_ok"] and propuesta != "mantener":
        lineas.append(f"El LLM propuso {propuesta} y no se ejecutó: {'; '.join(res['riesgo_motivos'])}")
    lineas.append("Simulación en papel: no se envían órdenes reales.")
    return "\n".join(lineas)


def mensaje_salida(op: dict, simbolo: str) -> str:
    icono = "🎯" if op["motivo_salida"] == "take_profit" else "🛑"
    return "\n".join([
        f"{icono} Bot {simbolo}: salida por {NOMBRES_MOTIVO.get(op['motivo_salida'], op['motivo_salida'])}",
        f"VENDIÓ {op['cantidad']:.6f} BTC a {op['precio_salida']:,.2f} USDT (entrada {op['precio_entrada']:,.2f}, vela {op['fecha_salida']})",
        f"Resultado neto: {op['pnl_usdt']:+,.2f} USDT ({op['rendimiento']:+.2%})",
        "Simulación en papel: no se envían órdenes reales.",
    ])
