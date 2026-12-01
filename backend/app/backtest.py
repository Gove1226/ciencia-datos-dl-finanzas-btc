"""Backtest con las MISMAS reglas y la misma aritmética de ejecución que el bot (backend/app/estrategia.py).

El LLM no participa: solo puede vetar entradas, así que el backtest es la estrategia sin vetos.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import estrategia as E
from .config import Riesgo


def _max_drawdown(serie) -> float:
    s = np.asarray(serie, float)
    pico = np.maximum.accumulate(s)
    return float(((s - pico) / pico).min())


def correr(precios: pd.DataFrame, pronostico: np.ndarray, emisiones, est: E.Estrategia, cfg: Riesgo,
           capital: float | None = None) -> dict:
    """precios: fecha, open, high, low, close. pronostico[k] corresponde a emisiones[k] (posición t en `precios`).
    Las emisiones deben ser consecutivas y t+1 debe existir."""
    t_all = np.asarray(emisiones, int)
    if len(t_all) == 0 or len(t_all) != len(pronostico):
        raise ValueError("Emisiones y pronósticos deben ser no vacíos y del mismo tamaño.")
    if not np.all(np.diff(t_all) == 1) or t_all[-1] + 1 >= len(precios):
        raise ValueError("Las emisiones deben ser consecutivas y tener vela siguiente para ejecutar.")
    o, h, l, c = (precios[x].to_numpy(float) for x in ("open", "high", "low", "close"))
    f = pd.DatetimeIndex(precios["fecha"])
    capital = cfg.capital_inicial if capital is None else capital
    efectivo, op, costos, desliz = float(capital), None, 0.0, 0.0
    ops, curva, patrimonio_previo = [], [], None

    def cerrar(i: int, precio_ref: float, motivo: str):
        nonlocal efectivo, op, costos, desliz
        v = E.llenar_venta(precio_ref, op["cantidad"], cfg)
        neto = v["nocional"] - v["comision"]
        efectivo += neto
        costos += v["comision"]
        desliz += abs(precio_ref - v["precio"]) * v["cantidad"]
        pnl = neto - op["gasto"]
        ops.append({**op, "i_salida": i, "fecha_salida": f[i].date(), "precio_salida": v["precio"], "motivo_salida": motivo,
                    "comision_salida": v["comision"], "pnl_usdt": pnl, "rendimiento": pnl / op["gasto"], "dias": i - op["i_entrada"] + 1})
        op = None

    for k, t in enumerate(t_all):
        patrimonio_t = efectivo + (op["cantidad"] * c[t] if op else 0.0)
        perdida = E.perdida_del_dia(patrimonio_t, patrimonio_previo)
        patrimonio_previo = patrimonio_t
        dias = (t - op["i_entrada"] + 1) if op else 0
        dec = E.decidir(float(pronostico[k]), op is not None, dias, patrimonio_t, efectivo, est, cfg)
        i = t + 1
        if dec.accion == "vender":
            cerrar(i, o[i], dec.motivo)
        elif dec.accion == "comprar" and perdida < cfg.perdida_diaria_max:
            m = E.llenar_compra(o[i], dec.plan["monto_usdt"], cfg)
            if m["nocional"] >= cfg.tamano_minimo_usdt:
                gasto = m["nocional"] + m["comision"]
                efectivo -= gasto
                costos += m["comision"]
                desliz += abs(m["precio"] - o[i]) * m["cantidad"]
                stop, objetivo = E.niveles(m["precio"], est, cfg.decimales_precio)
                op = {"i_emision": int(t), "i_entrada": int(i), "fecha_entrada": f[i].date(), "pronostico": float(pronostico[k]),
                      "precio_entrada": m["precio"], "cantidad": m["cantidad"], "gasto": gasto, "monto_plan": dec.plan["monto_usdt"],
                      "patrimonio_al_decidir": patrimonio_t, "stop": stop, "objetivo": objetivo, "comision_entrada": m["comision"]}
        if op:                                                   # protección durante la vela t+1
            r = E.revisar_vela(o[i], h[i], l[i], op["stop"], op["objetivo"])
            if r:
                cerrar(i, r[1], r[0])
        if k == len(t_all) - 1 and op:
            cerrar(i, c[i], "fin_periodo")
        curva.append({"fecha": f[i], "patrimonio": efectivo + (op["cantidad"] * c[i] if op else 0.0), "en_posicion": op is not None})

    curva = pd.DataFrame(curva)
    tr = pd.DataFrame(ops)
    return {"operaciones": tr, "curva": curva, "metricas": metricas(curva, tr, capital, costos, desliz)}


def metricas(curva: pd.DataFrame, ops: pd.DataFrame, capital: float, costos: float, desliz: float) -> dict:
    eq = np.r_[capital, curva["patrimonio"].to_numpy()]
    ret = np.diff(eq) / eq[:-1]
    n = len(ops)
    gan = ops.loc[ops.pnl_usdt > 0, "pnl_usdt"] if n else pd.Series(dtype=float)
    per = ops.loc[ops.pnl_usdt <= 0, "pnl_usdt"] if n else pd.Series(dtype=float)
    fuera = float((ops["i_salida"] - ops["i_entrada"] + 1).sum()) if n else 0.0
    return {
        "patrimonio_final": float(eq[-1]), "rendimiento_neto": float(eq[-1] / capital - 1), "max_drawdown": _max_drawdown(eq),
        "operaciones": n, "win_rate": float((ops.pnl_usdt > 0).mean()) if n else float("nan"),
        "profit_factor": float(gan.sum() / -per.sum()) if n and per.sum() < 0 else float("nan"),
        "ganancia_media_usdt": float(gan.mean()) if len(gan) else float("nan"),
        "perdida_media_usdt": float(per.mean()) if len(per) else float("nan"),
        "peor_operacion_usdt": float(ops.pnl_usdt.min()) if n else float("nan"),
        "sharpe_anualizado": float(ret.mean() / ret.std(ddof=1) * np.sqrt(365)) if len(ret) > 1 and ret.std(ddof=1) > 0 else float("nan"),
        "dias": int(len(curva)), "dias_en_posicion": int(fuera), "comisiones_usdt": float(costos), "deslizamiento_usdt": float(desliz),
        "salidas": ops["motivo_salida"].value_counts().to_dict() if n else {},
    }


def comprar_y_mantener(precios: pd.DataFrame, emisiones, cfg: Riesgo, capital: float | None = None) -> dict:
    """Referencia pasiva: compra con el mismo tope de exposición y costos, mantiene y vende al final."""
    t = np.asarray(emisiones, int)
    o, c = precios["open"].to_numpy(float), precios["close"].to_numpy(float)
    capital = cfg.capital_inicial if capital is None else capital
    m = E.llenar_compra(o[t[0] + 1], capital * cfg.exposicion_max, cfg)
    efectivo = capital - m["nocional"] - m["comision"]
    curva = efectivo + m["cantidad"] * c[t + 1]
    v = E.llenar_venta(c[t[-1] + 1], m["cantidad"], cfg)
    curva[-1] = efectivo + v["nocional"] - v["comision"]
    eq = np.r_[capital, curva]
    return {"patrimonio_final": float(eq[-1]), "rendimiento_neto": float(eq[-1] / capital - 1), "max_drawdown": _max_drawdown(eq),
            "operaciones": 1, "comisiones_usdt": float(m["comision"] + v["comision"]), "curva": curva}


def verificar_cumplimiento(res: dict, precios: pd.DataFrame, pronostico: np.ndarray, emisiones, est: E.Estrategia, cfg: Riesgo) -> pd.DataFrame:
    """Audita cada operación contra las reglas (entrada, tamaño, niveles y salida)."""
    pos = {int(t): float(p) for t, p in zip(emisiones, pronostico)}
    o, h, l = (precios[x].to_numpy(float) for x in ("open", "high", "low"))
    filas = []
    for n, op in enumerate(res["operaciones"].to_dict("records"), 1):
        i_s, motivo = int(op["i_salida"]), op["motivo_salida"]
        stop, objetivo = E.niveles(op["precio_entrada"], est, cfg.decimales_precio)
        if motivo == "stop_loss":
            salida_ok = l[i_s] <= op["stop"] or o[i_s] <= op["stop"]
        elif motivo == "take_profit":
            salida_ok = h[i_s] >= op["objetivo"] or o[i_s] >= op["objetivo"]
        elif motivo == "invalidacion":
            salida_ok = pos[i_s - 1] <= est.umbral_invalidacion
        elif motivo == "tiempo":
            salida_ok = (i_s - 1) - op["i_entrada"] + 1 >= est.max_dias
        else:
            salida_ok = motivo == "fin_periodo"
        maximo = E.tamano_entrada(op["patrimonio_al_decidir"], op["patrimonio_al_decidir"], est, cfg)
        filas.append({
            "operacion": n, "entrada_con_senal": pos[op["i_emision"]] > est.umbral_entrada,
            "ejecutada_en_t_mas_1": op["i_entrada"] == op["i_emision"] + 1,
            "tamano_dentro_del_plan": op["gasto"] <= maximo + 0.01,
            "stop_y_objetivo_segun_regla": np.isclose(op["stop"], stop) and np.isclose(op["objetivo"], objetivo),
            "salida_justificada": bool(salida_ok), "motivo_salida": motivo,
        })
    t = pd.DataFrame(filas)
    if len(t):
        cols = [c for c in t.columns if c not in ("operacion", "motivo_salida")]
        t["cumple"] = t[cols].all(axis=1)
    return t
