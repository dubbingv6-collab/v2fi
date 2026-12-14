"""
estado_diario.py
----------------
Control de "ya se hizo hoy", segun la zona horaria configurada.
"""

import datetime
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

ZONA = ZoneInfo(os.getenv("ZONA_HORARIA") or "Europe/Istanbul")
ARCHIVO_ESTADO = Path(__file__).parent / "data" / "estado_diario.json"


def ahora_local():
    return datetime.datetime.now(ZONA)


def _cargar():
    hoy = ahora_local().date().isoformat()
    try:
        estado = json.loads(ARCHIVO_ESTADO.read_text(encoding="utf-8"))
        if estado.get("fecha") == hoy:
            return estado
    except Exception:
        pass
    return {"fecha": hoy}


def ya_se_hizo(tarea):
    return _cargar().get(tarea) is True


def marcar_hecho(tarea):
    ARCHIVO_ESTADO.parent.mkdir(exist_ok=True)
    estado = _cargar()
    estado[tarea] = True
    ARCHIVO_ESTADO.write_text(json.dumps(estado, ensure_ascii=False, indent=2), encoding="utf-8")
