
"""
resumen.py
----------
FASE 2: Envia a Telegram un resumen de los partidos
de hoy y manana usando la fecha UTC exacta.
"""

import almacen
from estado_diario import ZONA, ahora_local
from telegram_utils import enviar_mensaje_telegram


def enviar_resumen():
    """Partidos del dia local. Sirve tambien de senal de que el bot esta vivo."""
    hoy = ahora_local().date()
    partidos = []
    for p in almacen.cargar_partidos():
        inicio = almacen.inicio_partido(p)
        if inicio and inicio.astimezone(ZONA).date() == hoy:
            partidos.append(p)

    por_liga = {}
    for p in partidos:
        liga = p.get("liga", "Otra")
        por_liga[liga] = por_liga.get(liga, 0) + 1

    lineas = ["Alertas XG", f"📊 Resumen del {hoy.isoformat()}", "",
              f"Total partidos: {len(partidos)}", ""]
    lineas += [f"• {liga}: {por_liga[liga]}" for liga in sorted(por_liga)]

    exito = enviar_mensaje_telegram("\n".join(lineas))
    print(f"[resumen] {len(partidos)} partidos, enviado={exito}")
    return exito


if __name__ == "__main__":
    enviar_resumen()
