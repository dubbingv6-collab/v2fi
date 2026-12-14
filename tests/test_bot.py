"""Pruebas sin red: python -m unittest discover -s tests"""

import datetime
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import almacen
import alertas_log
import bot
import estado_diario
import monitor
import reporte_diario


def summary(goles_local=0, goles_visitante=0, estado="in", reloj="30'", tiros=8):
    """Summary de ESPN minimo: el local (favorito) acumula ocasiones claras."""
    jugada = {"play": {"type": {"type": "shot-on-target"}, "team": {"displayName": "A & B"},
                       "fieldPositionX": 93, "fieldPositionY": 50, "text": "",
                       "clock": {"value": 1500}}}
    caja = lambda lado, n: {"homeAway": lado, "statistics": [
        {"name": "totalShots", "displayValue": str(n)},
        {"name": "shotsOnTarget", "displayValue": str(n)}]}
    return {
        "header": {"competitions": [{
            "status": {"type": {"state": estado, "completed": estado == "post"},
                       "displayClock": reloj},
            # Visitante primero a proposito: no se puede depender del orden.
            "competitors": [
                {"homeAway": "away", "score": str(goles_visitante), "team": {"displayName": "Rival"}},
                {"homeAway": "home", "score": str(goles_local), "team": {"displayName": "A & B"}},
            ]}]},
        "boxscore": {"teams": [caja("away", 0), caja("home", tiros)]},
        "commentary": [jugada] * tiros,
    }


def partido(minutos_desde_inicio=30, fid="1"):
    inicio = almacen.ahora() - datetime.timedelta(minutes=minutos_desde_inicio)
    return {"fixture_id": fid, "fecha_utc": inicio.isoformat(), "liga_slug": "x.1",
            "liga": "Liga", "local": "A & B", "visitante": "Rival",
            "favorito": "A & B", "favorito_es_local": True,
            "alertas_enviadas": [], "snapshots": [], "resultado_final": None}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.mensajes = []

        def enviar(texto, reply_markup=None):
            self.mensajes.append(texto)
            return True

        for modulo, nombre, valor in [
            (almacen, "DATA_DIR", tmp), (almacen, "ARCHIVO_PARTIDOS", tmp / "p.json"),
            (almacen, "DIR_HISTORIAL", tmp / "h"), (almacen, "DIR_LECTURAS", tmp / "l"),
            (almacen, "ARCHIVO_CSV", tmp / "r.csv"),
            (alertas_log, "DATA_DIR", tmp), (alertas_log, "ARCHIVO", tmp / "a.jsonl"),
            (estado_diario, "ARCHIVO_ESTADO", tmp / "e.json"),
            (monitor, "enviar_mensaje_telegram", enviar),
            (reporte_diario, "enviar_mensaje_telegram", enviar),
        ]:
            p = mock.patch.object(modulo, nombre, valor)
            p.start()
            self.addCleanup(p.stop)


class TestMonitor(Base):
    def test_alerta_y_acierto(self):
        p = partido()
        self.assertTrue(monitor.procesar_partido(p, summary()))
        self.assertIn("A &amp; B", self.mensajes[0])
        self.assertFalse(monitor.procesar_partido(p, summary(reloj="32'")))  # sin repetir
        monitor.procesar_partido(p, summary(1, 0, reloj="40'"))
        self.assertEqual(p["alertas_enviadas"][0]["resultado"], "acierto")

    def test_final_sin_gol_es_fallo(self):
        p = partido()
        monitor.procesar_partido(p, summary())
        monitor.procesar_partido(p, summary(estado="post", reloj="90'"))
        self.assertEqual(p["alertas_enviadas"][0]["resultado"], "fallo_sin_gol")
        self.assertEqual(p["resultado_final"], {"goles_home": 0, "goles_away": 0})

    def test_ventana_usa_fecha_completa(self):
        self.assertTrue(monitor.en_ventana(partido(70)))
        self.assertFalse(monitor.en_ventana(partido(24 * 60)))   # ayer a la misma hora
        self.assertFalse(monitor.en_ventana(partido(-24 * 60)))  # manana
        self.assertFalse(monitor.en_ventana({"hora_utc": "12:00"}))


class TestAlmacen(Base):
    def test_archivar_sin_duplicar_y_sin_fallar(self):
        viejo = partido(48 * 60, "v")
        viejo["resultado_final"] = {"goles_home": 2, "goles_away": 1}
        sin_resultado = partido(48 * 60, "n")
        nuevo = partido(-60, "f")
        for _ in range(2):
            vivos = almacen.archivar([viejo, sin_resultado, nuevo])
        self.assertEqual([p["fixture_id"] for p in vivos], ["f"])
        fecha = almacen.inicio_partido(viejo).date().isoformat()
        self.assertEqual(len(almacen.historial(fecha)), 1)


class TestBot(Base):
    def test_una_vuelta(self):
        with mock.patch.object(bot, "seleccionar", lambda p: [partido()]), \
             mock.patch.object(bot, "tareas_diarias", lambda: None), \
             mock.patch.object(monitor, "descargar_summary", lambda *a: summary()):
            bot.ejecutar(una_vez=True)
        self.assertEqual(len(almacen.cargar_partidos()[0]["alertas_enviadas"]), 1)


class TestGit(unittest.TestCase):
    def test_push_aunque_el_remoto_haya_avanzado(self):
        tmp = Path(tempfile.mkdtemp())

        def git(carpeta, *args):
            return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                                  cwd=carpeta, check=True, capture_output=True, text=True).stdout

        git(tmp, "init", "-q", "--bare", "-b", "main", "remoto")
        git(tmp, "clone", "-q", "remoto", "bot")
        (tmp / "bot" / "data").mkdir()
        (tmp / "bot" / "data" / "x").write_text("1")
        git(tmp / "bot", "add", ".")
        git(tmp / "bot", "commit", "-qm", "inicio")
        git(tmp / "bot", "push", "-q", "-u", "origin", "main")
        git(tmp, "clone", "-q", "remoto", "usuario")
        (tmp / "usuario" / "codigo.py").write_text("#")
        git(tmp / "usuario", "add", ".")
        git(tmp / "usuario", "commit", "-qm", "cambio de codigo")
        git(tmp / "usuario", "push", "-q")

        (tmp / "bot" / "data" / "x").write_text("2")
        entorno = {"GUARDAR_GIT": "1", "GIT_AUTHOR_NAME": "b", "GIT_AUTHOR_EMAIL": "b@b",
                   "GIT_COMMITTER_NAME": "b", "GIT_COMMITTER_EMAIL": "b@b"}
        with mock.patch.dict(os.environ, entorno), mock.patch.object(almacen, "RAIZ", tmp / "bot"):
            self.assertTrue(almacen.guardar_en_git())
        self.assertEqual(git(tmp / "remoto", "show", "main:data/x"), "2")
        self.assertIn("codigo.py", git(tmp / "remoto", "ls-tree", "--name-only", "main"))


if __name__ == "__main__":
    unittest.main()
