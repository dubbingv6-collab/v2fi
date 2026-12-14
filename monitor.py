"""
monitor.py
----------
Vigilancia en vivo: lee cada partido en ventana, evalua alertas y resuelve
las ya enviadas. El bucle principal esta en bot.py.
"""

import os
import re
import datetime
import traceback
from concurrent.futures import ThreadPoolExecutor

import almacen
from fetch_data import descargar_summary, leer_marcador, analizar_summary
from telegram_utils import enviar_mensaje_telegram, escapar_html
import alertas_log
from xg_engine import (
    evaluar_alertas,
    VENTANA_DEDUPLICACION,
    UMBRAL_XG_FUERTE,
    UMBRAL_XG_DOMINANCIA,
    UMBRAL_XG_AMPLIACION,
)

MINUTOS_ANTES = 5
MINUTOS_DESPUES = 180
MAX_EDAD_CONFIRMACION = 15 * 60
MAX_SNAPSHOTS = 3   # el historico completo va a data/lecturas/

# Las alertas con xG estimado (sin coordenadas) no estan validadas por el
# backtest. Se envian marcadas; con PERMITIR_XG_ESTIMADO=0 se descartan.
PERMITIR_XG_ESTIMADO = (os.getenv("PERMITIR_XG_ESTIMADO") or "1").strip() == "1"

VENTANA_MINIMA_ENTRE_ALERTAS = 10
AUMENTO_XG_PARA_REALERTAR = 0.30
VENTANA_MINIMA_ABSOLUTA = 6


def _minuto_a_int(minuto):
    limpio = re.sub(r"[^0-9+]", "", str(minuto))
    try:
        return int(limpio.split("+")[0]) if limpio else 0
    except ValueError:
        return 0


def _debe_enviar_alerta(alertas_enviadas, tipo_alerta, minuto_actual, xg_diff):
    """
    Evita repetir alertas del mismo partido.
    """
    for a in reversed(alertas_enviadas):
        minuto_anterior = _minuto_a_int(a.get("minuto", "0"))
        delta_min = abs(minuto_actual - minuto_anterior)

        if delta_min < VENTANA_MINIMA_ABSOLUTA:
            return False

        try:
            diff_anterior = abs(float(a.get("xg_diff_envio") or 0))
        except (TypeError, ValueError):
            diff_anterior = 0.0

        crecimiento = abs(xg_diff) - diff_anterior

        if a.get("tipo") == tipo_alerta:
            if (
                delta_min < VENTANA_DEDUPLICACION
                and crecimiento < AUMENTO_XG_PARA_REALERTAR
            ):
                return False
        else:
            if (
                delta_min < VENTANA_MINIMA_ENTRE_ALERTAS
                and crecimiento < AUMENTO_XG_PARA_REALERTAR
            ):
                return False

    return True


def _confirmar_con_lectura_previa(partido, xg_diff, fuente, tipo):
    """
    Una senal marginal debe repetirse en dos lecturas seguidas, recientes y
    calculadas con el mismo metodo. Una dominancia fuerte pasa directa.
    """
    if abs(xg_diff) >= UMBRAL_XG_FUERTE:
        return True

    snapshots = partido.get("snapshots") or []
    if not snapshots:
        return False

    previo = snapshots[-1]
    try:
        momento = datetime.datetime.fromisoformat(previo["timestamp"].replace("Z", "+00:00"))
        diff_previo = float(previo["xg_home"]) - float(previo["xg_away"])
    except (KeyError, TypeError, ValueError):
        return False

    if (almacen.ahora() - momento).total_seconds() > MAX_EDAD_CONFIRMACION:
        return False
    if previo.get("fuente_xg", fuente) != fuente:
        return False

    minimo = UMBRAL_XG_AMPLIACION if tipo == "ampliacion" else UMBRAL_XG_DOMINANCIA
    return abs(diff_previo) >= minimo and diff_previo * xg_diff > 0


