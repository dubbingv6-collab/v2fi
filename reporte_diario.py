"""
reporte_diario.py
-----------------
Envia a Telegram el reporte de las 6am con resultados y acierto
por tipo de alerta.
"""

import datetime

import almacen
from telegram_utils import enviar_mensaje_telegram, escapar_html
from estado_diario import ya_se_hizo, marcar_hecho, ahora_local
from alertas_log import formatear_resumen



def _calcular_estadisticas(partidos):
    """Calcula estadisticas de acierto por tipo de alerta."""
    stats = {}
    for p in partidos:
        for a in p.get("alertas_enviadas", []):
            if not a.get("resuelta"):
                continue
            tipo = a.get("tipo", "desconocido")
            if tipo not in stats:
                stats[tipo] = {"total": 0, "aciertos": 0}
            stats[tipo]["total"] += 1
            if a.get("resultado") == "acierto":
                stats[tipo]["aciertos"] += 1
    return stats


def _emoji_tipo(tipo):
    """Devuelve el emoji para cada tipo de alerta."""
    mapa = {
        "dominancia_xg": "🟠",
        "no_fav_domina": "🔴",
        "xg_vs_marcador": "🎯",
        "cierre": "⏰",
        "ampliacion": "🔵",
    }
    return mapa.get(tipo, "❓")


def _nombre_tipo(tipo):
    """Nombre legible para cada tipo de alerta."""
    mapa = {
        "dominancia_xg": "Dominancia xG",
        "no_fav_domina": "No favorito domina",
        "xg_vs_marcador": "xG vs Marcador",
        "cierre": "Cierre",
        "ampliacion": "Ampliación",
    }
    return mapa.get(tipo, tipo)


def generar_reporte(fecha=None):
    """Genera y envia el reporte diario por Telegram."""
    if ya_se_hizo("reporte"):
        print("[reporte] Ya se envio el reporte de hoy.")
        return

    if fecha is None:
        ayer = ahora_local().date() - datetime.timedelta(days=1)
        fecha = ayer.isoformat()

    # Incluye lo terminado que todavia sigue en la lista viva.
    registros = {r["fixture_id"]: r for r in almacen.historial(fecha)}
    for p in almacen.cargar_partidos():
        inicio = almacen.inicio_partido(p)
        if inicio and inicio.date().isoformat() == fecha and p.get("resultado_final"):
            registros[p["fixture_id"]] = almacen._registro_historial(p, fecha)
    partidos = list(registros.values())
    if not partidos:
        print(f"[reporte] No hay historial para {fecha}.")
        return

    stats = _calcular_estadisticas(partidos)
    total_alertas = sum(s["total"] for s in stats.values())
    total_aciertos = sum(s["aciertos"] for s in stats.values())
    pct_total = round(total_aciertos / total_alertas * 100, 1) if total_alertas > 0 else 0

    lineas = [
        f"<b>📊 Reporte diario — {fecha}</b>",
        f"",
        f"Partidos: {len(partidos)}",
        f"Total alertas: {total_alertas}",
        f"Aciertos: {total_aciertos} ({pct_total}%)",
        f"",
        f"<b>Por tipo de alerta:</b>",
    ]

    for tipo, s in sorted(stats.items()):
        emoji = _emoji_tipo(tipo)
        nombre = _nombre_tipo(tipo)
        pct = round(s["aciertos"] / s["total"] * 100, 1) if s["total"] > 0 else 0
        barra = "█" * int(pct / 10) + "░" * (10 - int(pct / 10))
        lineas.append(f"  {emoji} {nombre}: {s['aciertos']}/{s['total']} ({pct}%) {barra}")

    # Detalle de partidos
    lineas.append("")
    lineas.append("<b>Detalle:</b>")
    for p in partidos:
        if not p.get("alertas_enviadas"):
            continue
        goles_h = p.get("goles_local", "?")
        goles_a = p.get("goles_visitante", "?")
        alertas = p.get("alertas_enviadas", [])
        aciertos = sum(1 for a in alertas if a.get("resultado") == "acierto")

        xg_h = p.get("xg_final_home")
        xg_a = p.get("xg_final_away")

        xg_str = ""
        if xg_h is not None and xg_a is not None:
            xg_str = f" (xG: {xg_h:.2f} - {xg_a:.2f})"

        lineas.append(
            f"  {escapar_html(p.get('local', '?'))} {goles_h} - {goles_a} "
            f"{escapar_html(p.get('visitante', '?'))}{xg_str}"
        )
        if alertas:
            lineas.append(f"    Alertas: {len(alertas)}, Aciertos: {aciertos}")

    # Acumulado historico desde el log persistente (sobrevive a Fase 1)
    try:
        acumulado = formatear_resumen()
        if acumulado and "Sin alertas" not in acumulado:
            lineas.append("")
            lineas.append(acumulado)
    except Exception as e:
        print(f"[reporte] No se pudo leer alertas_log: {e}")

    texto = "\n".join(lineas)

    print(f"[reporte] Enviando reporte del {fecha}...")
    exito = enviar_mensaje_telegram(texto)

    if exito:
        marcar_hecho("reporte")
        print("[reporte] Reporte enviado.")
    else:
        print("[reporte] Error al enviar reporte.")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--fecha", help="Fecha YYYY-MM-DD (por defecto, ayer)")
    args = parser.parse_args()
    generar_reporte(fecha=args.fecha)
