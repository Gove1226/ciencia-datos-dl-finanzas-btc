"""Reglas de operación, tamaño, stop/objetivo, consistencia bot-backtest, registro completo y bloqueo de operaciones reales."""
from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd
import pytest

from backend.app import backtest as B
from backend.app import estrategia as E
from backend.app.config import Ajustes, Riesgo, validar_solo_simulacion
from backend.app.errores import OllamaNoDisponibleError, OperacionRealBloqueadaError, PropuestaInvalidaError
from backend.app.mexc import MS_DIA, MexcClient
from backend.app.paper import CuentaPaper

SIEMPRE = E.Estrategia(umbral_entrada=-1, umbral_invalidacion=-1, stop_loss=0.03, take_profit=0.06, max_dias=60)


def _cfg(**kw):
    return Riesgo(**{"capital_inicial": 50_000, "costo_operacion": 0.0005, "deslizamiento_bps": 5, **kw})


# ----------------------------------------------------------------------------- reglas puras
def test_tamano_por_riesgo_y_tope():
    est, cfg = E.Estrategia(stop_loss=0.05, riesgo_por_operacion=0.01), _cfg()
    assert E.tamano_entrada(50_000, 50_000, est, cfg) == pytest.approx(10_000)        # 1 % de riesgo / 5 % de stop
    apretado = E.Estrategia(stop_loss=0.005, riesgo_por_operacion=0.01)
    assert E.tamano_entrada(50_000, 50_000, apretado, cfg) == pytest.approx(47_500)   # tope de exposición 95 %
    assert E.tamano_entrada(50_000, 1_000, est, cfg) == 1_000                          # nunca más que el efectivo


def test_niveles_y_revision_de_vela():
    est = E.Estrategia(stop_loss=0.03, take_profit=0.06)
    stop, objetivo = E.niveles(100.0, est)
    assert (stop, objetivo) == (97.0, 106.0)
    assert E.revisar_vela(100, 105, 98, stop, objetivo) is None
    assert E.revisar_vela(100, 101, 96, stop, objetivo) == ("stop_loss", 97.0)
    assert E.revisar_vela(100, 108, 99, stop, objetivo) == ("take_profit", 106.0)
    assert E.revisar_vela(100, 108, 96, stop, objetivo) == ("stop_loss", 97.0)          # ambos: primero el stop
    assert E.revisar_vela(90, 95, 88, stop, objetivo) == ("stop_loss", 90)              # hueco: se llena a la apertura
    assert E.revisar_vela(110, 112, 109, stop, objetivo) == ("take_profit", 110)


def test_decision_de_las_reglas():
    est, cfg = E.Estrategia(umbral_entrada=0.001, umbral_invalidacion=0.0, max_dias=3), _cfg()
    d = E.decidir(0.002, False, 0, 50_000, 50_000, est, cfg)
    assert d.accion == "comprar" and d.plan["stop_loss_pct"] == est.stop_loss and d.plan["monto_usdt"] > 0
    assert E.decidir(0.0005, False, 0, 50_000, 50_000, est, cfg).motivo == "sin_senal"
    assert E.decidir(-0.001, True, 1, 50_000, 0, est, cfg).motivo == "invalidacion"
    assert E.decidir(0.0005, True, 3, 50_000, 0, est, cfg).motivo == "tiempo"
    assert E.decidir(0.0005, True, 2, 50_000, 0, est, cfg).accion == "mantener"


def test_estrategia_incoherente_se_rechaza():
    with pytest.raises(ValueError):
        E.Estrategia(umbral_entrada=0.001, umbral_invalidacion=0.01)
    with pytest.raises(ValueError):
        E.Estrategia(stop_loss=0)


# ----------------------------------------------------------------------------- backtest
def _precios(filas):
    return pd.DataFrame(filas, columns=["open", "high", "low", "close"]).assign(fecha=pd.date_range("2026-01-01", periods=len(filas)))


def test_backtest_stop_costos_y_cumplimiento():
    p = _precios([(100, 101, 99, 100), (100, 101, 99, 100), (100, 100, 90, 92), (92, 93, 91, 92)])
    est = E.Estrategia(umbral_entrada=0.001, umbral_invalidacion=-1, stop_loss=0.03, take_profit=0.5, max_dias=60)
    pron = np.array([0.01, -0.0005, -0.0005])
    r = B.correr(p, pron, [0, 1, 2], est, _cfg())
    op = r["operaciones"].iloc[0]
    assert op.motivo_salida == "stop_loss" and op.i_entrada == 1 and op.i_salida == 2
    assert op.precio_entrada == pytest.approx(100.05) and op.precio_salida == pytest.approx(round(op.stop * 0.9995, 2))
    assert r["metricas"]["comisiones_usdt"] > 0 and r["metricas"]["deslizamiento_usdt"] > 0
    # pérdida de la operación ≈ riesgo previsto (1 % del patrimonio) más costos
    assert -op.pnl_usdt == pytest.approx(500, rel=0.1)
    tabla = B.verificar_cumplimiento(r, p, pron, [0, 1, 2], est, _cfg())
    assert tabla.cumple.all()


