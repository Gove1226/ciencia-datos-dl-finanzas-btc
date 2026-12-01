"""Reglas de operación: la ÚNICA definición de entradas, tamaño, stop loss, take profit, salidas y costos.

La usan igual el bot (en vivo y replay) y el backtest, de modo que lo que se simula es lo que se ejecuta.

Línea de tiempo (velas diarias):
  cierre de t      -> se decide con información disponible hasta t
  apertura de t+1  -> se ejecuta la entrada o la salida por regla
  durante t+1...   -> stop loss y take profit actúan como órdenes de protección ya colocadas

Dirección: SOLO LARGO (comprar y vender lo comprado). No hay ventas en corto ni apalancamiento.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, Field, model_validator

from .config import RAIZ, Riesgo
from .errores import ConfiguracionError

RUTA_ESTRATEGIA = RAIZ / "config" / "estrategia.json"

NOMBRES_MOTIVO = {
    "entrada": "señal del modelo: pronóstico sobre el umbral",
    "sin_senal": "sin señal: el pronóstico no supera el umbral de entrada",
    "posicion_vigente": "la posición sigue vigente (sin condición de salida)",
    "stop_loss": "stop loss",
    "take_profit": "take profit",
    "invalidacion": "invalidación: el pronóstico dejó de ser positivo",
    "tiempo": "salida por tiempo máximo en la posición",
    "veto_llm": "el LLM vetó la entrada",
    "bloqueo_riesgo": "entrada bloqueada por el control de riesgo",
    "liquidacion_manual": "liquidación manual del usuario",
    "fin_periodo": "liquidación al final del periodo simulado",
}


class Estrategia(BaseModel):
    version: str = "2"
    umbral_entrada: float = Field(0.001, ge=-1, le=1)            # comprar si el pronóstico lo supera
    stop_loss: float = Field(0.03, gt=0, lt=0.5)                 # distancia bajo el precio de entrada
    take_profit: float = Field(0.06, gt=0, lt=2)                 # distancia sobre el precio de entrada
    riesgo_por_operacion: float = Field(0.01, gt=0, le=0.05)     # fracción del patrimonio que se pierde si salta el stop
    umbral_invalidacion: float = Field(0.0, ge=-1, le=1)         # salir si el pronóstico es <= a este valor
    max_dias: int = Field(5, ge=1, le=60)                        # salir tras este número de velas en la posición

    @model_validator(mode="after")
    def _coherente(self):
        if self.umbral_invalidacion > self.umbral_entrada:
            raise ValueError("el umbral de invalidación no puede superar al de entrada")
        return self


def cargar_estrategia(ruta: Path = RUTA_ESTRATEGIA) -> Estrategia:
    try:
        datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
        datos.pop("_seleccion", None)                           # metadatos de cómo se eligió (documentación)
        return Estrategia(**datos)
    except FileNotFoundError as e:
        raise ConfiguracionError(f"Falta {ruta}. Restaure config/estrategia.json.") from e
    except ValueError as e:
        raise ConfiguracionError(f"config/estrategia.json inválido: {e}") from e


# ------------------------------------------------------------------ reglas
def hay_senal(pronostico: float, est: Estrategia) -> bool:
    return pronostico > est.umbral_entrada


def tamano_entrada(patrimonio: float, efectivo: float, est: Estrategia, cfg: Riesgo) -> float:
    """USDT a invertir. Si salta el stop se pierde ~riesgo_por_operacion del patrimonio (sin contar huecos ni costos),
    con tope en la exposición máxima y en el efectivo disponible (sin apalancamiento)."""
    por_riesgo = patrimonio * est.riesgo_por_operacion / est.stop_loss
    return max(0.0, min(por_riesgo, patrimonio * cfg.exposicion_max, efectivo))


def niveles(precio_entrada: float, est: Estrategia, decimales: int = 2) -> tuple[float, float]:
    return round(precio_entrada * (1 - est.stop_loss), decimales), round(precio_entrada * (1 + est.take_profit), decimales)


def revisar_vela(apertura: float, maximo: float, minimo: float, stop: float, objetivo: float) -> tuple[str, float] | None:
    """¿Tocó la vela el stop o el objetivo? Devuelve (motivo, precio de referencia de la venta).
    Si la vela abre más allá del nivel (hueco) se llena a la apertura. Si toca ambos, se supone primero el stop (conservador)."""
    if apertura <= stop:
        return "stop_loss", apertura
    if apertura >= objetivo:
        return "take_profit", apertura
    if minimo <= stop:
        return "stop_loss", stop
    if maximo >= objetivo:
        return "take_profit", objetivo
    return None


def salida_por_regla(pronostico: float, dias_en_posicion: int, est: Estrategia) -> str | None:
    if pronostico <= est.umbral_invalidacion:
        return "invalidacion"
    if dias_en_posicion >= est.max_dias:
        return "tiempo"
    return None


@dataclass
class DecisionReglas:
    accion: str                      # comprar | vender | mantener
    motivo: str                      # clave de NOMBRES_MOTIVO
    senal: bool
    plan: dict = field(default_factory=dict)


def decidir(pronostico: float, en_posicion: bool, dias_en_posicion: int, patrimonio: float, efectivo: float,
            est: Estrategia, cfg: Riesgo) -> DecisionReglas:
    """Lo que dicen las reglas al cierre de t. El tamaño, el stop y el objetivo quedan definidos ANTES de operar."""
    senal = hay_senal(pronostico, est)
    if en_posicion:
        motivo = salida_por_regla(pronostico, dias_en_posicion, est)
        return DecisionReglas("vender", motivo, senal) if motivo else DecisionReglas("mantener", "posicion_vigente", senal)
    if not senal:
        return DecisionReglas("mantener", "sin_senal", senal)
    monto = tamano_entrada(patrimonio, efectivo, est, cfg)
    plan = {"monto_usdt": round(monto, 2), "fraccion_patrimonio": monto / patrimonio if patrimonio else 0.0,
            "stop_loss_pct": est.stop_loss, "take_profit_pct": est.take_profit,
            "perdida_prevista_en_stop_usdt": round(monto * est.stop_loss, 2), "max_dias": est.max_dias,
            "invalidacion": f"pronóstico <= {est.umbral_invalidacion:.2%}"}
    return DecisionReglas("comprar", "entrada", senal, plan)


# ------------------------------------------------------------------ ejecución simulada (misma aritmética en bot y backtest)
def _piso(x: float, paso: float) -> float:
    return math.floor(x / paso + 1e-9) * paso


def llenar_compra(precio_ref: float, monto_usdt: float, cfg: Riesgo) -> dict:
    """Compra con deslizamiento en contra y comisión incluida en el monto."""
    px = round(precio_ref * (1 + cfg.deslizamiento_bps / 10_000), cfg.decimales_precio)
    cantidad = _piso(monto_usdt / (1 + cfg.costo_operacion) / px, cfg.paso_cantidad_btc)
    nocional = cantidad * px
    return {"precio": px, "cantidad": cantidad, "nocional": nocional, "comision": nocional * cfg.costo_operacion}


def llenar_venta(precio_ref: float, cantidad: float, cfg: Riesgo) -> dict:
    px = round(precio_ref * (1 - cfg.deslizamiento_bps / 10_000), cfg.decimales_precio)
    q = _piso(cantidad, cfg.paso_cantidad_btc)
    nocional = q * px
    return {"precio": px, "cantidad": q, "nocional": nocional, "comision": nocional * cfg.costo_operacion}


def perdida_del_dia(patrimonio_hoy: float, patrimonio_ayer: float | None) -> float:
    if not patrimonio_ayer or patrimonio_ayer <= 0:
        return 0.0
    return max(0.0, 1 - patrimonio_hoy / patrimonio_ayer)
