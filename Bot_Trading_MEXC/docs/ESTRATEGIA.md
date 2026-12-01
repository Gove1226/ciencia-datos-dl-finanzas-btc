# Estrategia, riesgo y backtest

Generado por `scripts/backtest.py`. Las reglas viven en `backend/app/estrategia.py` y las usan **igual** el bot y el backtest
(hay una prueba que compara operación por operación el replay del bot con el backtest).

## Reglas de operación
| Elemento | Regla |
|---|---|
| Dirección | **Solo largo** (comprar y vender lo comprado) |
| Entrada | Al cierre de t, si no hay posición y el pronóstico > **0.10%**; se ejecuta en la apertura de t+1. El LLM puede **vetarla**, nunca crearla |
| Tamaño (definido antes de operar) | `riesgo / stop` = 1% / 3% del patrimonio, con tope de exposición 95% y sin superar el efectivo |
| Stop loss | **3%** bajo el precio de entrada |
| Take profit | **6%** sobre el precio de entrada |
| Invalidación | Pronóstico ≤ 0.00% al cierre: la razón para estar comprado desaparece → vender en t+1 |
| Salida por tiempo | Tras **5** velas en la posición → vender en t+1 |
| Orden de prioridad | Stop y objetivo actúan durante la vela (si toca ambos, se supone el stop; con hueco se llena a la apertura). Invalidación y tiempo, al cierre |
| Pérdida diaria | Con caída ≥ 5% en el día se bloquean entradas nuevas; las salidas siempre se permiten |
| Costos | Comisión **0.05%** por operación (taker de MEXC al contado) y deslizamiento **5 pb** en contra, en compra y venta |

### ¿Por qué solo largo?
- El mercado al contado de MEXC no permite vender lo que no se tiene; ir en corto exigiría futuros o margen, con **apalancamiento, riesgo de liquidación y costos de financiamiento**.
- La pérdida de un corto no tiene tope y BTC presenta movimientos diarios de ±15 %.
- La práctica del curso exige sin ventas en corto ni apalancamiento.
- Costo de esta decisión: en periodos bajistas la estrategia solo puede quedarse en efectivo o perder poco; no gana con las caídas.

### Justificación de los límites de riesgo
- **1% de riesgo por operación:** diez stops seguidos restan alrededor del 10 % del capital, una racha recuperable. Es un valor fijado de antemano (no optimizado). Un hueco puede hacer que la pérdida real sea mayor.
- **Stop 3% y objetivo 6%:** la volatilidad diaria de BTC fue de ≈ 2–3 % en la muestra; un stop mucho menor saltaría por ruido. Se eligieron en VA entre 2/3/5 % y 4/6/10 %.
- **Exposición máxima 95%:** deja margen para costos y evita apalancamiento.
- **Pérdida diaria 5%:** frena entradas tras un día anómalo (cercano a dos desviaciones diarias).

## Cómo se eligieron los parámetros
Rejilla de 135 combinaciones (umbral, stop, objetivo y duración) evaluadas **solo en VA**. Criterio fijado antes de ver resultados: mayor rendimiento neto
entre las que tengan al menos 10 operaciones (54 cumplían); empate, menor drawdown. En VA, 18 de 135 combinaciones tuvieron rendimiento positivo.
Con tantas combinaciones y pocas operaciones, **el resultado de VA es optimista** (sobreajuste de selección). Detalle: `docs/backtest/parametros_VA.csv`.

> **Declaración de contaminación:** TE ya se había consultado antes de definir estas reglas. No se usó para elegir parámetros, pero **ya no es una evaluación intacta**.
> Por eso se añade un **periodo nuevo** (posterior a los datos de la práctica, velas de MEXC): es independiente, pero demasiado corto para concluir algo.

## Resultados (con comisiones y deslizamiento)
Capital inicial 50,000 USDT. Comprar y mantener usa 95% del capital, por lo que asume mucho más riesgo que la estrategia.

| Periodo | Serie | Rend. neto | Máx. drawdown | Operaciones | Win rate | Profit factor | Sharpe | Días en posición | Comisión + desliz. |
|---|---|---|---|---|---|---|---|---|---|
| TR (entrenamiento) | estrategia | +36.70% | -10.44% | 153 | 50% | 1.57 | 1.16 | 386 de 1269 | 5,752.27 |
| TR (entrenamiento) | comprar y mantener | +49.37% | -71.49% | 1 | — | — | — | todos | 59.85 |
| VA (selección) | estrategia | +0.88% | -2.65% | 14 | 57% | 1.25 | 0.37 | 39 de 272 | 472.02 |
| VA (selección) | comprar y mantener | -21.10% | -37.88% | 1 | — | — | — | todos | 42.22 |
| TE (contaminado) | estrategia | +0.08% | -2.92% | 19 | 47% | 1.01 | 0.05 | 42 de 272 | 632.36 |
| TE (contaminado) | comprar y mantener | +1.11% | -27.38% | 1 | — | — | — | todos | 47.78 |
| Periodo nuevo | estrategia | +0.00% | +0.00% | 0 | no definido | no definido | no definido | 0 de 27 | 0.00 |
| Periodo nuevo | comprar y mantener | -20.93% | -25.48% | 1 | — | — | — | todos | 42.26 |

![Patrimonio](backtest/patrimonio.png)

### Pérdidas por operación
| Periodo | Ganancia media (USDT) | Pérdida media (USDT) | Peor operación (USDT) |
|---|---|---|---|
| TR (entrenamiento) | 664.22 | -417.29 | -706.65 |
| VA (selección) | 273.93 | -291.92 | -541.81 |
| TE (contaminado) | 376.39 | -334.85 | -527.82 |
| Periodo nuevo | no definido | no definido | no definido |