def test_backtest_exige_emisiones_consecutivas():
    p = _precios([(100, 101, 99, 100)] * 5)
    with pytest.raises(ValueError):
        B.correr(p, np.array([0.1, 0.1]), [0, 2], SIEMPRE, _cfg())


@pytest.mark.parametrize("est", [
    SIEMPRE,
    E.Estrategia(umbral_entrada=-0.0005, umbral_invalidacion=-0.001, stop_loss=0.02, take_profit=0.04, max_dias=3),
    E.Estrategia(umbral_entrada=0.0002, umbral_invalidacion=0.0, stop_loss=0.05, take_profit=0.03, max_dias=2),
])
def test_el_bot_y_el_backtest_dan_las_mismas_operaciones(armar, velas, ahora_ms, est):
    """El replay del bot (sin LLM) y el backtest, sobre las mismas velas, deben coincidir operación por operación."""
    ag, mexc, _, store = armar()
    ag.est = est
    n = 40
    original = time.time
    time.time = lambda: ahora_ms / 1000
    try:
        res = ag.replay(n, con_llm=False)
    finally:
        time.time = original
    assert res["estado"] == "terminado", res
    N = len(velas)
    emisiones = np.arange(N - 1 - n, N - 1)
    t, pron = ag.modelo.predecir_serie(velas)
    mapa = dict(zip(t, pron))
    r = B.correr(velas, np.array([mapa[i] for i in emisiones]), emisiones, est, ag.cfg)
    bot = [o for o in reversed(store.operaciones("replay_modelo", 500))]
    assert len(bot) == len(r["operaciones"])
    for o, e in zip(bot, r["operaciones"].to_dict("records")):
        assert o["fecha_entrada"] == str(e["fecha_entrada"]) and o["motivo_salida"] == e["motivo_salida"]
        assert o["precio_entrada"] == pytest.approx(e["precio_entrada"]) and o["precio_salida"] == pytest.approx(e["precio_salida"])
        assert o["pnl_usdt"] == pytest.approx(e["pnl_usdt"], abs=1e-6)
    assert res["metricas"]["replay_modelo"]["patrimonio_final"] == pytest.approx(r["metricas"]["patrimonio_final"], abs=1e-6)


# ----------------------------------------------------------------------------- bot: LLM, protección y registro
def _ciclo(ag, ahora_ms):
    original = time.time
    time.time = lambda: ahora_ms / 1000
    try:
        return ag.ciclo_live()
    finally:
        time.time = original


def test_sin_senal_el_llm_no_puede_comprar(armar, ahora_ms):
    ag, _, _, store = armar(accion="comprar")
    ag.est = E.Estrategia(umbral_entrada=0.9)
    ag._set_estado("ejecutando")
    r = _ciclo(ag, ahora_ms)
    assert r["accion_final"] == "mantener" and r["motivo_regla"] == "sin_senal" and not r["riesgo_ok"]
    assert store.contar("ordenes_paper", "live") == 0


def test_el_llm_puede_vetar_la_entrada(armar, ahora_ms):
    ag, _, _, store = armar(accion="mantener")
    ag.est = SIEMPRE
    ag._set_estado("ejecutando")
    r = _ciclo(ag, ahora_ms)
    assert r["accion_final"] == "mantener" and r["motivo_regla"] == "veto_llm" and store.operacion_abierta("live") is None


def test_entrada_con_plan_definido_antes_de_operar(armar, ahora_ms):
    ag, _, _, store = armar(accion="comprar")
    ag.est = SIEMPRE
    ag._set_estado("ejecutando")
    r = _ciclo(ag, ahora_ms)
    op = store.operacion_abierta("live")
    assert r["accion_final"] == "comprar" and op is not None
    assert op["stop"] == pytest.approx(round(op["precio_entrada"] * 0.97, 2)) and op["objetivo"] == pytest.approx(round(op["precio_entrada"] * 1.06, 2))
    assert op["monto_usdt"] <= r["plan"]["monto_usdt"] + 0.01 and json.loads(op["plan"])["stop_loss_pct"] == 0.03


def test_stop_loss_se_ejecuta_tambien_en_pausa_y_sin_llm(armar, velas, ahora_ms):
    ag, mexc, llm, store = armar(accion="comprar")
    ag.est = SIEMPRE
    ag._set_estado("ejecutando")
    _ciclo(ag, ahora_ms)
    op = store.operacion_abierta("live")
    caida = velas.iloc[[-1]].copy()
    caida[["abre_ms", "cierra_ms"]] += MS_DIA
    caida["fecha"] += pd.Timedelta(days=1)
    caida["open"], caida["high"], caida["low"], caida["close"] = op["precio_entrada"], op["precio_entrada"], op["stop"] * 0.99, op["stop"] * 0.99
    mexc.df = pd.concat([velas, caida], ignore_index=True)
    llm.error = OllamaNoDisponibleError("apagado")
    ag.pausar()
    ag.proteger()
    cerrada = store.operaciones("live")[0]
    assert cerrada["motivo_salida"] == "stop_loss" and cerrada["pnl_usdt"] < 0 and store.operacion_abierta("live") is None
    assert ag.estado == "pausado" and any(e["tipo"] == "stop_loss" for e in store.errores())


