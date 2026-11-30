"""Registro de experimentos (experimentos.csv): una fila por ejecución y conjunto."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

CAMPOS = ["id", "capitulo", "modelo", "variables", "configuracion", "semilla", "dispositivo", "tiempo_s",
          "conjunto", "mae", "rmse", "dir_acc", "n", "nota"]


class RegistroExperimentos:
    def __init__(self) -> None:
        self.filas: list[dict] = []

    def agregar(self, capitulo: int, modelo: str, variables, config: dict, semilla, dispositivo: str, tiempo_s,
                conjunto: str, metricas: dict, nota: str = "") -> None:
        self.filas.append({
            "id": f"E{len(self.filas) + 1:03d}", "capitulo": capitulo, "modelo": modelo,
            "variables": ",".join(variables) if not isinstance(variables, str) else variables,
            "configuracion": json.dumps(config, ensure_ascii=False, sort_keys=True, default=str),
            "semilla": semilla, "dispositivo": dispositivo, "tiempo_s": None if tiempo_s is None else round(float(tiempo_s), 2),
            "conjunto": conjunto, "mae": metricas.get("mae"), "rmse": metricas.get("rmse"),
            "dir_acc": metricas.get("dir_acc"), "n": metricas.get("n"), "nota": nota,
        })

    def df(self) -> pd.DataFrame:
        return pd.DataFrame(self.filas, columns=CAMPOS)

    def guardar(self, ruta) -> Path:
        ruta = Path(ruta)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        self.df().to_csv(ruta, index=False, encoding="utf-8")
        return ruta