def _registrar_alerta(
    partido, alerta, minuto, xg_home, xg_away,
    goles_home, goles_away, stats=None
):
    if "alertas_enviadas" not in partido:
        partido["alertas_enviadas"] = []

    stats = stats or {}
    xg_diff = float(xg_home or 0) - float(xg_away or 0)
    equipo_dominante = "home" if xg_diff >= 0 else "away"

    registro = {
        "tipo": alerta["tipo"],
        "emoji": alerta.get("emoji", ""),
        "minuto": minuto,
        "xg_home": xg_home,
        "xg_away": xg_away,
        "xg_diff_envio": round(abs(xg_diff), 2),
        "equipo_dominante": equipo_dominante,
        "grandes_ocasiones": stats.get("grandes_ocasiones"),
        "goles_home_envio": goles_home,
        "goles_away_envio": goles_away,
        "enviada_en": datetime.datetime.now(
            datetime.timezone.utc
        ).isoformat(),
        "resuelta": False,
        "resultado": None,
    }

    partido["alertas_enviadas"].append(registro)

    try:
        alertas_log.registrar_envio(
            partido, registro, minuto, xg_home, xg_away,
            goles_home, goles_away, stats,
        )
    except Exception as e:
        print(f"    [!] No se pudo escribir alertas_log: {e}")


def _mensaje_con_stats(
    alerta, stats, goles_home, goles_away, local, visitante
):
    local, visitante = escapar_html(local), escapar_html(visitante)
    lineas = alerta["mensaje"].split("\n")

    lineas.insert(1, f"{local} vs {visitante}")

    if stats:
        lineas.append("")
        lineas.append("━━━ Estadísticas ━━━")

        p = stats.get("posesion", {})
        t = stats.get("tiros_totales", {})
        tp = stats.get("tiros_puerta", {})
        c = stats.get("corners", {})
        f = stats.get("faltas", {})

        def _fmt(v):
            return str(v) if v else "0"

        lineas.append(
            f"Posesión:       {_fmt(p.get('home', 50))}% "
            f"vs {_fmt(p.get('away', 50))}%"
        )
        lineas.append(
            f"Tiros totales:  {_fmt(t.get('home', 0))} "
            f"vs {_fmt(t.get('away', 0))}"
        )
        lineas.append(
            f"Tiros a puerta: {_fmt(tp.get('home', 0))} "
            f"vs {_fmt(tp.get('away', 0))}"
        )
        lineas.append(
            f"Corners:        {_fmt(c.get('home', 0))} "
            f"vs {_fmt(c.get('away', 0))}"
        )
        lineas.append(
            f"Faltas:         {_fmt(f.get('home', 0))} "
            f"vs {_fmt(f.get('away', 0))}"
        )

    lineas.append("")
    lineas.append(
        f"⚽ {local} {goles_home} - {goles_away} {visitante}"
    )

    if stats and stats.get("fuente_xg") == "estimado":
        lineas.append("⚠️ xG estimado por volumen de tiros (menos fiable)")

    return "\n".join(lineas)


def _log_resolucion(partido, alerta, goles_home, goles_away, resultado):
    try:
        alertas_log.registrar_resolucion(
            partido, alerta, goles_home, goles_away, resultado
        )
    except Exception as e:
        print(f"    [!] No se pudo registrar la resolucion en alertas_log: {e}")


