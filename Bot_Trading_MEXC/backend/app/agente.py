"""Ciclo del agente: proteger posición -> observar -> modelo -> reglas -> LLM confirma o veta -> riesgo -> Paper -> registrar.

Las reglas (estrategia.py) deciden entradas y salidas, igual que en el backtest. El LLM solo puede vetar una entrada
y explicar la decisión; nunca crea operaciones ni bloquea una salida.

Estados: detenido | ejecutando | pausado. Detener y pausar no liquidan. En pausa se siguen aplicando el stop loss y el
take profit (órdenes de protección ya colocadas); detenido no se ejecuta nada.
"""
from __future__ import annotations

import threading
import time

import numpy as np
import pandas as pd

from . import estrategia as E
from . import riesgo as R
from .avisos import NotificadorTelegram, mensaje_decision, mensaje_salida
from .config import Ajustes, Riesgo
from .errores import (AgenteError, DatoAtrasadoError, DatosInvalidosError, MexcError, OllamaNoDisponibleError,
                      PropuestaInvalidaError)
from .llm import ACCIONES, OllamaClient
from .mexc import MS_DIA, MexcClient, validar_velas
from .modelo import ModeloPredictivo
from .paper import CuentaPaper, tiene_posicion
from .seguridad import SecretoEnPromptError
from .store import Store, ahora
from .version import VERSION

ERRORES_LLM = (OllamaNoDisponibleError, PropuestaInvalidaError, SecretoEnPromptError)
ERRORES_PAUSA = (MexcError, DatoAtrasadoError, DatosInvalidosError) + ERRORES_LLM
MODOS_REPLAY = {"replay_llm": "llm", "replay_modelo": "modelo", "replay_bh": "bh"}


def _fecha(valor) -> str:
    return str(pd.Timestamp(valor).date())


