"""
cerrar_resultados.py
--------------------
Cierre manual: actualiza los partidos pendientes, resuelve alertas y archiva.
El bot hace esto solo; este script sirve para forzarlo.
"""

import almacen
import monitor
from fetch_data import descargar_summary


def cerrar():
    partidos = almacen.cargar_partidos()
    for p in partidos:
        inicio = almacen.inicio_partido(p)
        if p.get("resultado_final") or inicio is None or inicio > almacen.ahora():
            continue
        data = descargar_summary(p["fixture_id"], p.get("liga_slug"))
        if data:
            monitor.procesar_partido(p, data)
    partidos = almacen.archivar(partidos)
    almacen.guardar_partidos(partidos)
    print(f"[cierre] Quedan {len(partidos)} partidos en la lista.")


if __name__ == "__main__":
    cerrar()
