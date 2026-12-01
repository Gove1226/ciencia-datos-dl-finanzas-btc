# Bot de trading MEXC (BTC/USDT) con inteligencia artificial

**Versión del proyecto: `0.2.0`** · Opera **exclusivamente en simulación** (dinero virtual).
Proyecto de **Ciencia de Datos** (Prof. Rubén Miguel Rodríguez Rangel) · Equipo: Alexander Góngora Venegas y Diego Muñoz Gonzalez.

Consulta velas diarias de **MEXC**, pronostica el rendimiento del siguiente día con un modelo de Deep Learning, aplica **reglas de operación** con stop loss y take profit,
pide a un **LLM local** que confirme o vete la entrada, pasa por **controles de riesgo** y ejecuta en un simulador. Cada decisión queda registrada y se puede reconstruir desde la interfaz.

## Pantallas de la aplicación
Capturas del bot en funcionamiento (30 de noviembre de 2026).

**Panel principal:** última decisión, estrategia, operación abierta, indicadores, riesgo y patrimonio.
![Panel del bot](docs/capturas/2_panel.jpg)

**Operaciones y replay:** cada entrada con su stop, objetivo, salida y resultado neto; comparación con y sin LLM y contra comprar y mantener.
![Operaciones y replay](docs/capturas/3_operaciones_y_replay.jpg)

**Detalle de una decisión:** datos, modelo, reglas, conversación con el LLM, riesgo y ejecución.
![Detalle de una decisión](docs/capturas/4_detalle_decision.jpg)

**Acceso con clave:**
![Pantalla de acceso](docs/capturas/1_acceso.jpg)

**Avisos en el teléfono (Telegram):** programa abierto, bot encendido y la decisión de la vela del 2026-11-30 con su regla, pronóstico y patrimonio.

<img src="docs/capturas/5_telegram.webp" alt="Avisos del bot por Telegram" width="360">

## Reglas de operación (resumen)
| Elemento | Regla |
|---|---|
| Dirección | **Solo largo** (sin cortos ni apalancamiento; [justificación](docs/ESTRATEGIA.md)) |
| Entrada | Pronóstico > **0.10 %** al cierre de t → se ejecuta en la apertura de t+1. El LLM puede **vetarla**, nunca crearla |
| Tamaño | Definido antes de operar: arriesga **1 %** del patrimonio hasta el stop (≈ 33 % invertido), tope 95 % |
| Stop loss / Take profit | **3 %** / **6 %** desde el precio de entrada |
| Invalidación / tiempo | Sale si el pronóstico es ≤ 0 % o tras **5** velas |
| Riesgo | Pérdida diaria máxima 5 % (bloquea entradas; las salidas siempre se permiten) |
| Costos | Comisión 0.05 % por operación y deslizamiento 5 pb, en compra y venta |

El bot y el backtest usan **el mismo código de reglas** (`backend/app/estrategia.py`); una prueba compara operación por operación.

## Resultados (con comisiones y deslizamiento)
Parámetros elegidos **solo con validación (VA)**. Detalle, drawdown, consistencia por trimestre y sensibilidad a costos en [`docs/ESTRATEGIA.md`](docs/ESTRATEGIA.md).

| Periodo | Estrategia | Máx. caída | Operaciones | Comprar y mantener (95 %) |
|---|---|---|---|---|
| VA (selección) | +0.88 % | −2.65 % | 14 | −21.10 % |
| TE (contaminado*) | +0.08 % | −2.92 % | 19 | +1.11 % |
| Periodo nuevo, 27 días | 0.00 % | 0.00 % | 0 | −20.93 % |

![Patrimonio del backtest](docs/backtest/patrimonio.png)

### Modelo frente a referencias, después de costos
Rendimiento neto con las mismas comisiones y deslizamiento. «Parámetros propios» = umbral, stop, objetivo y duración elegidos en VA para la regresión lineal con el mismo criterio.

| Pronóstico usado | VA (selección) | TE (contaminado*) | Periodo nuevo, 27 días |
|---|---|---|---|
| **Modelo del bot (MLP)** | **+0.88 %** | **+0.08 %** | **0.00 %** (sin operar) |
| Regresión lineal, mismas reglas | −14.35 % | −11.78 % | −7.13 % |
| Regresión lineal, parámetros propios | −5.89 % | +0.21 % | −2.76 % |
| Pronóstico cero (efectivo) | 0.00 % | 0.00 % | 0.00 % |