def test_salida_por_regla_aunque_el_llm_falle(armar, velas, ahora_ms):
    ag, mexc, llm, store = armar(accion="comprar")
    ag.est = E.Estrategia(umbral_entrada=-1, umbral_invalidacion=-1, stop_loss=0.4, take_profit=1.5, max_dias=1)
    mexc.df = velas.iloc[:-1].reset_index(drop=True)
    ag._set_estado("ejecutando")
    _ciclo(ag, ahora_ms - MS_DIA)
    assert store.operacion_abierta("live") is not None
    mexc.df, llm.error = velas, PropuestaInvalidaError("JSON inválido")
    r = _ciclo(ag, ahora_ms)
    assert store.operaciones("live")[0]["motivo_salida"] == "tiempo"          # la salida se ejecutó igual
    assert ag.estado == "pausado" and "PropuestaInvalidaError" in r["aviso"]


def test_cada_decision_se_puede_reconstruir(armar, ahora_ms):
    ag, _, _, store = armar(accion="comprar")
    ag.est = SIEMPRE
    ag._set_estado("ejecutando")
    _ciclo(ag, ahora_ms)
    d = store.decision(store.decisiones("live")[0]["id"])
    reg = d["registro"]
    for clave in ("version_bot", "vela", "modelo", "pronostico", "indicadores", "estrategia", "riesgo", "cuenta_antes", "regla", "llm",
                  "riesgo_veredicto", "ejecucion"):
        assert clave in reg, clave
    assert len(reg["modelo"]["sha256"]) == 64 and reg["ejecucion"]["orden"]["estado"] == "ejecutada"
    assert "registro" not in store.decisiones("live")[0]                      # la lista va ligera; el detalle es aparte


def test_respuesta_invalida_queda_registrada_con_la_conversacion(armar, ahora_ms):
    ag, _, llm, store = armar()
    error = PropuestaInvalidaError("JSON inválido")
    error.traza = {"respuestas": ["esto no es json"]}
    llm.error = error
    ag._set_estado("ejecutando")
    _ciclo(ag, ahora_ms)
    e = [x for x in store.errores() if x["tipo"] == "PropuestaInvalidaError"][0]
    assert "esto no es json" in e["contexto"] and store.contar("ordenes_paper", "live") == 0


def test_revision_periodica_no_llena_el_registro_de_duplicados(armar, ahora_ms):
    ag, _, llm, store = armar()
    ag._set_estado("ejecutando")
    original = time.time
    time.time = lambda: ahora_ms / 1000
    try:
        ag.ciclo_live(automatico=True)
        for _ in range(3):
            assert ag.ciclo_live(automatico=True)["estado"] == "duplicado"
    finally:
        time.time = original
    assert llm.llamadas == 1 and not [e for e in store.errores() if e["tipo"] == "evento_duplicado"]


# ----------------------------------------------------------------------------- bloqueo explícito de operaciones reales
@pytest.mark.parametrize("url", ["https://contract.mexc.com", "http://api.mexc.com", "https://api.binance.com", "https://api.mexc.com.malo.com",
                                  "https://api.mexc.com/api/v3/order"])
def test_se_rechaza_cualquier_otra_conexion(url):
    with pytest.raises(OperacionRealBloqueadaError):
        MexcClient(url)


@pytest.mark.parametrize("ruta", ["/api/v3/order", "/api/v3/account", "/api/v3/batchOrders", "/api/v3/capital/withdraw/apply"])
def test_se_rechaza_cualquier_ruta_privada(ruta):
    class Nunca:
        def get(self, *a, **k):
            raise AssertionError("no debe salir ninguna petición")

    with pytest.raises(OperacionRealBloqueadaError):
        MexcClient(sesion=Nunca())._get(ruta)


@pytest.mark.parametrize("kw", [{"mexc_api_key": "mx0abc"}, {"mexc_secret_key": "s3cr3to"}, {"modo_operacion": "real"}, {"modo_operacion": "live"}])
def test_no_arranca_con_claves_de_trading_o_modo_real(kw):
    with pytest.raises(OperacionRealBloqueadaError):
        validar_solo_simulacion(Ajustes(**kw))
    validar_solo_simulacion(Ajustes())


def test_paper_usa_la_misma_aritmetica(tmp_path):
    from backend.app.store import Store
    cfg = _cfg()
    s = Store(tmp_path / "x.db")
    c = CuentaPaper(s, "live", cfg, "BTCUSDT")
    with s.tx() as con:
        o = c.ejecutar(con, "comprar", 70_000, 1, monto_usdt=10_000)
    m = E.llenar_compra(70_000, 10_000, cfg)
    assert o["precio"] == m["precio"] and o["cantidad"] == m["cantidad"] and o["costo"] == m["comision"]
