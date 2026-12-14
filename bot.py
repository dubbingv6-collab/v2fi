"""
bot.py
------
Unico proceso que escribe en data/. Hace la seleccion, la vigilancia, el
cierre, el resumen y el reporte. Al haber un solo escritor no hay conflictos
de git ni alertas duplicadas.

Uso:
    python bot.py            # bucle hasta que no haya partidos cerca
    python bot.py --una-vez  # una sola pasada
"""

import datetime
import os
import sys
import time

import almacen
import monitor
from estado_diario import ya_se_hizo, marcar_hecho, ahora_local
from reporte_diario import generar_reporte
from resumen import enviar_resumen
from seleccionar_partidos import seleccionar
from telegram_utils import enviar_mensaje_telegram

INTERVALO = int(os.getenv("INTERVALO_SEGUNDOS") or 120)
DURACION_MAXIMA = 5 * 60 * 60 + 30 * 60   # los jobs de Actions mueren a las 6 h
CADA_SELECCION = 3 * 60 * 60
CADA_GUARDADO = 10 * 60
HORA_RESUMEN = 9    # hora local (ZONA_HORARIA)
HORA_REPORTE = 9


def tareas_diarias():
    hora = ahora_local().hour
    if hora >= HORA_REPORTE and not ya_se_hizo("reporte"):
        generar_reporte()
    if hora >= HORA_RESUMEN and not ya_se_hizo("resumen"):
        if enviar_resumen():
            marcar_hecho("resumen")


def hay_partidos_pronto(partidos, minutos=45):
    limite = almacen.ahora() + datetime.timedelta(minutes=minutos)
    for p in partidos:
        inicio = almacen.inicio_partido(p)
        if monitor.en_ventana(p):
            return True
        if inicio and almacen.ahora() < inicio <= limite:
            return True
    return False


def ejecutar(una_vez=False):
    arranque = time.time()
    ultima_seleccion = 0.0
    ultimo_guardado = time.time()
    partidos = almacen.cargar_partidos()

    try:
        while True:
            inicio_vuelta = time.time()
            if inicio_vuelta - ultima_seleccion >= CADA_SELECCION:
                partidos = seleccionar(partidos)
                ultima_seleccion = inicio_vuelta

            tareas_diarias()
            mirados, hubo_alertas, fallos = monitor.ciclo(partidos)
            almacen.guardar_partidos(partidos)

            if mirados >= 3 and fallos > mirados / 2 and not ya_se_hizo("aviso_error"):
                if enviar_mensaje_telegram(
                        f"⚠️ xg-alertas: fallaron {fallos} de {mirados} lecturas de ESPN. "
                        "Revisa los logs de GitHub Actions."):
                    marcar_hecho("aviso_error")

            # Tras una alerta se guarda ya: si el job muere no se repetira.
            if hubo_alertas or time.time() - ultimo_guardado >= CADA_GUARDADO:
                almacen.guardar_en_git("bot: lecturas y alertas")
                ultimo_guardado = time.time()

            if una_vez or time.time() - arranque >= DURACION_MAXIMA:
                break
            if not hay_partidos_pronto(partidos):
                print("[bot] No hay partidos cercanos. Se sale hasta el proximo cron.")
                break
            time.sleep(max(10, INTERVALO - (time.time() - inicio_vuelta)))
    finally:
        almacen.guardar_partidos(partidos)
        if not almacen.guardar_en_git("bot: fin de ciclo"):
            raise SystemExit("No se pudieron guardar los datos en git.")


if __name__ == "__main__":
    ejecutar(una_vez="--una-vez" in sys.argv)
