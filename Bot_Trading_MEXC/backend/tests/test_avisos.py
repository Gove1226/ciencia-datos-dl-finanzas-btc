"""Avisos por Telegram: un mensaje por decisión nueva, claro, sin filtrar el token y sin afectar la operación."""
from __future__ import annotations

import time

import pytest
import requests

from backend.app.avisos import NotificadorTelegram
from backend.app.config import Ajustes
from backend.app.errores import MexcError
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
    _ciclo(ag, ahora_ms)
    assert "COMPRÓ" in ses.enviados[0][1]["text"]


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
