"""Avisos por Telegram (opcional): un mensaje por cada decisión diaria y otro si el bot se pausa por un error.

El token vive solo en el servidor (.env): nunca se registra, no llega a la interfaz ni al LLM.
Si el envío falla, el bot sigue operando y deja constancia del fallo.
"""
from __future__ import annotations

import requests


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
    """Texto claro: qué hizo el bot con el dinero (virtual)."""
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
    precio = res["indicadores"]["close"]
    patrimonio = res["patrimonio"]
    lineas = [
        f"Bot {simbolo} · vela {res['fecha_vela']}",
        titular,
        f"Pronóstico: {res['pronostico']:+.3%} (compra si supera {umbral:.2%})",
        f"Cierre: {precio:,.2f} USDT",
        f"Patrimonio: {patrimonio:,.2f} USDT ({patrimonio / cuenta['capital_inicial'] - 1:+.2%})",
        f"Efectivo: {cuenta['efectivo']:,.2f} USDT · BTC: {cuenta['cantidad']:.6f}",
        f"Motivo: {res['justificacion']}",
    ]
    if not res["riesgo_ok"] and propuesta != "mantener":
        lineas.append(f"El LLM propuso {propuesta} y el control de riesgo lo rechazó: {'; '.join(res['riesgo_motivos'])}")
    lineas.append("Simulación en papel: no se envían órdenes reales.")
    return "\n".join(lineas)
