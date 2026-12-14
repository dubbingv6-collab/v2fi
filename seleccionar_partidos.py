"""
seleccionar_partidos.py
-----------------------
Obtiene de ESPN los partidos de ayer, hoy y manana (UTC) y los anade o
actualiza en partidos_hoy.json sin perder alertas ni lecturas.
"""

import datetime

import almacen
from fetch_data import obtener_fixtures_por_fecha

CAMPOS_METADATA = (
    "fecha_utc", "liga_slug", "liga", "liga_pais", "local", "visitante",
    "home_id", "away_id", "hora_utc", "favorito", "favorito_es_local",
)


def _partido_para_vigilar(fx):
    fav = fx.get("_favorito_es_local")
    local = fx["teams"]["home"]["name"]
    visitante = fx["teams"]["away"]["name"]
    return {
        "fixture_id": str(fx["fixture"]["id"]),
        "fecha_utc": fx["fixture"].get("date", ""),
        "liga_slug": fx.get("_liga_slug", ""),
        "liga": fx["league"]["name"],
        "liga_pais": fx["league"]["country"],
        "local": local,
        "visitante": visitante,
        "home_id": fx["teams"]["home"]["id"],
        "away_id": fx["teams"]["away"]["id"],
        "hora_utc": fx.get("_hora_utc", ""),
        "favorito": "" if fav is None else (local if fav else visitante),
        "favorito_es_local": fav,
        "seleccionado_en": almacen.ahora().isoformat(),
        "alertas_enviadas": [],
        "snapshots": [],
        "resultado_final": None,
    }


def seleccionar(partidos=None):
    """Devuelve la lista actualizada y la guarda."""
    partidos = almacen.cargar_partidos() if partidos is None else partidos
    por_id = {str(p["fixture_id"]): p for p in partidos}

    hoy = almacen.ahora().date()
    vistos = set()
    for delta in (-1, 0, 1):
        fecha = (hoy + datetime.timedelta(days=delta)).isoformat()
        for fx in obtener_fixtures_por_fecha(fecha):
            fid = str(fx["fixture"]["id"])
            vistos.add(fid)
            nuevo = _partido_para_vigilar(fx)
            existente = por_id.get(fid)
            if existente is None:
                if fx.get("_estado") != "post":
                    partidos.append(nuevo)
                    por_id[fid] = nuevo
            else:
                for campo in CAMPOS_METADATA:
                    if nuevo.get(campo) not in (None, ""):
                        existente[campo] = nuevo[campo]

    partidos = almacen.archivar(partidos)
    almacen.guardar_partidos(partidos)
    print(f"[seleccion] {len(vistos)} en ESPN, {len(partidos)} en la lista.")
    return partidos


if __name__ == "__main__":
    seleccionar()