El modelo supera a la regresión lineal en VA y en el periodo nuevo; en TE queda **por debajo** de la variante con parámetros propios (+0.08 % contra +0.21 %).
Frente a quedarse en efectivo la ventaja es mínima y en el periodo nuevo no la hay. Detalle en [`docs/ESTRATEGIA.md`](docs/ESTRATEGIA.md).

**Replay en la aplicación** (120 días, 2026-08-02 → 2026-11-29, con el LLM local): estrategia **−0.85 %** (caída máxima −1.55 %, 4 operaciones: 3 por invalidación y 1 por stop loss),
comprar y mantener **−6.09 %** (caída −30.75 %). El LLM no vetó ninguna entrada, así que el resultado con y sin LLM fue igual (latencia media 2.8 s). [`docs/comparacion_replay.csv`](docs/comparacion_replay.csv)

**Lectura honesta:** la estrategia limita mucho las caídas porque está poco expuesta, pero su rendimiento es apenas distinto de cero y **no demuestra rentabilidad consistente**.
El modelo casi iguala al pronóstico cero. \*TE ya se había consultado antes de definir estas reglas, por lo que no es una evaluación intacta.

## Dónde se cumple cada criterio de evaluación
| Criterio | Evidencia |
|---|---|
| Interfaz, servidor y seguridad | Vue + TypeScript + Vite ↔ FastAPI ↔ MEXC (datos) y simulador. Claves solo en el servidor; **rechazo explícito** de conexiones y claves de operación real; manejo de errores con pausa y registro. [`docs/SEGURIDAD.md`](docs/SEGURIDAD.md) |
| Estrategia y control de riesgo | Stop, objetivo y tamaño antes de operar; comisiones y deslizamiento; límites justificados; análisis de rentabilidad, caídas y consistencia. [`docs/ESTRATEGIA.md`](docs/ESTRATEGIA.md) |
| Modelo y predicciones | Partición temporal sin información futura, comparación con pronóstico cero y regresión lineal en error y en rendimiento después de costos, periodo nuevo y limitaciones. [`entrenamiento/`](entrenamiento/), `docs/backtest/modelo_vs_referencias.csv` y `docs/backtest/estrategia_vs_referencias.csv` |
| IA en las decisiones | LLM local que confirma o veta y explica; respuestas inválidas rechazadas; **registro completo** por decisión (botón «Ver detalle»); las salidas no dependen del LLM |
| Reglas de entrada y salida | Entrada, dirección, salidas e invalidación iguales en bot y backtest; auditoría de cumplimiento (`docs/backtest/cumplimiento.csv`) |

## Tecnologías
| Capa | Tecnología |
|---|---|
| Interfaz | **TypeScript + Vite + Vue 3** |
| Backend | Python 3.12, FastAPI, Uvicorn, Pydantic, SQLite |
| Modelo predictivo | PyTorch (MLP entrenado en Google Colab con GPU NVIDIA T4), scikit-learn, pandas, NumPy |
| LLM local | Ollama con `qwen2.5:7b` (Q4_K_M) |
| Integración de mercado | MEXC, API pública al contado (`/api/v3/klines`) |
| Avisos (opcional) | Telegram Bot API |
| Análisis y pruebas | Matplotlib, pytest (93 pruebas) |

## Principios de seguridad
- **El LLM es solo local** (Ollama en `127.0.0.1`); cualquier otro host hace que el bot no arranque.
- **A la IA no se le pasan APIs, claves ni credenciales**: una guardia revisa todo lo que saldría hacia el modelo.
- **Solo simulación:** el cliente de MEXC admite únicamente `https://api.mexc.com` y tres rutas públicas; el bot **se niega a arrancar** si hay claves de MEXC o un modo distinto de `paper`.
- Claves en `.env` (fuera del repositorio); ninguna en la interfaz ni en el código.

## Arquitectura y flujo de decisión
Capas del sistema (interfaz, API, agente y simulador), los servicios que usa y el ciclo que se repite con cada vela diaria cerrada:

![Arquitectura y flujo de decisión](docs/arquitectura_sistema.png)

