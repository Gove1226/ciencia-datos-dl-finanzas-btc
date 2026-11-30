"""Ajuste + predicción unificados, ventanas expansivas y diagnósticos de redundancia."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import metrics as M
from . import models as MO
from .errors import FugaError, VentanaError
from .features import EscaladorTR, Ejemplos


def ajustar_y_predecir(tipo: str, cfg: dict | None, ej: Ejemplos, idx_fit, idx_eval: dict, canales,
                       device: str = "cpu", semilla: int = 0, idx_val=None, ckpt=None, bitacora=None):
    """Ajusta `tipo` ('cero'|'lineal'|'mlp'|'lstm') con idx_fit y predice cada conjunto de `idx_eval`.

    El escalador se ajusta SOLO con la parte de entrenamiento. Para redes: si `idx_val` es None se usa el 15%
    final (cronológico) de idx_fit como validación interna para la parada temprana.
    Devuelve dict(model, esc, preds{nombre: array en escala original}, info, hist).
    """
    idx_fit = np.asarray(idx_fit)
    X = ej.sel(canales)
    orden = idx_fit[np.argsort(ej.fecha_objetivo.values[idx_fit], kind="stable")]
    if tipo in ("mlp", "lstm") and idx_val is None:
        k = int(len(orden) * 0.85)
        idx_tr, idx_val = orden[:k], orden[k:]
    else:
        idx_tr = orden
    if len(idx_tr) == 0:
        raise VentanaError("El conjunto de ajuste está vacío.")
    esc = EscaladorTR(tuple(canales)).ajustar(X[idx_tr], ej.y[idx_tr], ej.fecha_objetivo[idx_tr])
    Xs = esc.x(X)
    out: dict = {"esc": esc, "info": {}, "hist": None}
    if tipo in ("cero", "lineal"):
        mdl = MO.PronosticoCero() if tipo == "cero" else MO.RegresionLineal()
        mdl.fit(Xs[idx_tr], ej.y[idx_tr])
        out["model"] = mdl
        out["preds"] = {k: mdl.predict(Xs[i]) for k, i in idx_eval.items()}
        out["info"] = {"tipo": tipo, "dispositivo": "cpu", "tiempo_s": 0.0, "cfg": {}}
        return out
    if len(idx_val) and ej.fecha_objetivo[idx_val].min() <= ej.fecha_objetivo[idx_tr].max():
        raise FugaError("La validación interna no es posterior al entrenamiento.")
    mdl, hist, info = MO.entrenar(tipo, Xs[idx_tr], esc.y(ej.y[idx_tr]), Xs[idx_val], esc.y(ej.y[idx_val]),
                                  cfg, semilla, device, ckpt, bitacora)
    out.update(model=mdl, hist=hist, info=info)
    out["preds"] = {k: esc.y_inv(MO.predecir(mdl, Xs[i], device)) for k, i in idx_eval.items()}
    return out


def predecir_conjunto(res: dict, ej: Ejemplos, canales, idx, device: str = "cpu") -> np.ndarray:
    """Predice con un resultado ya ajustado (sin reajustar nada). Úselo para TE solo tras congelar."""
    Xs = res["esc"].x(ej.sel(canales)[np.asarray(idx)])
    if res["info"]["tipo"] in ("mlp", "lstm"):
        return res["esc"].y_inv(MO.predecir(res["model"], Xs, device))
    return res["model"].predict(Xs)


def ventanas_expansivas(ej: Ejemplos, idx_tr, tipo: str, cfg, canales, device="cpu", semilla=0, n_eval=3):
    """Tres evaluaciones con ventana expansiva dentro de TR (n_eval+1 bloques cronológicos).
    Entrenamiento = bloques 1..k, evaluación = bloque k+1. Transformaciones reajustadas en cada entrenamiento."""
    orden = np.asarray(idx_tr)[np.argsort(ej.fecha_objetivo.values[np.asarray(idx_tr)], kind="stable")]
    bloques = np.array_split(orden, n_eval + 1)
    filas = []
    for k in range(1, n_eval + 1):
        fit = np.concatenate(bloques[:k])
        ev = bloques[k]
        if ej.fecha_objetivo[fit].max() >= ej.fecha_objetivo[ev].min():
            raise FugaError("El entrenamiento de la ventana no termina antes del bloque evaluado.")
        r = ajustar_y_predecir(tipo, cfg, ej, fit, {"ev": ev}, canales, device, semilla)
        m = M.resumen(ej.y[ev], r["preds"]["ev"])
        cero = M.resumen(ej.y[ev], np.zeros(len(ev)))
        filas.append({
            "ventana": k, "n_entrenamiento": len(fit), "n_evaluacion": len(ev),
            "entrenamiento_hasta": ej.fecha_objetivo[fit].max().date(),
            "evalua_desde": ej.fecha_objetivo[ev].min().date(), "evalua_hasta": ej.fecha_objetivo[ev].max().date(),
            "mae": m["mae"], "rmse": m["rmse"], "dir_acc": m["dir_acc"], "rmse_cero": cero["rmse"],
        })
    return pd.DataFrame(filas)


def redundancia(ej: Ejemplos, idx_tr, canales) -> pd.DataFrame:
    """Correlación entre los valores en t (último paso) de cada canal, usando solo TR."""
    X = ej.sel(canales)[np.asarray(idx_tr)][:, -1, :]
    return pd.DataFrame(X, columns=list(canales)).corr()


def prediccion_casi_constante(pred, y) -> dict:
    pred, y = np.asarray(pred, float), np.asarray(y, float)
    ratio = float(np.std(pred) / np.std(y))
    return {"std_pred": float(np.std(pred)), "std_real": float(np.std(y)), "ratio": ratio, "casi_constante": ratio < 0.05}