def _verificar_alertas(partido, goles_home, goles_away, estado):
    """
    Verifica si las alertas enviadas resultaron en gol del equipo dominante.
    """
    alertas = partido.get("alertas_enviadas", [])
    sin_resolver = [a for a in alertas if not a.get("resuelta")]

    if not sin_resolver:
        return

    local = escapar_html(partido.get("local", "?"))
    visitante = escapar_html(partido.get("visitante", "?"))
    partido_terminado = estado == "post"

    for alerta in sin_resolver:
        dom = alerta.get("equipo_dominante", "home")
        goles_envio_h = alerta.get("goles_home_envio", 0)
        goles_envio_a = alerta.get("goles_away_envio", 0)

        if dom == "home":
            equipo_dom = local
            equipo_rival = visitante
            marco_dominante = goles_home > goles_envio_h
            marco_rival = goles_away > goles_envio_a
        else:
            equipo_dom = visitante
            equipo_rival = local
            marco_dominante = goles_away > goles_envio_a
            marco_rival = goles_home > goles_envio_h

        if marco_dominante:
            alerta["resuelta"] = True
            alerta["resultado"] = "acierto"

            _log_resolucion(
                partido, alerta, goles_home, goles_away, "acierto"
            )

            msg = (
                f"✅ ACIERTO\n"
                f"{equipo_dom} marcó gol después de la alerta\n"
                f"Alerta: {alerta['tipo']} (min {alerta['minuto']})\n"
                f"⚽ {local} {goles_home} - {goles_away} {visitante}"
            )

            enviar_mensaje_telegram(msg)
            print(f"    [ACIERTO] {alerta['tipo']} -> {equipo_dom} marcó")
            continue

        if marco_rival:
            alerta["resuelta"] = True
            alerta["resultado"] = "fallo_rival"

            _log_resolucion(
                partido, alerta, goles_home, goles_away, "fallo_rival"
            )

            msg = (
                f"❌ FALLO\n"
                f"{equipo_rival} (rival) marcó gol\n"
                f"Alerta: {alerta['tipo']} (min {alerta['minuto']})\n"
                f"⚽ {local} {goles_home} - {goles_away} {visitante}"
            )

            enviar_mensaje_telegram(msg)
            print(f"    [FALLO] {alerta['tipo']} -> {equipo_rival} marcó")
            continue

        if partido_terminado:
            alerta["resuelta"] = True
            alerta["resultado"] = "fallo_sin_gol"

            _log_resolucion(
                partido, alerta, goles_home, goles_away, "fallo_sin_gol"
            )

            msg = (
                f"❌ FALLO\n"
                f"Partido terminó sin gol de {equipo_dom}\n"
                f"Alerta: {alerta['tipo']} (min {alerta['minuto']})\n"
                f"⚽ {local} {goles_home} - {goles_away} {visitante}"
            )

            enviar_mensaje_telegram(msg)
            print(f"    [FALLO] {alerta['tipo']} -> sin gol de {equipo_dom}")


def en_ventana(partido):
    """Desde poco antes del inicio hasta 3 h despues, con fecha completa."""
    inicio = almacen.inicio_partido(partido)
    if inicio is None or partido.get("resultado_final"):
        return False
    minutos = (almacen.ahora() - inicio).total_seconds() / 60
    return -MINUTOS_ANTES <= minutos <= MINUTOS_DESPUES


def pendiente_de_cierre(partido):
    """Salio de la ventana con alertas y sin resultado (p. ej. suspendido)."""
    inicio = almacen.inicio_partido(partido)
    if inicio is None or partido.get("resultado_final"):
        return False
    minutos = (almacen.ahora() - inicio).total_seconds() / 60
    return minutos > MINUTOS_DESPUES and any(
        not a.get("resuelta") for a in partido.get("alertas_enviadas", [])
    )