### Consistencia por trimestre
| Periodo | Trimestre | Días | Rend. neto | Máx. drawdown | Operaciones cerradas |
|---|---|---|---|---|---|
| VA | 2025Q2 | 54 | +0.43% | -0.83% | 5 |
| VA | 2025Q3 | 92 | +2.91% | -0.59% | 5 |
| VA | 2025Q4 | 92 | -2.09% | -2.09% | 2 |
| VA | 2026Q1 | 34 | -0.31% | -0.54% | 2 |
| TE | 2026Q1 | 56 | +0.60% | -2.92% | 11 |
| TE | 2026Q2 | 91 | +0.10% | -0.07% | 2 |
| TE | 2026Q3 | 92 | -1.07% | -1.57% | 5 |
| TE | 2026Q4 | 33 | +0.45% | -0.03% | 1 |

Trimestres con rendimiento positivo: **5 de 8**.

### Sensibilidad a costos
Rendimiento neto según comisión y deslizamiento (0 % es el supuesto del proyecto final; 0.10 % el académico de la práctica):

| Periodo | Comisión | Desliz. 0 pb | Desliz. 5 pb | Desliz. 10 pb |
|---|---|---|---|---|
| TE | 0.00% | +1.22% | +0.71% | +0.21% |
| TE | 0.05% | +0.58% | +0.08% | -0.42% |
| TE | 0.10% | -0.05% | -0.55% | -1.05% |
| VA | 0.00% | +1.79% | +1.35% | +0.91% |
| VA | 0.05% | +1.32% | +0.88% | +0.44% |
| VA | 0.10% | +0.85% | +0.41% | -0.03% |

## Cumplimiento de las reglas
Cada operación simulada se audita (entrada con señal, ejecución en t+1, tamaño dentro del plan, stop y objetivo según la regla y salida justificada):
**186 de 186 operaciones cumplen** (`docs/backtest/cumplimiento.csv`).

## Modelo frente a referencias fuera de muestra
| Periodo | Modelo | Ejemplos | MAE | RMSE |
|---|---|---|---|---|
| TR | modelo del bot (MLP) | 1269 | 0.01950 | 0.02836 |
| TR | pronóstico cero | 1269 | 0.01957 | 0.02850 |
| TR | regresión lineal | 1269 | 0.01948 | 0.02823 |
| VA | modelo del bot (MLP) | 272 | 0.01422 | 0.01923 |
| VA | pronóstico cero | 272 | 0.01421 | 0.01926 |
| VA | regresión lineal | 272 | 0.01455 | 0.01968 |
| TE | modelo del bot (MLP) | 272 | 0.01585 | 0.02341 |
| TE | pronóstico cero | 272 | 0.01572 | 0.02341 |
| TE | regresión lineal | 272 | 0.01600 | 0.02356 |
| NUEVO | modelo del bot (MLP) | 27 | 0.01923 | 0.02537 |
| NUEVO | pronóstico cero | 27 | 0.01920 | 0.02571 |
| NUEVO | regresión lineal | 27 | 0.02066 | 0.02683 |

## Modelo frente a referencias después de costos
Las mismas reglas de ejecución, comisión y deslizamiento aplicados a cada pronóstico. La regresión lineal se ajustó solo en TR y se muestra de dos formas:
con las reglas del bot y con **parámetros propios** elegidos en VA con la misma rejilla y el mismo criterio (umbral 0.30%, stop 5%,
objetivo 6%, 10 velas), porque las reglas del bot se eligieron con el pronóstico del MLP y podrían favorecerlo.
El pronóstico cero nunca supera el umbral de entrada: equivale a quedarse en efectivo.

| Pronóstico | VA (selección) | TE (contaminado) | Periodo nuevo |
|---|---|---|---|
| modelo del bot (MLP) | +0.88% (caída -2.65%, 14 op.) | +0.08% (caída -2.92%, 19 op.) | +0.00% (caída 0.00%, 0 op.) |
| regresión lineal, mismas reglas | -14.35% (caída -15.73%, 87 op.) | -11.78% (caída -14.26%, 95 op.) | -7.13% (caída -7.13%, 10 op.) |
| regresión lineal, parámetros propios | -5.89% (caída -7.86%, 36 op.) | +0.21% (caída -3.04%, 50 op.) | -2.76% (caída -2.76%, 4 op.) |
| pronóstico cero | +0.00% (caída 0.00%, 0 op.) | +0.00% (caída 0.00%, 0 op.) | +0.00% (caída 0.00%, 0 op.) |

**Lectura:** El modelo del bot rinde más que las dos variantes de la regresión lineal en: VA (selección), Periodo nuevo; no las supera en: TE (contaminado). En VA los parámetros se eligieron sobre ese mismo periodo, TE está contaminado y el periodo nuevo es muy corto,
por lo que ninguna de estas diferencias demuestra una ventaja estable. Detalle: `docs/backtest/estrategia_vs_referencias.csv`.

## Lectura y limitaciones
- RMSE: el modelo es menor que el pronóstico cero en VA, NUEVO y menor que la regresión lineal en VA, TE, NUEVO; las diferencias frente a cero son mínimas.
- **Después de costos**, la estrategia rinde +0.88% en VA (periodo de selección), +0.08% en TE y +0.00% en el periodo nuevo, frente a 0 % de efectivo.
  Rendimiento positivo en: VA (selección), TE (contaminado). **No hay evidencia de que la estrategia sea rentable de forma consistente.**
- El control de riesgo limita las pérdidas (menor exposición y stops), pero no crea ventaja predictiva.
- Limitaciones: un solo activo; velas diarias (el orden dentro del día entre máximo y mínimo se desconoce y se supone el peor caso); datos de entrenamiento de Yahoo y periodo nuevo de MEXC; el veto del LLM no está incluido en el backtest.
