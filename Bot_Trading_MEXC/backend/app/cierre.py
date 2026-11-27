"""En Windows, cerrar la ventana del programa lo termina sin pasar por el apagado normal del servidor.

Este módulo registra un manejador de consola para alcanzar a avisar (Windows concede unos segundos).
No cubre un corte de energía, la suspensión del equipo ni terminar el proceso desde el Administrador de tareas.
"""
from __future__ import annotations

import logging
import sys

EVENTOS_CIERRE = (2, 5, 6)      # CTRL_CLOSE (cerrar ventana), CTRL_LOGOFF, CTRL_SHUTDOWN
_manejadores = []               # se conservan referencias para que Python no los libere


def al_cerrar_ventana(funcion) -> bool:
    """Llama a `funcion()` cuando se cierra la ventana de consola. Devuelve False si no aplica."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    tipo = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)

    def manejador(evento):
        if evento in EVENTOS_CIERRE:
            try:
                funcion()
            except Exception:           # el cierre sigue; el fallo queda en el registro
                logging.getLogger(__name__).exception("No se pudo avisar del cierre")
        return False                    # deja que Windows continúe con el cierre normal

    h = tipo(manejador)
    _manejadores.append(h)
    return bool(ctypes.windll.kernel32.SetConsoleCtrlHandler(h, True))