### Modelo de pronóstico (red neuronal MLP)
Recibe los **20 últimos días** con 3 variables por día (rendimiento, distancia a la SMA de 20 y volatilidad de 20): **60 entradas**. Tiene dos capas ocultas de **32 neuronas** con activación **ReLU** y dropout de 0.1,
y una neurona de salida **lineal** que entrega el rendimiento estimado del día siguiente. Son 3,041 parámetros, entrenados con pérdida MSE y optimizador Adam en Google Colab con GPU T4 (configuración en `backend/modelo_aprobado/`).

![Red neuronal MLP](docs/red_neuronal_mlp.png)

## Cómo funciona un ciclo
1. Aplica stop loss y take profit a la posición abierta con las velas disponibles.
2. Consulta velas **cerradas** de MEXC y las valida (activo, frecuencia, orden, antigüedad).
3. Calcula las variables igual que en el entrenamiento y obtiene el **pronóstico**.
4. Las **reglas** deciden (entrar, salir o mantener) y fijan tamaño, stop y objetivo.
5. El **LLM local** confirma o veta la entrada y explica, con herramientas de solo lectura.
6. El **control de riesgo** autoriza; se ejecuta en Paper y se guarda todo (idempotente por vela).

**Detener** bloquea todas las órdenes y no vende. **Pausar** no abre posiciones, pero mantiene activos el stop y el objetivo. **Liquidar** es una acción explícita.

## Ejecutar (Windows)
Requisitos: Python 3.12, Node.js, [Ollama](https://ollama.com) y el modelo (`ollama pull qwen2.5:7b`).

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\pip install torch --index-url https://download.pytorch.org/whl/cpu
.\scripts\iniciar.ps1          # crea .env (claves aleatorias), levanta Ollama, el backend y la interfaz
```
- Interfaz: <http://127.0.0.1:5173> — la clave de acceso es `APP_API_KEY` de tu `.env`.
- API documentada: <http://127.0.0.1:8000/docs> (las rutas exigen la cabecera `X-API-Key`).
- Backtest: `python scripts/backtest.py` (`--seleccionar` repite la elección en VA; `--descargar` actualiza el periodo nuevo).
- Pruebas: `python -m pytest -q`.

## Avisos por Telegram 
Un mensaje por cada decisión diaria (qué hizo, regla, plan de stop y objetivo, patrimonio y motivo), por cada salida por stop u objetivo, al pausarse por un error,
al abrir o cerrar el programa y al pulsar Iniciar, Pausar o Detener. No puede avisar si el equipo se apaga de golpe, se suspende o pierde la conexión.
1. En Telegram, abre `@BotFather`, envía `/newbot` y copia el token.
2. Pégalo en tu `.env`: `TELEGRAM_BOT_TOKEN=...`
3. Envía `hola` a tu bot y ejecuta `.\.venv\Scripts\python.exe scripts\configurar_telegram.py`.
4. Reinicia el bot.

## Estructura
```
README.md          este archivo (pantallas, reglas, resultados y cómo ejecutar)
backend/app/       API, estrategia, backtest, agente, riesgo, Paper, MEXC, LLM, SQLite, seguridad, avisos
backend/modelo_aprobado/   modelo + escalador + contrato de variables (entrenado en T4)
backend/tests/     pruebas automáticas
frontend/          interfaz Vue + TypeScript + Vite
config/            riesgo.json y estrategia.json (el LLM no puede modificarlos)
dlfin/             variables, ventanas y modelo que el backend comparte con el entrenamiento
entrenamiento/     notebook, datos y resultados del modelo (autosuficiente para Colab)
datos/             velas diarias usadas por el backtest
docs/              estrategia, seguridad, capturas y resultados del backtest
scripts/           arranque, backtest, configuración y utilidades
avances/           avances anteriores de la práctica (capítulos 7 a 10), con su propio README
.env.example       plantilla de configuración (el .env real no se sube)
```

## Limitaciones y siguientes pasos
- Un solo activo y velas diarias; pocas operaciones en cada periodo.
- Los parámetros se eligieron entre 135 combinaciones en VA: ese resultado es optimista.
- Faltan más periodos independientes antes de cualquier uso real.
- Integración con Polymarket: no incluida.
- Los avances previos de la práctica están en [`avances/`](avances/).

> Proyecto académico. No es asesoría financiera.
