# Seguridad: qué ve (y qué no ve) el LLM

Regla indispensable: **a la IA no se le pasan APIs, claves ni credenciales** y el bot **solo opera en simulación**.

## Qué recibe el LLM
Solo datos de mercado ya procesados, como JSON:
- símbolo y fecha de la vela, precio de cierre;
- pronóstico del modelo y su umbral;
- indicadores (SMA20, distancia a la SMA, volatilidad, RSI);
- efectivo, posición y estado de riesgo.

Además puede llamar a tres herramientas **locales de solo lectura** (`consultar_indicadores`, `consultar_posicion`, `consultar_riesgo`).
No tiene herramientas de red, no ve variables de entorno y no puede cambiar la configuración de riesgo.

## Qué NO recibe (y cómo se garantiza)
| Riesgo | Barrera | Dónde |
|---|---|---|
| Usar un LLM en la nube | La URL del LLM debe ser loopback (`127.0.0.1`, `localhost`, `::1`); si no, el bot **no arranca** | `backend/app/seguridad.py` · `validar_url_local` |
| Que el valor de una clave llegue al prompt | `GuardiaSecretos` bloquea cualquier texto que contenga el valor de `APP_API_KEY`, `LLM_API_KEY`, `MEXC_API_KEY`, `MEXC_SECRET_KEY` o `TELEGRAM_BOT_TOKEN` | `GuardiaSecretos.revisar` |
| Que se mencionen credenciales o APIs | La guardia también bloquea `api_key`, `secret`, `Authorization`, `Bearer`, `password`, `.env`, `api.mexc.com` y cualquier URL `http(s)://` | `GuardiaSecretos.revisar` |
| Saltarse la guardia | Se aplica dentro de `OllamaClient._post`, el único punto por el que sale texto hacia el modelo | `backend/app/llm.py` |
| Claves en el frontend | La interfaz pide la clave al entrar y la guarda solo en `sessionStorage`; no hay secretos en el código ni en el bundle | `frontend/src/api.ts` |
| Claves en el repositorio | `.env` está en `.gitignore`; se entrega `.env.example` sin valores | `.gitignore` |
| Órdenes reales: código | No existe código que envíe órdenes; el cliente de MEXC solo hace `GET` | `backend/app/mexc.py` |
| Órdenes reales: **rechazo explícito** de la conexión | Solo se admite `https://api.mexc.com` (se rechazan futuros, otros hosts y `http`) y las rutas `/api/v3/time`, `/api/v3/klines` y `/api/v3/exchangeInfo`; cualquier otra ruta lanza un error antes de enviar nada | `MexcClient` |
| Órdenes reales: **rechazo explícito** de la configuración | Si hay `MEXC_API_KEY` o `MEXC_SECRET_KEY`, o `MODO_OPERACION` distinto de `paper`, el bot **no arranca** | `validar_solo_simulacion` |
| Que el LLM opere por su cuenta | Las reglas deciden; el LLM solo puede vetar una entrada. Una acción sin respaldo se rechaza y queda registrada | `backend/app/agente.py` |
| Token de Telegram (avisos opcionales) | Vive solo en `.env`; está en la lista de secretos que la guardia bloquea hacia el LLM; no aparece en la interfaz ni en los registros de error | `backend/app/avisos.py` |

Si la guardia bloquea una llamada, el bot **pausa** nuevas decisiones, registra el evento y lo muestra en la interfaz.

## Pruebas
`backend/tests/test_seguridad.py` comprueba, entre otras cosas:
- que los hosts que no son locales se rechazan;
- que 9 formas de colar credenciales, claves, URLs o cabeceras se bloquean sin enviar nada al modelo;
- que un **ciclo completo del agente** (con un espía sobre lo que recibe el LLM) no incluye ninguna clave configurada.
