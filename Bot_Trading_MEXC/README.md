# Bot de trading MEXC (BTC/USDT)

**Versión del proyecto: `0.1.0`** · Estado: funcionando en modo simulación (Paper).

Bot que consulta velas diarias de **MEXC**, calcula un pronóstico con un modelo de Deep Learning, le pide a un **LLM local** una propuesta (`comprar` / `mantener` / `vender`),
la pasa por **controles de riesgo deterministas** y la ejecuta en un **simulador con dinero virtual**. Todo queda registrado y se ve en una interfaz web.

![Panel del bot](docs/captura_panel.jpg)

## Principios de seguridad (indispensables)
- **El LLM es solo local:** únicamente se consume un modelo de [Ollama](https://ollama.com) en `127.0.0.1`. Cualquier otro host hace que el bot **no arranque**.
- **A la IA no se le pasan APIs, claves ni credenciales.** Una guardia revisa todo texto que saldría hacia el modelo y bloquea claves, cabeceras, palabras de credenciales y URLs de APIs. Detalle y pruebas en [`docs/SEGURIDAD.md`](docs/SEGURIDAD.md).
- **Las claves viven solo en el servidor** (`.env`, fuera del repositorio). No hay secretos en la interfaz ni en el código.
- **MEXC v0.1:** solo **datos públicos** (no requiere claves) y simulación en papel. **Las órdenes reales están deshabilitadas**; no existe código que las envíe.

## Tecnologías
| Capa | Tecnología |
|---|---|
| Interfaz | **TypeScript + Vite + Vue 3** |
| Backend | Python 3.12, FastAPI, Uvicorn, Pydantic, SQLite |
| Modelo predictivo | PyTorch (MLP entrenado en Google Colab con GPU NVIDIA T4), scikit-learn, pandas, NumPy |
| LLM local | Ollama con `qwen2.5:7b` (Q4_K_M) |
| Integración de mercado | MEXC, API pública (`/api/v3/klines`) |
| Avisos (opcional) | Telegram Bot API |
| Pruebas | pytest (62 pruebas) |

## Cómo funciona un ciclo
1. Consulta velas **cerradas** de MEXC y las valida (activo, frecuencia, orden, antigüedad). Nunca usa una vela abierta.
2. Calcula las variables con la misma definición del entrenamiento y obtiene el **pronóstico** (rendimiento estimado del siguiente día).
3. Pide al **LLM local** una propuesta en JSON, con herramientas locales de **solo lectura**.
4. Valida la respuesta (tipos, acción, símbolo, fecha) y aplica **controles de riesgo** (exposición máxima, pérdida diaria, sin apalancamiento ni cortos). El LLM no puede saltárselos.
5. Ejecuta en **Paper** (capital inicial 50,000 USDT, costo 0.0 %, deslizamiento supuesto de 5 pb), guarda todo en SQLite (idempotente por vela) y espera la siguiente vela.

La interfaz permite **Iniciar / Pausar / Detener**, ejecutar un ciclo al momento, liquidar la posición (acción explícita: *Detener* no liquida) y lanzar un **replay histórico** separado de la conexión actual.

## Ejecutar (Windows)
Requisitos: Python 3.12, Node.js, [Ollama](https://ollama.com) y el modelo (`ollama pull qwen2.5:7b`).

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\pip install torch --index-url https://download.pytorch.org/whl/cpu
.\scripts\iniciar.ps1          # crea .env (claves aleatorias), levanta Ollama, el backend y la interfaz
```
- Interfaz: <http://127.0.0.1:5173> — la clave de acceso es `APP_API_KEY` de tu `.env`.
- API documentada: <http://127.0.0.1:8000/docs> (todas las rutas exigen la cabecera `X-API-Key`).

A mano: `uvicorn backend.app.main:app --port 8000` y, en `frontend/`, `npm install && npm run dev`.

## Avisos por Telegram (opcional)
El bot manda **un mensaje por cada decisión diaria** (qué hizo con el dinero virtual, pronóstico, patrimonio y motivo) y otro si se pausa por un error.
También avisa cuando se **abre** o se **cierra** el programa y al pulsar **Iniciar**, **Pausar** o **Detener**. El aviso de cierre cubre cerrar la ventana o `Ctrl+C`; no puede enviarse si se apaga de golpe o se suspende el equipo, o si se pierde la conexión.
1. En Telegram, abre `@BotFather`, envía `/newbot` y copia el token.
2. Pega el token en tu `.env`: `TELEGRAM_BOT_TOKEN=...`
3. Abre tu bot nuevo y envíale `hola`.
4. Ejecuta `.\.venv\Scripts\python.exe scripts\configurar_telegram.py` (guarda tu chat y manda un mensaje de prueba).
5. Reinicia el bot.

El equipo debe estar encendido y el bot iniciado. El texto del aviso viaja a los servidores de Telegram; el token no sale del servidor ni llega al LLM. Si el envío falla, el bot sigue operando y registra el evento.

## Pruebas
```powershell
python -m pytest -q
```
Cubren riesgo, simulador, datos, LLM, idempotencia, reinicio sin duplicar operaciones, autenticación, avisos y la seguridad del LLM (62 pruebas).

## Resultados del replay (20 ciclos diarios, MEXC, 2026-11-01 → 2026-11-20)
| Estrategia | Rend. neto | Máx. drawdown | Operaciones | Latencia LLM |
|---|---|---|---|---|
| Agente con LLM (`qwen2.5:7b`) | 0.00 % | 0.00 % | 0 | 3.8 s |
| Modelo sin LLM | 0.00 % | 0.00 % | 0 | — |
| Comprar y mantener | −22.07 % | −25.46 % | 1 | — |

El modelo no emitió señal de compra en el periodo (su pronóstico máximo fue +0.07 %, lejos del umbral de 0.30 %), así que el bot se quedó en efectivo y evitó la caída; esto **no demuestra que el bot sea rentable**
(en la práctica del curso, ningún modelo superó al pronóstico cero). Se identifica como *replay* y no se mezcla con la conexión actual. Datos en [`docs/comparacion_replay.csv`](docs/comparacion_replay.csv).

## Estructura
```
backend/app/      API, cliente MEXC, LLM (Ollama), riesgo, Paper, SQLite, agente, seguridad
backend/modelo_aprobado/   modelo + escalador + contrato de variables (entrenado en T4)
backend/tests/    pruebas automáticas
frontend/         interfaz Vue + TypeScript + Vite
config/riesgo.json   límites de riesgo (el LLM no puede modificarlos)
docs/             seguridad, captura y resultados del replay
scripts/          crear .env, iniciar todo, replay
```

## Pendiente / siguientes versiones
- Integración opcional con **Polymarket** (no incluida en v0.1).
- Evaluación con más periodos y activos antes de considerar operaciones reales.

> Proyecto académico. No es asesoría financiera.
