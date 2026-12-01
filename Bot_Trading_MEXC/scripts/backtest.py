"""Backtest reproducible de la estrategia del bot (mismas reglas que en vivo).

  python scripts/backtest.py --seleccionar    # elige parámetros SOLO con VA, los guarda y genera el informe
  python scripts/backtest.py                  # genera el informe con config/estrategia.json
  python scripts/backtest.py --descargar      # actualiza las velas de MEXC del periodo nuevo

Periodos: TR (entrenamiento del modelo), VA (selección), TE (ya consultado antes de estas reglas: CONTAMINADO)
y NUEVO (posterior a los datos de la práctica; independiente pero corto).
"""
import argparse
import itertools
import json
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.stdout.reconfigure(encoding="utf-8")

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.linear_model import LinearRegression  # noqa: E402

from backend.app import backtest as B  # noqa: E402
from backend.app import estrategia as E  # noqa: E402
from backend.app.config import cargar_riesgo  # noqa: E402
from backend.app.mexc import MexcClient  # noqa: E402
from backend.app.modelo import ModeloPredictivo  # noqa: E402
from dlfin import features as F  # noqa: E402

DATOS = RAIZ / "datos"
SALIDA = RAIZ / "docs" / "backtest"
REJILLA = {"umbral_entrada": [0.0005, 0.001, 0.002, 0.003, 0.005], "stop_loss": [0.02, 0.03, 0.05],
           "take_profit": [0.04, 0.06, 0.10], "max_dias": [3, 5, 10]}
FIJOS = {"riesgo_por_operacion": 0.01, "umbral_invalidacion": 0.0}
MINIMO_OPERACIONES = 10
NOMBRES = {"TR": "TR (entrenamiento)", "VA": "VA (selección)", "TE": "TE (contaminado)", "NUEVO": "Periodo nuevo"}


def descargar() -> None:
    crudas = MexcClient().velas_crudas("BTCUSDT", "1d", 200)
    cerradas = crudas[crudas["cierra_ms"] <= int(time.time() * 1000)]
    nuevas = cerradas[cerradas["fecha"] > pd.Timestamp("2026-11-02")]
    nuevas[["fecha", "open", "high", "low", "close", "volume"]].to_csv(DATOS / "mexc_periodo_nuevo.csv", index=False)
    print(f"Periodo nuevo: {len(nuevas)} velas cerradas de MEXC ({nuevas.fecha.min().date()} → {nuevas.fecha.max().date()})")


def cargar_datos():
    cols = ["fecha", "open", "high", "low", "close", "volume"]
    base = pd.read_csv(DATOS / "btc_usd_1d.csv", parse_dates=["fecha"])[cols]
    nuevo = pd.read_csv(DATOS / "mexc_periodo_nuevo.csv", parse_dates=["fecha"])[cols]
    nuevo = nuevo[nuevo.fecha > base.fecha.max()]
    todo = pd.concat([base, nuevo], ignore_index=True)
    assert todo.fecha.is_unique and todo.fecha.is_monotonic_increasing
    return base, todo


def pct(x, d=2):
    return "no definido" if pd.isna(x) else f"{x:+.{d}%}"


def num(x, d=2):
    return "no definido" if pd.isna(x) else f"{x:,.{d}f}"