def procesar_partido(partido, data):
    """Procesa un summary ya descargado. Devuelve True si envio una alerta."""
    goles_home, goles_away, estado, clock = leer_marcador(data)
    if estado is None:
        return False

    local = partido["local"]
    visitante = partido["visitante"]

    if estado == "post":
        completado = (data["header"]["competitions"][0].get("status", {})
                      .get("type", {}).get("completed", True))
        if completado:
            _verificar_alertas(partido, goles_home, goles_away, "post")
            partido["resultado_final"] = {"goles_home": goles_home, "goles_away": goles_away}
        return False

    if estado != "in":
        return False

    _verificar_alertas(partido, goles_home, goles_away, "in")

    minuto = clock or "?"
    xg_home, xg_away, stats = analizar_summary(data, minuto_actual=clock)
    fuente = stats.get("fuente_xg")
    print(f"  [LIVE] {local} vs {visitante} ({minuto}) {goles_home}-{goles_away} "
          f"xG {xg_home:.2f}-{xg_away:.2f} [{fuente}]")

    if partido.get("favorito_es_local") is None and stats.get("favorito_es_local") is not None:
        partido["favorito_es_local"] = stats["favorito_es_local"]
        partido["favorito"] = local if stats["favorito_es_local"] else visitante

    contexto = {}
    for lado in ("home", "away"):
        contexto[f"rojas_{lado}"] = stats["tarjetas_rojas"].get(lado, 0)
        contexto[f"tiros_puerta_{lado}"] = stats["tiros_puerta"].get(lado, 0)
        contexto[f"tiros_totales_{lado}"] = stats["tiros_totales"].get(lado, 0)
        contexto[f"grandes_{lado}"] = (stats.get("grandes_ocasiones") or {}).get(lado)

    alerta = evaluar_alertas(
        xg_home=xg_home, xg_away=xg_away,
        goles_home=goles_home, goles_away=goles_away,
        minuto=minuto,
        favorito_es_local=partido.get("favorito_es_local"),
        xg_reciente=stats.get("xg_reciente"),
        contexto=contexto,
    )

    enviada = False
    xg_diff = xg_home - xg_away
    if alerta and (fuente == "coordenadas" or PERMITIR_XG_ESTIMADO):
        if not _confirmar_con_lectura_previa(partido, xg_diff, fuente, alerta["tipo"]):
            print(f"  [skip] {alerta['tipo']}: esperando confirmacion")
        elif _debe_enviar_alerta(partido.get("alertas_enviadas", []),
                                 alerta["tipo"], _minuto_a_int(minuto), xg_diff):
            mensaje = _mensaje_con_stats(
                alerta, stats, goles_home, goles_away, local, visitante)
            if enviar_mensaje_telegram(mensaje):
                _registrar_alerta(partido, alerta, minuto, xg_home, xg_away,
                                  goles_home, goles_away, stats)
                partido["alertas_enviadas"][-1]["fuente_xg"] = fuente
                enviada = True

    lectura = {
        "minuto": minuto,
        "xg_home": xg_home, "xg_away": xg_away,
        "goles_home": goles_home, "goles_away": goles_away,
        "fuente_xg": fuente,
        "timestamp": almacen.ahora().isoformat(),
    }
    partido["snapshots"] = (partido.get("snapshots") or [])[-(MAX_SNAPSHOTS - 1):] + [lectura]
    almacen.guardar_lectura(partido, {**lectura, "stats": stats})
    return enviada


def ciclo(partidos):
    """
    Una pasada por todos los partidos en ventana. Las descargas van en paralelo.
    Devuelve (partidos_mirados, hubo_alertas, fallos_de_descarga).
    """
    objetivo = [p for p in partidos
                if p.get("liga_slug") and (en_ventana(p) or pendiente_de_cierre(p))]
    with ThreadPoolExecutor(max_workers=8) as pool:
        datos = list(pool.map(
            lambda p: descargar_summary(p["fixture_id"], p["liga_slug"]), objetivo))

    hubo_alertas, fallos = False, 0
    for partido, data in zip(objetivo, datos):
        if data is None:
            fallos += 1
            continue
        try:
            hubo_alertas = procesar_partido(partido, data) or hubo_alertas
        except Exception as e:
            fallos += 1
            print(f"[monitor] Error {partido.get('local')} vs {partido.get('visitante')}: {e}")
            traceback.print_exc()
    return len(objetivo), hubo_alertas, fallos


if __name__ == "__main__":
    lista = almacen.cargar_partidos()
    print(ciclo(lista))
    almacen.guardar_partidos(lista)