class Agente:
    def __init__(self, store: Store, mexc: MexcClient, modelo: ModeloPredictivo, llm: OllamaClient, riesgo: Riesgo, ajustes: Ajustes,
                 avisos: NotificadorTelegram | None = None, estrategia: E.Estrategia | None = None):
        self.store, self.mexc, self.modelo, self.llm, self.cfg, self.aj = store, mexc, modelo, llm, riesgo, ajustes
        self.est = estrategia or E.cargar_estrategia()
        self.avisos = avisos or NotificadorTelegram()      # sin configurar no envía nada
        self.simbolo = ajustes.simbolo
        self._lock = threading.RLock()
        self._despertar, self._parar = threading.Event(), threading.Event()
        self._hilo: threading.Thread | None = None
        self.cuentas: dict[str, CuentaPaper] = {}
        # Recuperación tras reinicio: el estado financiero vive en SQLite; el agente vuelve 'pausado' (seguro).
        previo = store.kv_get("estado_agente", "detenido")
        self.estado = "pausado" if previo == "ejecutando" else previo
        if previo == "ejecutando":
            store.registrar_error("reinicio", "El backend se reinició con el agente en ejecución; se recuperó el estado desde SQLite "
                                  "y el agente quedó en pausa. Pulse 'Iniciar' para reanudar (las velas ya procesadas no se repiten).", "live")
        self.ultimo_error = store.kv_get("ultimo_error")
        self.replay_estado = store.kv_get("replay_estado", {"estado": "sin_ejecutar"})
        self.cuenta("live")

    # ------------------------------------------------------------------ utilidades
    def cuenta(self, modo: str) -> CuentaPaper:
        if modo not in self.cuentas:
            self.cuentas[modo] = CuentaPaper(self.store, modo, self.cfg, self.simbolo)
        return self.cuentas[modo]

    def _set_estado(self, e: str):
        self.estado = e
        self.store.kv_set("estado_agente", e)

    def _fallo(self, e: Exception, modo: str):
        """Registra (con la conversación del LLM si la hay), informa y PAUSA nuevas decisiones."""
        msg = f"{type(e).__name__}: {e}"
        traza = getattr(e, "traza", None)
        self.store.registrar_error(type(e).__name__, str(e), modo, {"llm": traza} if traza else None)
        self.ultimo_error = {"tipo": type(e).__name__, "mensaje": str(e), "utc": ahora()}
        self.store.kv_set("ultimo_error", self.ultimo_error)
        if modo == "live":
            self._set_estado("pausado")
            self._avisar(f"⚠️ El bot {self.simbolo} se pausó.\n{msg[:500]}\nRevisa la interfaz y pulsa Iniciar para reanudar.")
        return msg

    def _avisar(self, texto: str, timeout: float | None = None) -> None:
        """Envía el aviso si está configurado. Un fallo del aviso nunca detiene ni altera la operación."""
        motivo = self.avisos.enviar(texto, timeout)
        if motivo:
            self.store.registrar_error("aviso_fallido", motivo, "live")

    def programa_iniciado(self) -> None:
        self._cierre_avisado = False
        self._avisar(f"🟢 Programa del bot {self.simbolo} abierto (estado: {self.estado}). "
                     "Pulsa Iniciar en la interfaz para que empiece a decidir.")

    def programa_cerrado(self) -> None:
        """Sin candado a propósito: al cerrar no se espera a que termine un ciclo. Avisa una sola vez."""
        if getattr(self, "_cierre_avisado", False):
            return
        self._cierre_avisado = True
        self._avisar(f"🔴 Programa del bot {self.simbolo} cerrado: no habrá decisiones hasta que lo vuelvas a abrir.", timeout=4)

    # ------------------------------------------------------------------ protección: stop loss y take profit
    def revisar_salidas(self, modo: str, velas: pd.DataFrame) -> dict | None:
        """Aplica el stop y el objetivo a las velas desde la entrada (misma regla que el backtest)."""
        op = self.store.operacion_abierta(modo)
        if not op or op["stop"] is None:
            return None
        cuenta = self.cuenta(modo)
        for _, v in velas[velas["abre_ms"] >= op["abre_ms_entrada"]].iterrows():
            r = E.revisar_vela(float(v["open"]), float(v["high"]), float(v["low"]), op["stop"], op["objetivo"])
            if not r:
                continue
            motivo, precio_ref = r
            abre, fecha = int(v["abre_ms"]), _fecha(v["fecha"])
            with self.store.tx() as con:
                orden = cuenta.ejecutar(con, "vender", precio_ref, abre)
                if orden["estado"] != "ejecutada":
                    return None
                cerrada = self.store.cerrar_operacion(con, op, abre, fecha, orden, motivo)
                cuenta.valorar(con, abre - MS_DIA, _fecha(pd.Timestamp(v["fecha"]) - pd.Timedelta(days=1)), orden["precio"])
            if modo == "live":
                self.store.registrar_error(motivo, f"Salida por {E.NOMBRES_MOTIVO[motivo]} a {orden['precio']:,.2f} "
                                           f"(resultado {cerrada['pnl_usdt']:+,.2f} USDT)", modo)
                self._avisar(mensaje_salida(cerrada, self.simbolo))
            return cerrada
        return None

    # ------------------------------------------------------------------ núcleo de decisión
    def procesar_vela(self, modo: str, cerradas: pd.DataFrame, px_ejec: float, px_val: float, usar_llm: bool = True,
                      activo: bool = True, regla: str = "modelo") -> dict:
        """Decide sobre la ÚLTIMA vela cerrada de `cerradas` (ya validada). Idempotente por vela."""
        fila = cerradas.iloc[-1]
        abre_ms, fecha_vela = int(fila["abre_ms"]), _fecha(fila["fecha"])
        cuenta = self.cuenta(modo)
        if self.store.vela_procesada(modo, self.simbolo, abre_ms):
            self.store.registrar_error("evento_duplicado", f"La vela {fecha_vela} ya fue procesada en modo '{modo}'; se ignora sin operar.", modo)
            return {"estado": "duplicado", "fecha_vela": fecha_vela}
        pred = self.modelo.predecir(cerradas)
        pron = pred["pronostico"]
        close_t, close_prev = float(fila["close"]), float(cerradas["close"].iloc[-2])
        cu = cuenta.estado()
        pos = tiene_posicion(cu["cantidad"], self.cfg.paso_cantidad_btc)
        op = self.store.operacion_abierta(modo)
        dias = int((cerradas["abre_ms"] >= op["abre_ms_entrada"]).sum()) if op else 0
        patrimonio_t = cu["efectivo"] + cu["cantidad"] * close_t
        previo = self.store.kv_get(f"v_decision_{modo}")
        perdida = E.perdida_del_dia(patrimonio_t, previo["v"] if previo and previo["abre_ms"] == abre_ms - MS_DIA else None)

        if regla == "bh":
            monto = min(self.cfg.exposicion_max * patrimonio_t, cu["efectivo"])
            dec = E.DecisionReglas("mantener", "posicion_vigente", False) if pos else \
                E.DecisionReglas("comprar", "entrada", True, {"monto_usdt": monto})
        else:
            dec = E.decidir(pron, pos, dias, patrimonio_t, cu["efectivo"], self.est, self.cfg)

        met, propuesta, fallo_llm, contexto = {}, None, None, None
        if usar_llm and regla != "bh":
            contexto = {"simbolo": self.simbolo, "fecha_vela": fecha_vela, "precio_cierre": close_t,
                        "pronostico_modelo_siguiente_dia": round(pron, 6), "umbral_entrada": self.est.umbral_entrada,
                        "senal_modelo": dec.senal, "indicadores": pred["indicadores"],
                        "posicion": {"efectivo_usdt": round(cu["efectivo"], 2), "btc": cu["cantidad"], "tiene_posicion": pos,
                                     "dias_en_posicion": dias, "stop": op["stop"] if op else None, "objetivo": op["objetivo"] if op else None},
                        "decision_de_las_reglas": dec.accion, "motivo_de_las_reglas": E.NOMBRES_MOTIVO[dec.motivo],
                        "plan_si_se_compra": dec.plan, "acciones_permitidas": list(ACCIONES)}
            herr = {
                "consultar_indicadores": lambda: pred["indicadores"],
                "consultar_posicion": lambda: {"efectivo_usdt": round(cu["efectivo"], 2), "btc": cu["cantidad"],
                                               "valor_posicion": round(cu["cantidad"] * close_t, 2), "patrimonio": round(patrimonio_t, 2)},
                "consultar_riesgo": lambda: {**R.estado_riesgo(cu["efectivo"], cu["cantidad"], close_t, close_prev, self.cfg),
                                             "perdida_diaria": perdida, "stop_loss": self.est.stop_loss, "take_profit": self.est.take_profit,
                                             "riesgo_por_operacion": self.est.riesgo_por_operacion},
            }
            try:
                prop, met = self.llm.proponer(contexto, herr, self.simbolo, fecha_vela)
                propuesta, justificacion = prop.accion, prop.justificacion
                fuente = "llm"
            except ERRORES_LLM as e:
                if dec.accion != "vender":          # sin el LLM no se abre nada: se detiene el ciclo y se reintenta
                    raise
                fallo_llm, fuente = e, "reglas"     # una salida de protección nunca depende del LLM
                justificacion = f"LLM no disponible; salida ejecutada por regla ({type(e).__name__})."
        elif regla == "bh":
            justificacion, fuente = "comprar y mantener (referencia pasiva)", "bh"
        else:
            justificacion, fuente = f"solo reglas (sin LLM): {E.NOMBRES_MOTIVO[dec.motivo]}", "reglas"

        accion, motivo_regla = dec.accion, dec.motivo
        if dec.accion == "comprar" and propuesta is not None and propuesta != "comprar":
            accion, motivo_regla = "mantener", "veto_llm"
        accion_propuesta = propuesta or dec.accion

        ver = R.evaluar(accion, cu["efectivo"], cu["cantidad"], close_t, close_prev, self.cfg, activo,
                        monto_planeado=dec.plan.get("monto_usdt"), perdida_diaria=None if regla == "bh" else perdida)
        riesgo_ok, motivos = ver.permitida, list(ver.motivos)
        if not ver.permitida and accion == "comprar":
            motivo_regla = "bloqueo_riesgo"
        if accion_propuesta in ("comprar", "vender") and accion_propuesta != accion:
            riesgo_ok = False
            motivos.append(f"el LLM propuso {accion_propuesta} sin respaldo de las reglas; prevalece la regla")

        registro = {
            "version_bot": VERSION, "decidido_utc": ahora(),
            "vela": {k: (float(fila[k]) if k != "fecha" else fecha_vela) for k in ("fecha", "open", "high", "low", "close", "volume")},
            "modelo": self.modelo.version(), "pronostico": pron, "indicadores": pred["indicadores"],
            "estrategia": self.est.model_dump(), "riesgo": self.cfg.model_dump(),
            "cuenta_antes": {"efectivo": cu["efectivo"], "btc": cu["cantidad"], "patrimonio": patrimonio_t, "perdida_diaria": perdida,
                             "operacion_abierta": op, "dias_en_posicion": dias},
            "regla": {"accion": dec.accion, "motivo": dec.motivo, "descripcion": E.NOMBRES_MOTIVO[dec.motivo], "senal": dec.senal, "plan": dec.plan},
            "llm": None if not usar_llm or regla == "bh" else {
                **self.llm.info(), "traza": met.get("traza") or getattr(fallo_llm, "traza", None), "intentos": met.get("intentos"),
                "error": f"{type(fallo_llm).__name__}: {fallo_llm}" if fallo_llm else None},
            "riesgo_veredicto": {"permitida": riesgo_ok, "accion_final": ver.accion_final, "motivos": motivos, "estado": ver.estado},
        }

        operacion, orden = None, None
        with self.store.tx() as con:                                   # decisión, orden, operación y valoración: atómico
            if not self.store.marcar_vela(con, modo, self.simbolo, abre_ms):
                return {"estado": "duplicado", "fecha_vela": fecha_vela}
            if ver.permitida and ver.accion_final == "comprar":
                orden = cuenta.ejecutar(con, "comprar", px_ejec, abre_ms + MS_DIA, ver.monto_usdt)
                if orden["estado"] == "ejecutada":
                    stop, objetivo = (None, None) if regla == "bh" else E.niveles(orden["precio"], self.est, self.cfg.decimales_precio)
                    operacion = {"modo": modo, "simbolo": self.simbolo, "abre_ms_entrada": abre_ms + MS_DIA,
                                 "fecha_entrada": _fecha(pd.Timestamp(fila["fecha"]) + pd.Timedelta(days=1)),
                                 "precio_entrada": orden["precio"], "cantidad": orden["cantidad"], "monto_usdt": orden["monto_usdt"],
                                 "comision_entrada": orden["costo"], "stop": stop, "objetivo": objetivo}
                    self.store.abrir_operacion(con, **operacion, plan=self.store.a_json(dec.plan))
            elif ver.permitida and ver.accion_final == "vender":
                orden = cuenta.ejecutar(con, "vender", px_ejec, abre_ms + MS_DIA)
                if orden["estado"] == "ejecutada" and op:
                    operacion = self.store.cerrar_operacion(con, op, abre_ms + MS_DIA,
                                                            _fecha(pd.Timestamp(fila["fecha"]) + pd.Timedelta(days=1)), orden, motivo_regla)
            pat = cuenta.valorar(con, abre_ms, fecha_vela, px_val)
            self.store.kv_set_tx(con, f"v_decision_{modo}", {"abre_ms": abre_ms, "v": patrimonio_t})
            registro["ejecucion"] = {"orden": orden, "operacion": operacion, "precio_referencia": px_ejec}
            con.execute(
                "INSERT INTO decisiones(modo,simbolo,vela_abre_ms,fecha_vela,precio_ref,pronostico,senal_modelo,accion_propuesta,justificacion,"
                "accion_final,riesgo_ok,riesgo_motivos,latencia_llm_ms,fuente,creado_utc,motivo_regla,registro) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (modo, self.simbolo, abre_ms, fecha_vela, px_ejec, pron, int(dec.senal), accion_propuesta, justificacion,
                 ver.accion_final, int(riesgo_ok), "; ".join(motivos), met.get("latencia_ms"), fuente, ahora(), motivo_regla,
                 self.store.a_json(registro)))
        if orden and orden["estado"] == "rechazada":
            self.store.registrar_error("orden_rechazada", orden["motivo"], modo, {"vela": fecha_vela})
        return {"estado": "procesada", "modo": modo, "fecha_vela": fecha_vela, "pronostico": pron, "senal_modelo": dec.senal,
                "indicadores": pred["indicadores"], "accion_propuesta": accion_propuesta, "justificacion": justificacion,
                "accion_final": ver.accion_final, "motivo_regla": motivo_regla, "plan": dec.plan, "operacion": operacion,
                "riesgo_ok": riesgo_ok, "riesgo_motivos": motivos, "riesgo": ver.estado, "orden": orden, "patrimonio": pat,
                "latencia_llm_ms": met.get("latencia_ms"), "precio_ejecucion": px_ejec, "fuente_decision": fuente, "fallo_llm": fallo_llm}

    # ------------------------------------------------------------------ ciclo en vivo
    def ciclo_live(self, automatico: bool = False) -> dict:
        with self._lock:
            if self.estado != "ejecutando":
                self.store.registrar_error("bloqueado", f"Ciclo no ejecutado: el agente está '{self.estado}'. Nuevas órdenes bloqueadas.", "live")
                return {"estado": "bloqueado", "mensaje": f"El agente está '{self.estado}'; no se emiten nuevas decisiones."}
            try:
                ahora_ms = int(time.time() * 1000)
                crudas = self.mexc.velas_crudas(self.simbolo, "1d", 200)
                cerradas = validar_velas(crudas, self.simbolo, self.simbolo, "1d", ahora_ms, self.cfg.antiguedad_max_horas)
                self.revisar_salidas("live", cerradas)                         # 1) protección en velas ya cerradas
                ultima = int(cerradas["abre_ms"].iloc[-1])
                if automatico and self.store.vela_procesada("live", self.simbolo, ultima):
                    self.revisar_salidas("live", crudas)                       # revisión periódica: protege y no repite
                    return {"estado": "duplicado", "fecha_vela": _fecha(cerradas["fecha"].iloc[-1])}
                abierta = crudas[crudas["cierra_ms"] > ahora_ms]
                px = float(abierta["open"].iloc[0]) if len(abierta) else float(cerradas["close"].iloc[-1])
                res = self.procesar_vela("live", cerradas, px, px, usar_llm=True, activo=True)
                if res["estado"] == "procesada":
                    fallo = res.pop("fallo_llm", None)
                    self.store.kv_set("ultimo_ciclo_live", res)
                    self.ultimo_error = None
                    self.store.kv_set("ultimo_error", None)
                    # un solo mensaje por vela nueva (las revisiones duplicadas no avisan)
                    self._avisar(mensaje_decision(res, self.cuenta("live").estado(), self.simbolo, self.est.umbral_entrada))
                    self.revisar_salidas("live", crudas)                       # 2) protección en la vela en curso
                    if fallo:
                        return {**res, "aviso": self._fallo(fallo, "live")}
                return res
            except ERRORES_PAUSA as e:
                return {"estado": "error", "mensaje": self._fallo(e, "live")}

    def proteger(self) -> None:
        """En pausa: solo stop loss y take profit (reducen riesgo); nunca abre posiciones."""
        with self._lock:
            if not self.store.operacion_abierta("live"):
                return
            try:
                self.revisar_salidas("live", self.mexc.velas_crudas(self.simbolo, "1d", 60))
            except (MexcError, DatosInvalidosError) as e:
                self.store.registrar_error(type(e).__name__, f"No se pudo revisar el stop: {e}", "live")

    def _bucle(self):
        while not self._parar.is_set():
            try:
                if self.estado == "ejecutando":
                    self.ciclo_live(automatico=True)
                elif self.estado == "pausado":
                    self.proteger()
            except Exception as e:  # último recurso: nunca morir en silencio; se registra y se pausa
                self._fallo(e, "live")
            self._despertar.wait(self.cfg.intervalo_consulta_s)
            self._despertar.clear()

    def iniciar(self):
        with self._lock:
            self._parar.clear()
            cambia = self.estado != "ejecutando"
            self._set_estado("ejecutando")
            if cambia:      # antes de despertar el ciclo, para que este aviso llegue antes que la decisión
                self._avisar(f"▶️ Bot {self.simbolo} ENCENDIDO: revisará las velas diarias y te avisará cada decisión (simulación en papel).")
            if not self._hilo or not self._hilo.is_alive():
                self._hilo = threading.Thread(target=self._bucle, name="agente-live", daemon=True)
                self._hilo.start()
            self._despertar.set()

    def pausar(self):
        with self._lock:
            cambia = self.estado != "pausado"
            self._set_estado("pausado")
            if cambia:
                self._avisar(f"⏸ Bot {self.simbolo} PAUSADO: no abrirá posiciones; el stop loss y el take profit siguen activos.")

    def detener(self):
        """Bloquea todas las órdenes y conserva la posición (NO liquida)."""
        with self._lock:
            cambia = self.estado != "detenido"
            self._set_estado("detenido")
            if cambia:
                self._avisar(f"⏹ Bot {self.simbolo} APAGADO (detenido): no ejecutará ninguna orden. No se vendió nada.")

    def apagar(self):
        self._parar.set()
        self._despertar.set()

    def _liquidar_cuenta(self, modo: str, precio: float, abre_ms: int, fecha: str, motivo: str,
                         clave_valor: tuple[int, str] | None = None) -> dict:
        c = self.cuenta(modo)
        op = self.store.operacion_abierta(modo)
        with self.store.tx() as con:
            o = c.ejecutar(con, "liquidar", precio, abre_ms)
            if o["estado"] == "ejecutada" and op:
                self.store.cerrar_operacion(con, op, abre_ms, fecha, o, motivo)
            c.valorar(con, *(clave_valor or (abre_ms, fecha)), precio)
        return o

    def liquidar(self) -> dict:
        """Acción EXPLÍCITA del usuario: vende toda la posición Paper al último precio disponible."""
        with self._lock:
            if not self.cuenta("live").posicion_abierta():
                return {"estado": "sin_posicion", "mensaje": "No hay posición abierta que liquidar."}
            try:
                crudas = self.mexc.velas_crudas(self.simbolo, "1d", 5)
            except MexcError as e:
                return {"estado": "error", "mensaje": self._fallo(e, "live")}
            o = self._liquidar_cuenta("live", float(crudas["close"].iloc[-1]), int(crudas["abre_ms"].iloc[-1]),
                                      _fecha(crudas["fecha"].iloc[-1]), "liquidacion_manual")
            return {"estado": o["estado"], "orden": o}

    # ------------------------------------------------------------------ replay histórico (separado de la conexión actual)
    def replay(self, n: int = 20, con_llm: bool = True) -> dict:
        """Repite `n` decisiones diarias con datos históricos de MEXC. Se identifica como REPLAY y usa cuentas separadas."""
        with self._lock:
            self.replay_estado = {"estado": "ejecutando", "n": n, "hecho": 0, "inicio_utc": ahora()}
            self.store.kv_set("replay_estado", self.replay_estado)
            try:
                crudas = self.mexc.velas_crudas(self.simbolo, "1d", min(1000, max(300, n + 260)))
                cerradas = validar_velas(crudas, self.simbolo, self.simbolo, "1d", int(time.time() * 1000), self.cfg.antiguedad_max_horas)
                N = len(cerradas)
                if N < n + self.modelo.ventana + 60:
                    raise DatosInvalidosError(f"Velas insuficientes para el replay: {N}.")
                modos = {m: t for m, t in MODOS_REPLAY.items() if con_llm or t != "llm"}
                for modo in MODOS_REPLAY:
                    self.store.reiniciar_cuenta(modo, self.cfg.capital_inicial)
                    self.cuentas.pop(modo, None)
                for k, i in enumerate(range(N - 1 - n, N - 1)):
                    ventana = cerradas.iloc[: i + 1].tail(260).reset_index(drop=True)
                    siguiente = cerradas.iloc[i + 1: i + 2]
                    px_ej, px_val = float(cerradas["open"].iloc[i + 1]), float(cerradas["close"].iloc[i + 1])
                    for modo, tipo in modos.items():
                        self.procesar_vela(modo, ventana, px_ej, px_val, usar_llm=(tipo == "llm"), activo=True,
                                           regla="bh" if tipo == "bh" else "modelo")
                        if self.revisar_salidas(modo, siguiente):             # stop/objetivo durante la vela t+1
                            with self.store.tx() as con:
                                self.cuenta(modo).valorar(con, int(ventana["abre_ms"].iloc[-1]), _fecha(ventana["fecha"].iloc[-1]), px_val)
                    self.replay_estado = {**self.replay_estado, "hecho": k + 1}
                    self.store.kv_set("replay_estado", self.replay_estado)
                # liquidación final (mismo tratamiento para las tres estrategias)
                abre_f, fecha_f, px_f = int(cerradas["abre_ms"].iloc[-1]), _fecha(cerradas["fecha"].iloc[-1]), float(cerradas["close"].iloc[-1])
                for modo in modos:
                    if self.cuenta(modo).posicion_abierta():
                        self._liquidar_cuenta(modo, px_f, abre_f, fecha_f, "fin_periodo",
                                              clave_valor=(abre_f - MS_DIA, _fecha(cerradas["fecha"].iloc[-2])))
                self.replay_estado = {"estado": "terminado", "n": n, "hecho": n, "fin_utc": ahora(),
                                      "desde": _fecha(cerradas["fecha"].iloc[N - 1 - n]), "hasta": _fecha(cerradas["fecha"].iloc[N - 2]),
                                      "metricas": self.comparacion_replay()}
            except (AgenteError, Exception) as e:   # se informa y se registra; el replay no toca la cuenta live
                self.replay_estado = {"estado": "error", "mensaje": f"{type(e).__name__}: {e}"}
                self.store.registrar_error(type(e).__name__, str(e), "replay")
            self.store.kv_set("replay_estado", self.replay_estado)
            return self.replay_estado

    def metricas_modo(self, modo: str) -> dict:
        pat = self.store.patrimonio(modo, 5000)
        cu = self.store.cuenta(modo)
        if not pat or not cu:
            return {"modo": modo, "ciclos": 0}
        eq = np.array([p["patrimonio"] for p in pat], dtype=float)
        cap = cu["capital_inicial"]
        serie = np.r_[cap, eq]
        mdd = float(((serie - np.maximum.accumulate(serie)) / np.maximum.accumulate(serie)).min())
        cerradas = [o for o in self.store.operaciones(modo, 5000) if o["abre_ms_salida"] is not None]
        pnl = np.array([o["pnl_usdt"] for o in cerradas], dtype=float)
        salidas: dict[str, int] = {}
        for o in cerradas:
            salidas[o["motivo_salida"]] = salidas.get(o["motivo_salida"], 0) + 1
        dec = self.store.decisiones(modo, 5000)
        lat = [d["latencia_llm_ms"] for d in dec if d["latencia_llm_ms"]]
        ordenes = self.store.ordenes(modo, 5000)
        rech = sum(1 for d in dec if not d["riesgo_ok"]) + sum(1 for o in ordenes if o["estado"] == "rechazada")
        perdidas = -pnl[pnl <= 0].sum() if len(pnl) else 0.0
        return {"modo": modo, "ciclos": len(dec), "patrimonio_final": float(eq[-1]), "rendimiento_neto": float(eq[-1] / cap - 1),
                "max_drawdown": mdd, "operaciones_cerradas": len(pnl), "win_rate": (float(np.mean(pnl > 0)) if len(pnl) else None),
                "profit_factor": (float(pnl[pnl > 0].sum() / perdidas) if perdidas > 0 else None), "salidas": salidas,
                "vetos_llm": sum(1 for d in dec if d["motivo_regla"] == "veto_llm"),
                "ordenes_ejecutadas": sum(1 for o in ordenes if o["estado"] == "ejecutada"), "costos_totales": float(cu["costos_acum"]),
                "latencia_media_ms": (float(np.mean(lat)) if lat else None), "acciones_rechazadas": int(rech)}

    def comparacion_replay(self) -> dict:
        return {m: self.metricas_modo(m) for m in MODOS_REPLAY}

    # ------------------------------------------------------------------ estado para la UI
    def estado_publico(self) -> dict:
        cu = self.cuenta("live").estado()
        ult = self.store.kv_get("ultimo_ciclo_live")
        pat = self.store.patrimonio("live", 1)
        px = pat[-1]["precio_valoracion"] if pat else None
        patrimonio = (cu["efectivo"] + cu["cantidad"] * px) if px else cu["efectivo"]
        return {
            "activo": self.simbolo, "fuente_datos": "MEXC (datos públicos, sin clave de trading)", "modo": "paper (dinero virtual)",
            "version": VERSION, "estado_agente": self.estado, "ordenes_reales": "deshabilitadas",
            "modelo": self.modelo.version(), "llm": {**self.llm.info(), "disponible": self.llm.disponible()},
            "ultimo_ciclo": ult, "ultimo_error": self.ultimo_error,
            "cuenta": {"efectivo": cu["efectivo"], "btc": cu["cantidad"], "capital_inicial": cu["capital_inicial"], "costos_acum": cu["costos_acum"],
                       "patrimonio": patrimonio, "rendimiento": patrimonio / cu["capital_inicial"] - 1, "precio_valoracion": px},
            "estrategia": self.est.model_dump(), "operacion_abierta": self.store.operacion_abierta("live"),
            "riesgo_config": self.cfg.model_dump(),
            "ciclos_live": self.store.contar("decisiones", "live"),
            "avisos_telegram": self.avisos.activo,
            "replay": self.replay_estado,
        }