def tabla_md(df: pd.DataFrame) -> str:
    filas = ["| " + " | ".join(df.columns) + " |", "|" + "---|" * len(df.columns)]
    filas += ["| " + " | ".join(str(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join(filas)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seleccionar", action="store_true")
    ap.add_argument("--descargar", action="store_true")
    a = ap.parse_args()
    if a.descargar or not (DATOS / "mexc_periodo_nuevo.csv").exists():
        descargar()
    SALIDA.mkdir(parents=True, exist_ok=True)
    cfg = cargar_riesgo()
    modelo = ModeloPredictivo.cargar(RAIZ / "backend" / "modelo_aprobado")
    base, todo = cargar_datos()

    # particiones idénticas a las de la práctica (sobre los datos originales) y periodo nuevo posterior
    ej = F.construir_ejemplos(base, modelo.ventana, modelo.canales)
    idx = F.particionar(ej)
    periodos = {k: np.sort(ej.idx_emision[i]) for k, i in idx.items()}
    periodos["NUEVO"] = np.arange(len(base) - 1, len(todo) - 1)
    t, p = modelo.predecir_serie(todo)
    pred = np.full(len(todo), np.nan)
    pred[t] = p

    # comprobación: son las mismas predicciones de TE que produjo la corrida en Colab T4
    ref = pd.read_csv(RAIZ / "entrenamiento" / "resultados" / "predicciones_TE.csv")
    dif = float(np.max(np.abs(pred[periodos["TE"]] - ref["rendimiento_estimado"].to_numpy())))
    assert dif < 1e-5, f"El modelo versionado no reproduce las predicciones de la corrida T4 (diferencia {dif})"
    print(f"Predicciones de TE reproducidas (diferencia máxima {dif:.1e})")

    def correr(est, periodo, c=cfg, pronostico=pred):
        e = periodos[periodo]
        return B.correr(todo, pronostico[e], e, est, c)

    # referencia: regresión lineal con 20 rezagos, ajustada solo en TR
    cierre = todo.close.to_numpy()
    ret = np.r_[np.nan, cierre[1:] / cierre[:-1] - 1]
    lags = lambda e: np.stack([ret[i - 19: i + 1] for i in e])
    y = lambda e: cierre[e + 1] / cierre[e] - 1
    lin = LinearRegression().fit(lags(periodos["TR"]), y(periodos["TR"]))
    pred_lin = np.full(len(todo), np.nan)
    for e in periodos.values():
        pred_lin[e] = lin.predict(lags(e))

    # ------------------------------------------------------------ selección SOLO con VA
    def seleccionar_en_va(pronostico):
        filas = []
        for combo in itertools.product(*REJILLA.values()):
            par = dict(zip(REJILLA, combo))
            m = correr(E.Estrategia(**par, **FIJOS), "VA", pronostico=pronostico)["metricas"]
            filas.append({**par, **{k: m[k] for k in ("rendimiento_neto", "max_drawdown", "operaciones", "win_rate", "profit_factor")}})
        rejilla = pd.DataFrame(filas)
        elegibles = rejilla[rejilla.operaciones >= MINIMO_OPERACIONES]
        if elegibles.empty:
            sys.exit("Ninguna combinación alcanza el mínimo de operaciones en VA; revise la rejilla.")
        mejor = elegibles.sort_values(["rendimiento_neto", "max_drawdown"], ascending=[False, False]).iloc[0]
        par = {k: (int(mejor[k]) if k == "max_dias" else float(mejor[k])) for k in REJILLA}
        return rejilla, elegibles, par

    rejilla, elegibles, par = seleccionar_en_va(pred)
    rejilla.to_csv(SALIDA / "parametros_VA.csv", index=False)
    if a.seleccionar:
        datos = {"version": "2", **par, **FIJOS, "_seleccion": {
            "conjunto": "VA", "criterio": f"mayor rendimiento neto con al menos {MINIMO_OPERACIONES} operaciones; empate: menor drawdown",
            "combinaciones": int(len(rejilla)), "elegibles": int(len(elegibles)), "TE_utilizado_para_elegir": False,
            "costo_operacion": cfg.costo_operacion, "deslizamiento_bps": cfg.deslizamiento_bps}}
        E.RUTA_ESTRATEGIA.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    est = E.cargar_estrategia()
    print("Estrategia:", est.model_dump())

    # ------------------------------------------------------------ evaluación, referencias, cumplimiento
    resumen, cumplimiento, res = [], [], {}
    for k, e in periodos.items():
        r = correr(est, k)
        res[k] = r
        bh = B.comprar_y_mantener(todo, e, cfg)
        res[k]["bh"] = bh
        for nombre, m in (("estrategia", r["metricas"]), ("comprar y mantener", bh)):
            resumen.append({"periodo": k, "serie": nombre, "desde": todo.fecha.iloc[e[0] + 1].date(), "hasta": todo.fecha.iloc[e[-1] + 1].date(),
                            **{c: m.get(c) for c in ("patrimonio_final", "rendimiento_neto", "max_drawdown", "operaciones", "win_rate",
                                                     "profit_factor", "ganancia_media_usdt", "perdida_media_usdt", "peor_operacion_usdt",
                                                     "sharpe_anualizado", "dias", "dias_en_posicion", "comisiones_usdt", "deslizamiento_usdt")}})
        r["operaciones"].to_csv(SALIDA / f"operaciones_{k}.csv", index=False)
        r["curva"].to_csv(SALIDA / f"curva_{k}.csv", index=False)
        v = B.verificar_cumplimiento(r, todo, pred[e], e, est, cfg)
        if len(v):
            v.insert(0, "periodo", k)
            cumplimiento.append(v)
    resumen = pd.DataFrame(resumen)
    resumen.to_csv(SALIDA / "resumen.csv", index=False)
    cumplimiento = pd.concat(cumplimiento, ignore_index=True)
    cumplimiento.to_csv(SALIDA / "cumplimiento.csv", index=False)
    assert cumplimiento.cumple.all(), "Hay operaciones que incumplen las reglas"

    # consistencia por trimestre (VA y TE) a partir de la curva
    cons = []
    for k in ("VA", "TE"):
        c = res[k]["curva"].set_index("fecha")["patrimonio"]
        previo = cfg.capital_inicial
        ops = res[k]["operaciones"]
        for q, s in c.groupby(c.index.to_period("Q")):
            serie = np.r_[previo, s.to_numpy()]
            n = int((pd.to_datetime(ops.fecha_salida).dt.to_period("Q") == q).sum()) if len(ops) else 0
            cons.append({"periodo": k, "trimestre": str(q), "dias": len(s), "rendimiento_neto": serie[-1] / previo - 1,
                         "max_drawdown": B._max_drawdown(serie), "operaciones_cerradas": n})
            previo = serie[-1]
    cons = pd.DataFrame(cons)
    cons.to_csv(SALIDA / "consistencia_trimestral.csv", index=False)

    sens = []
    for k in ("VA", "TE"):
        for com, des in itertools.product([0.0, 0.0005, 0.001], [0, 5, 10]):
            m = correr(est, k, cfg.model_copy(update={"costo_operacion": com, "deslizamiento_bps": des}))["metricas"]
            sens.append({"periodo": k, "comision": com, "deslizamiento_bps": des, "rendimiento_neto": m["rendimiento_neto"],
                         "max_drawdown": m["max_drawdown"], "operaciones": m["operaciones"]})
    sens = pd.DataFrame(sens)
    sens.to_csv(SALIDA / "sensibilidad_costos.csv", index=False)

    # modelo frente a referencias (pronóstico cero y regresión lineal con 20 rezagos ajustada en TR)
    comp = []
    for k, e in periodos.items():
        for nombre, est_ in (("modelo del bot (MLP)", pred[e]), ("pronóstico cero", np.zeros(len(e))), ("regresión lineal", pred_lin[e])):
            err = est_ - y(e)
            comp.append({"periodo": k, "modelo": nombre, "n": len(e), "MAE": np.abs(err).mean(), "RMSE": np.sqrt((err ** 2).mean())})
    comp = pd.DataFrame(comp)
    comp.to_csv(SALIDA / "modelo_vs_referencias.csv", index=False)

    # lo mismo en dinero: las reglas y los costos aplicados a cada pronóstico, fuera de TR
    _, _, par_lin = seleccionar_en_va(pred_lin)
    variantes = (("modelo del bot (MLP)", pred, est),
                 ("regresión lineal, mismas reglas", pred_lin, est),
                 ("regresión lineal, parámetros propios", pred_lin, E.Estrategia(**par_lin, **FIJOS)),
                 ("pronóstico cero", np.zeros(len(todo)), est))
    dinero = []
    for k in ("VA", "TE", "NUEVO"):
        for nombre, pronostico, reglas in variantes:
            m = correr(reglas, k, pronostico=pronostico)["metricas"]
            dinero.append({"periodo": k, "serie": nombre, **{c: getattr(reglas, c) for c in REJILLA},
                           **{c: m[c] for c in ("rendimiento_neto", "max_drawdown", "operaciones", "win_rate", "profit_factor")}})
    dinero = pd.DataFrame(dinero)
    dinero.to_csv(SALIDA / "estrategia_vs_referencias.csv", index=False)

    fig, ax = plt.subplots(3, 1, figsize=(10, 8.5))
    for eje, k in zip(ax, ("VA", "TE", "NUEVO")):
        e = periodos[k]
        fechas = todo.fecha.iloc[e + 1]
        eje.plot(res[k]["curva"].fecha, res[k]["curva"].patrimonio, label="estrategia")
        eje.plot(fechas, res[k]["bh"]["curva"], label="comprar y mantener", alpha=0.8)
        eje.axhline(cfg.capital_inicial, color="gray", ls=":", label="efectivo")
        eje.set_title(f"{NOMBRES[k]} — patrimonio (USDT)")
        eje.legend(loc="lower left", fontsize=8)
    plt.tight_layout()
    plt.savefig(SALIDA / "patrimonio.png", dpi=120)
    plt.close(fig)

    escribir_informe(est, cfg, rejilla, elegibles, resumen, cumplimiento, cons, sens, comp, dinero)
    print(dinero[["periodo", "serie", "rendimiento_neto", "max_drawdown", "operaciones"]].to_string(index=False))
    print(resumen[["periodo", "serie", "rendimiento_neto", "max_drawdown", "operaciones", "win_rate"]].to_string(index=False))
    print(f"Cumplimiento: {int(cumplimiento.cumple.sum())}/{len(cumplimiento)} operaciones cumplen las reglas")


def escribir_informe(est, cfg, rejilla, elegibles, resumen, cumplimiento, cons, sens, comp, dinero) -> None:
    def fila(periodo, serie):
        return resumen[(resumen.periodo == periodo) & (resumen.serie == serie)].iloc[0]

    fuera = ("VA", "TE", "NUEVO")
    celda = dinero.assign(texto=[f"{pct(r.rendimiento_neto)} (caída {r.max_drawdown:.2%}, {r.operaciones} op.)" for r in dinero.itertuples()])
    series = list(dict.fromkeys(dinero.serie))
    td = pd.DataFrame([{"Pronóstico": s, **{NOMBRES[k]: celda[(celda.serie == s) & (celda.periodo == k)].texto.iloc[0] for k in fuera}}
                       for s in series])
    neto = dinero.pivot_table(index="periodo", columns="serie", values="rendimiento_neto")
    lineales = [s for s in series if s.startswith("regresión lineal")]
    mlp = neto["modelo del bot (MLP)"]
    mejor_que = [NOMBRES[k] for k in fuera if all(mlp[k] > neto.loc[k, s] for s in lineales)]
    no_mejor = [NOMBRES[k] for k in fuera if NOMBRES[k] not in mejor_que]
    propios = dinero[dinero.serie == "regresión lineal, parámetros propios"].iloc[0]
    lectura_dinero = (f"El modelo del bot rinde más que las dos variantes de la regresión lineal en: {', '.join(mejor_que) or 'ningún periodo'}; "
                      f"no las supera en: {', '.join(no_mejor) or 'ningún periodo'}.")

    t = []
    for k in ("TR", "VA", "TE", "NUEVO"):
        for serie in ("estrategia", "comprar y mantener"):
            r = fila(k, serie)
            es = serie == "estrategia"
            t.append({"Periodo": NOMBRES[k], "Serie": serie, "Rend. neto": pct(r.rendimiento_neto), "Máx. drawdown": pct(r.max_drawdown),
                      "Operaciones": int(r.operaciones), "Win rate": pct(r.win_rate, 0).lstrip("+") if es else "—",
                      "Profit factor": num(r.profit_factor) if es else "—", "Sharpe": num(r.sharpe_anualizado) if es else "—",
                      "Días en posición": f"{int(r.dias_en_posicion)} de {int(r.dias)}" if es else "todos",
                      "Comisión + desliz.": num(r.comisiones_usdt + (r.deslizamiento_usdt if es else 0))})
    ops = []
    for k in ("TR", "VA", "TE", "NUEVO"):
        r = fila(k, "estrategia")
        ops.append({"Periodo": NOMBRES[k], "Ganancia media (USDT)": num(r.ganancia_media_usdt), "Pérdida media (USDT)": num(r.perdida_media_usdt),
                    "Peor operación (USDT)": num(r.peor_operacion_usdt)})
    tc = cons.assign(rendimiento_neto=cons.rendimiento_neto.map(pct), max_drawdown=cons.max_drawdown.map(pct))
    tc.columns = ["Periodo", "Trimestre", "Días", "Rend. neto", "Máx. drawdown", "Operaciones cerradas"]
    positivos = int((cons.rendimiento_neto > 0).sum())
    ts = sens.pivot_table(index=["periodo", "comision"], columns="deslizamiento_bps", values="rendimiento_neto").reset_index()
    ts["comision"] = ts["comision"].map(lambda x: f"{x:.2%}")
    for c in (0, 5, 10):
        ts[c] = ts[c].map(pct)
    ts.columns = ["Periodo", "Comisión", "Desliz. 0 pb", "Desliz. 5 pb", "Desliz. 10 pb"]
    tm = comp.assign(MAE=comp.MAE.map(lambda x: f"{x:.5f}"), RMSE=comp.RMSE.map(lambda x: f"{x:.5f}"))
    tm.columns = ["Periodo", "Modelo", "Ejemplos", "MAE", "RMSE"]
    va, te, nu = fila("VA", "estrategia"), fila("TE", "estrategia"), fila("NUEVO", "estrategia")
    rm = comp.pivot_table(index="periodo", columns="modelo", values="RMSE")
    gana_cero = [k for k in ("VA", "TE", "NUEVO") if rm.loc[k, "modelo del bot (MLP)"] < rm.loc[k, "pronóstico cero"]]
    gana_lin = [k for k in ("VA", "TE", "NUEVO") if rm.loc[k, "modelo del bot (MLP)"] < rm.loc[k, "regresión lineal"]]
    supera_efectivo = [NOMBRES[k] for k in ("VA", "TE", "NUEVO") if fila(k, "estrategia").rendimiento_neto > 0]
    positivas = int((rejilla.rendimiento_neto > 0).sum())

    md = f"""# Estrategia, riesgo y backtest

Generado por `scripts/backtest.py`. Las reglas viven en `backend/app/estrategia.py` y las usan **igual** el bot y el backtest
(hay una prueba que compara operación por operación el replay del bot con el backtest).

## Reglas de operación
| Elemento | Regla |
|---|---|
| Dirección | **Solo largo** (comprar y vender lo comprado) |
| Entrada | Al cierre de t, si no hay posición y el pronóstico > **{est.umbral_entrada:.2%}**; se ejecuta en la apertura de t+1. El LLM puede **vetarla**, nunca crearla |
| Tamaño (definido antes de operar) | `riesgo / stop` = {est.riesgo_por_operacion:.0%} / {est.stop_loss:.0%} del patrimonio, con tope de exposición {cfg.exposicion_max:.0%} y sin superar el efectivo |
| Stop loss | **{est.stop_loss:.0%}** bajo el precio de entrada |
| Take profit | **{est.take_profit:.0%}** sobre el precio de entrada |
| Invalidación | Pronóstico ≤ {est.umbral_invalidacion:.2%} al cierre: la razón para estar comprado desaparece → vender en t+1 |
| Salida por tiempo | Tras **{est.max_dias}** velas en la posición → vender en t+1 |
| Orden de prioridad | Stop y objetivo actúan durante la vela (si toca ambos, se supone el stop; con hueco se llena a la apertura). Invalidación y tiempo, al cierre |
| Pérdida diaria | Con caída ≥ {cfg.perdida_diaria_max:.0%} en el día se bloquean entradas nuevas; las salidas siempre se permiten |
| Costos | Comisión **{cfg.costo_operacion:.2%}** por operación (taker de MEXC al contado) y deslizamiento **{cfg.deslizamiento_bps:.0f} pb** en contra, en compra y venta |

### ¿Por qué solo largo?
- El mercado al contado de MEXC no permite vender lo que no se tiene; ir en corto exigiría futuros o margen, con **apalancamiento, riesgo de liquidación y costos de financiamiento**.
- La pérdida de un corto no tiene tope y BTC presenta movimientos diarios de ±15 %.
- La práctica del curso exige sin ventas en corto ni apalancamiento.
- Costo de esta decisión: en periodos bajistas la estrategia solo puede quedarse en efectivo o perder poco; no gana con las caídas.

### Justificación de los límites de riesgo
- **{est.riesgo_por_operacion:.0%} de riesgo por operación:** diez stops seguidos restan alrededor del 10 % del capital, una racha recuperable. Es un valor fijado de antemano (no optimizado). Un hueco puede hacer que la pérdida real sea mayor.
- **Stop {est.stop_loss:.0%} y objetivo {est.take_profit:.0%}:** la volatilidad diaria de BTC fue de ≈ 2–3 % en la muestra; un stop mucho menor saltaría por ruido. Se eligieron en VA entre 2/3/5 % y 4/6/10 %.
- **Exposición máxima {cfg.exposicion_max:.0%}:** deja margen para costos y evita apalancamiento.
- **Pérdida diaria {cfg.perdida_diaria_max:.0%}:** frena entradas tras un día anómalo (cercano a dos desviaciones diarias).

## Cómo se eligieron los parámetros
Rejilla de {len(rejilla)} combinaciones (umbral, stop, objetivo y duración) evaluadas **solo en VA**. Criterio fijado antes de ver resultados: mayor rendimiento neto
entre las que tengan al menos {MINIMO_OPERACIONES} operaciones ({len(elegibles)} cumplían); empate, menor drawdown. En VA, {positivas} de {len(rejilla)} combinaciones tuvieron rendimiento positivo.
Con tantas combinaciones y pocas operaciones, **el resultado de VA es optimista** (sobreajuste de selección). Detalle: `docs/backtest/parametros_VA.csv`.

> **Declaración de contaminación:** TE ya se había consultado antes de definir estas reglas. No se usó para elegir parámetros, pero **ya no es una evaluación intacta**.
> Por eso se añade un **periodo nuevo** (posterior a los datos de la práctica, velas de MEXC): es independiente, pero demasiado corto para concluir algo.

## Resultados (con comisiones y deslizamiento)
Capital inicial {cfg.capital_inicial:,.0f} USDT. Comprar y mantener usa {cfg.exposicion_max:.0%} del capital, por lo que asume mucho más riesgo que la estrategia.

{tabla_md(pd.DataFrame(t))}

![Patrimonio](backtest/patrimonio.png)

### Pérdidas por operación
{tabla_md(pd.DataFrame(ops))}

### Consistencia por trimestre
{tabla_md(tc)}

Trimestres con rendimiento positivo: **{positivos} de {len(cons)}**.

### Sensibilidad a costos
Rendimiento neto según comisión y deslizamiento (0 % es el supuesto del proyecto final; 0.10 % el académico de la práctica):

{tabla_md(ts)}

## Cumplimiento de las reglas
Cada operación simulada se audita (entrada con señal, ejecución en t+1, tamaño dentro del plan, stop y objetivo según la regla y salida justificada):
**{int(cumplimiento.cumple.sum())} de {len(cumplimiento)} operaciones cumplen** (`docs/backtest/cumplimiento.csv`).

## Modelo frente a referencias fuera de muestra
{tabla_md(tm)}

## Modelo frente a referencias después de costos
Las mismas reglas de ejecución, comisión y deslizamiento aplicados a cada pronóstico. La regresión lineal se ajustó solo en TR y se muestra de dos formas:
con las reglas del bot y con **parámetros propios** elegidos en VA con la misma rejilla y el mismo criterio (umbral {propios.umbral_entrada:.2%}, stop {propios.stop_loss:.0%},
objetivo {propios.take_profit:.0%}, {int(propios.max_dias)} velas), porque las reglas del bot se eligieron con el pronóstico del MLP y podrían favorecerlo.
El pronóstico cero nunca supera el umbral de entrada: equivale a quedarse en efectivo.

{tabla_md(td)}

**Lectura:** {lectura_dinero} En VA los parámetros se eligieron sobre ese mismo periodo, TE está contaminado y el periodo nuevo es muy corto,
por lo que ninguna de estas diferencias demuestra una ventaja estable. Detalle: `docs/backtest/estrategia_vs_referencias.csv`.

## Lectura y limitaciones
- RMSE: el modelo es menor que el pronóstico cero en {", ".join(gana_cero) or "ningún periodo"} y menor que la regresión lineal en {", ".join(gana_lin) or "ningún periodo"}; las diferencias frente a cero son mínimas.
- **Después de costos**, la estrategia rinde {pct(va.rendimiento_neto)} en VA (periodo de selección), {pct(te.rendimiento_neto)} en TE y {pct(nu.rendimiento_neto)} en el periodo nuevo, frente a 0 % de efectivo.
  Rendimiento positivo en: {", ".join(supera_efectivo) or "ninguno"}. **No hay evidencia de que la estrategia sea rentable de forma consistente.**
- El control de riesgo limita las pérdidas (menor exposición y stops), pero no crea ventaja predictiva.
- Limitaciones: un solo activo; velas diarias (el orden dentro del día entre máximo y mínimo se desconoce y se supone el peor caso); datos de entrenamiento de Yahoo y periodo nuevo de MEXC; el veto del LLM no está incluido en el backtest.
"""
    (RAIZ / "docs" / "ESTRATEGIA.md").write_text(md, encoding="utf-8")


if __name__ == "__main__":
    main()
