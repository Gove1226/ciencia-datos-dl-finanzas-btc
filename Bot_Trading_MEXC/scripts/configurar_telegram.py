"""Configura y prueba los avisos por Telegram. Nunca muestra el token.

Antes: 1) crea tu bot con @BotFather, 2) pon el token en .env (TELEGRAM_BOT_TOKEN=...), 3) envía «hola» a tu bot.
Uso:  .\\.venv\\Scripts\\python.exe scripts\\configurar_telegram.py
"""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.stdout.reconfigure(encoding="utf-8")

import requests  # noqa: E402

from backend.app.avisos import NotificadorTelegram  # noqa: E402
from backend.app.config import cargar_ajustes  # noqa: E402

ENV = RAIZ / ".env"


def guardar_en_env(clave: str, valor: str) -> None:
    lineas = ENV.read_text(encoding="utf-8-sig").splitlines()
    nuevas = [f"{clave}={valor}" if l.startswith(clave + "=") else l for l in lineas]
    if not any(l.startswith(clave + "=") for l in lineas):
        nuevas.append(f"{clave}={valor}")
    ENV.write_text("\n".join(nuevas) + "\n", encoding="utf-8")


def buscar_chats(token: str) -> dict:
    try:
        r = requests.get(f"{NotificadorTelegram.URL}/bot{token}/getUpdates", timeout=15)
    except requests.RequestException as e:
        sys.exit(f"Sin conexión con Telegram ({type(e).__name__}).")
    if r.status_code != 200:
        sys.exit(f"Telegram respondió HTTP {r.status_code}. Revisa que TELEGRAM_BOT_TOKEN esté completo y correcto en .env.")
    chats = {}
    for u in r.json().get("result", []):
        chat = (u.get("message") or {}).get("chat")
        if chat:
            chats[str(chat["id"])] = chat.get("first_name") or chat.get("title") or "sin nombre"
    return chats


def main() -> None:
    if not ENV.exists():
        sys.exit("No existe .env. Ejecuta primero scripts\\crear_env.py")
    aj = cargar_ajustes()
    if not aj.telegram_bot_token:
        sys.exit("Falta TELEGRAM_BOT_TOKEN en .env.\n"
                 "1) En Telegram abre @BotFather y envía /newbot.\n"
                 "2) Copia el token que te da y pégalo en .env después de TELEGRAM_BOT_TOKEN=\n"
                 "3) Abre tu bot nuevo, envíale «hola» y vuelve a ejecutar este script.")
    chat_id = aj.telegram_chat_id
    if not chat_id:
        chats = buscar_chats(aj.telegram_bot_token)
        if not chats:
            sys.exit("Tu bot aún no tiene mensajes. Ábrelo en Telegram, envíale «hola» y vuelve a ejecutar este script.")
        if len(chats) > 1:
            sys.exit("Hay varios chats; pon en .env el tuyo como TELEGRAM_CHAT_ID=\n" + "\n".join(f"  {k}  ({v})" for k, v in chats.items()))
        chat_id, nombre = next(iter(chats.items()))
        guardar_en_env("TELEGRAM_CHAT_ID", chat_id)
        print(f"Chat encontrado ({nombre}) y guardado en .env")
    motivo = NotificadorTelegram(aj.telegram_bot_token, chat_id).enviar(
        "✅ Avisos del bot BTCUSDT configurados. Recibirás un mensaje con cada decisión diaria (simulación en papel).")
    if motivo:
        sys.exit("No se pudo enviar el mensaje de prueba: " + motivo)
    print("Mensaje de prueba enviado. Reinicia el bot para activar los avisos.")


if __name__ == "__main__":
    main()
