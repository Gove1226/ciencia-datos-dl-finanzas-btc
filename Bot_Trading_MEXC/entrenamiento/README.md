# Entrenamiento y validación del modelo que usa el bot

El modelo de `backend/modelo_aprobado/` (MLP con rendimientos, distancia a la SMA20 y volatilidad) se entrenó y validó con este notebook
en **Google Colab con GPU NVIDIA T4**. Los notebooks de los avances 1 a 3 del repositorio exploran otros modelos (Keras); **el bot usa este**.

| Archivo | Contenido |
|---|---|
| `Proyecto_DL_Finanzas_BTC.ipynb` | Notebook ejecutado: datos, partición cronológica, referencias, MLP y LSTM, ventanas expansivas, indicadores y evaluación en TE |
| `resultados/evidencia_T4.txt` | `nvidia-smi` y versiones de la corrida |
| `resultados/experimentos.csv` | Todas las ejecuciones con sus métricas |
| `resultados/predicciones_TE.csv` | Predicciones de prueba (el backtest verifica que el modelo versionado las reproduce) |
| `resultados/configuracion_final.json` | Configuración congelada antes de abrir TE |
| `datos/`, `dlfin/` | Datos originales y procesados, y código de apoyo para repetir la ejecución |

**Validación fuera de muestra:** la partición es por fecha (70/15/15), los escaladores se ajustan solo con TR y TE se evaluó una vez.
**Limitación principal:** el modelo apenas iguala al pronóstico cero; ver `../docs/ESTRATEGIA.md`.

La simulación de este notebook usa su propia regla de entonces (costo 0.10 %, sin stop loss). **Las reglas vigentes del bot están en `../docs/ESTRATEGIA.md`.**

Para repetirlo: subir esta carpeta a Google Drive como `Proyecto_final`, abrir el notebook con GPU T4 y ejecutar todo.
