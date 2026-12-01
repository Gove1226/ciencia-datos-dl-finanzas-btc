"""Avisos por Telegram: un mensaje por decisión nueva, claro, sin filtrar el token y sin afectar la operación."""
from __future__ import annotations

import time

import pytest
import requests

from backend.app.avisos import NotificadorTelegram
from backend.app.config import Ajustes
from backend.app.errores import MexcError
from backend.app.estrategia import Estrategia
from backend.app.seguridad import GuardiaSecretos, SecretoEnPromptError

TOKEN = "123456789:AAtoken-de-prueba-secreto"


class _Sesion:
    def __init__(self, codigo=200, error=None):
        self.codigo, self.error, self.enviados = codigo, error, []

    def post(self, url, json=None, timeout=None):
        if self.error:
            raise self.error
        self.enviados.append((url, json))
        return type("R", (), {"status_code": self.codigo})()


def _ciclo(ag, ahora_ms):
    original = time.time
    time.time = lambda: ahora_ms / 1000
    try:
        return ag.ciclo_live()
    finally:
        time.time = original


def _preparar(armar, accion="mantener", **kw):
    ag, mexc, llm, store = armar(accion=accion)
    ses = _Sesion(**kw)
    ag.avisos = NotificadorTelegram(TOKEN, "999", sesion=ses)
    ag._set_estado("ejecutando")
    return ag, mexc, store, ses


def test_sin_configurar_no_envia():
    ses = _Sesion()
    assert NotificadorTelegram("", "999", sesion=ses).enviar("hola") is None
    assert NotificadorTelegram(TOKEN, "", sesion=ses).enviar("hola") is None
    assert ses.enviados == []


def test_un_mensaje_por_vela_nueva(armar, ahora_ms):
    ag, _, _, ses = _preparar(armar)
    _ciclo(ag, ahora_ms)
    assert _ciclo(ag, ahora_ms)["estado"] == "duplicado"
    assert len(ses.enviados) == 1                                     # la revisión repetida no avisa
    texto = ses.enviados[0][1]["text"]
    assert "MANTENER" in texto and "sigues en efectivo" in texto and "papel" in texto and ses.enviados[0][1]["chat_id"] == "999"


def test_el_mensaje_dice_cuando_compra(armar, ahora_ms):
    ag, _, _, ses = _preparar(armar, accion="comprar")
    ag.est = Estrategia(umbral_entrada=-1, umbral_invalidacion=-1)      # fuerza una señal de entrada
    _ciclo(ag, ahora_ms)
    texto = ses.enviados[0][1]["text"]
    assert "COMPRÓ" in texto and "stop" in texto and "objetivo" in texto


def test_avisa_si_se_pausa_por_error(armar, ahora_ms):
    ag, mexc, _, ses = _preparar(armar)
    mexc.fallo = MexcError("sin respuesta tras 4 intentos")
    _ciclo(ag, ahora_ms)
    assert ag.estado == "pausado" and "se pausó" in ses.enviados[0][1]["text"]


@pytest.mark.parametrize("kw", [{"error": requests.ConnectionError(f"https://api.telegram.org/bot{TOKEN}/sendMessage falló")}, {"codigo": 401}])
def test_fallo_del_aviso_no_detiene_el_bot_ni_filtra_el_token(armar, ahora_ms, kw):
    ag, _, store, _ = _preparar(armar, **kw)
    assert _ciclo(ag, ahora_ms)["estado"] == "procesada" and ag.estado == "ejecutando"
    fallos = [e for e in store.errores() if e["tipo"] == "aviso_fallido"]
    assert len(fallos) == 1 and TOKEN not in str(store.errores())


def test_avisa_al_encender_pausar_y_detener_sin_repetir(armar):
    ag, _, _, ses = _preparar(armar)
    ag._set_estado("detenido")
    ag._hilo = type("HiloFalso", (), {"is_alive": lambda self: True})()   # sin ciclo real en segundo plano
    ag.iniciar(); ag.iniciar()
    ag.pausar(); ag.pausar()
    ag.detener(); ag.detener()
    textos = [e[1]["text"] for e in ses.enviados]
    assert len(textos) == 3
    assert "ENCENDIDO" in textos[0] and "PAUSADO" in textos[1] and "APAGADO" in textos[2]


def test_avisa_al_abrir_y_cerrar_el_programa_una_sola_vez(armar):
    ag, _, _, ses = _preparar(armar)
    ag.programa_iniciado()
    ag.programa_cerrado(); ag.programa_cerrado()                          # ventana y apagado normal: un solo aviso
    textos = [e[1]["text"] for e in ses.enviados]
    assert len(textos) == 2 and "abierto" in textos[0] and "cerrado" in textos[1]


def test_el_arranque_del_servidor_envia_los_avisos(armar):
    from fastapi.testclient import TestClient
    from backend.app.main import crear_app
    ag, _, _, ses = _preparar(armar)
    with TestClient(crear_app(Ajustes(app_api_key="k"), ag)):
        pass
    textos = [e[1]["text"] for e in ses.enviados]
    assert "abierto" in textos[0] and "cerrado" in textos[-1]


def test_el_replay_no_envia_mensajes(armar, velas):
    ag, _, _, ses = _preparar(armar)
    ag.procesar_vela("replay_modelo", velas, 100.0, 100.0, usar_llm=False)
    assert ses.enviados == []


def test_el_token_nunca_llega_al_llm_ni_al_estado(armar):
    aj = Ajustes(telegram_bot_token=TOKEN)
    with pytest.raises(SecretoEnPromptError):
        GuardiaSecretos(aj.secretos()).revisar(f"dato {TOKEN}")
    ag, *_ = armar()
    ag.avisos = NotificadorTelegram(TOKEN, "999")
    estado = ag.estado_publico()
    assert estado["avisos_telegram"] is True and TOKEN not in str(estado)
