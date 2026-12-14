"""
almacen.py
----------
Unico punto de lectura/escritura de data/.

- partidos_hoy.json : solo los partidos vivos (se podan los antiguos).
- historial_dias/   : partidos cerrados, un archivo por fecha UTC del partido.
- lecturas/         : cada lectura en vivo (JSONL). Es la materia prima para
                      entrenar un modelo mejor, asi que no se borra.
"""

import csv
import datetime
import json
import os
import subprocess
from pathlib import Path

RAIZ = Path(__file__).parent
DATA_DIR = RAIZ / "data"
ARCHIVO_PARTIDOS = DATA_DIR / "partidos_hoy.json"
DIR_HISTORIAL = DATA_DIR / "historial_dias"
DIR_LECTURAS = DATA_DIR / "lecturas"
ARCHIVO_CSV = DATA_DIR / "resultados.csv"

HORAS_CONSERVAR = 30  # tras el inicio, el partido se archiva y sale de la lista


def ahora():
    return datetime.datetime.now(datetime.timezone.utc)


def inicio_partido(partido):
    """datetime UTC del inicio, o None si el registro no lo tiene."""
    try:
        fecha = datetime.datetime.fromisoformat(
            str(partido.get("fecha_utc") or "").replace("Z", "+00:00")
        )
    except ValueError:
        return None
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=datetime.timezone.utc)
    return fecha.astimezone(datetime.timezone.utc)


def _leer_json(archivo, por_defecto):
    if not archivo.exists():
        return por_defecto
    try:
        return json.loads(archivo.read_text(encoding="utf-8"))
    except Exception as e:
        # No sobrescribir en silencio un archivo danado: se aparta.
        archivo.rename(archivo.with_suffix(".corrupto"))
        print(f"[almacen] {archivo.name} ilegible, apartado: {e}")
        return por_defecto


def _escribir_json(archivo, datos):
    """Escritura atomica: nunca deja un archivo a medias."""
    archivo.parent.mkdir(parents=True, exist_ok=True)
    temporal = archivo.with_suffix(".tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporal, archivo)


def cargar_partidos():
    return _leer_json(ARCHIVO_PARTIDOS, {}).get("partidos", [])


def guardar_partidos(partidos):
    _escribir_json(ARCHIVO_PARTIDOS, {
        "fecha": ahora().date().isoformat(),
        "generado": ahora().isoformat(),
        "total": len(partidos),
        "partidos": partidos,
    })


def guardar_lectura(partido, lectura):
    DIR_LECTURAS.mkdir(parents=True, exist_ok=True)
    fila = {
        "fixture_id": partido.get("fixture_id"),
        "liga_slug": partido.get("liga_slug"),
        "favorito_es_local": partido.get("favorito_es_local"),
        **lectura,
    }
    archivo = DIR_LECTURAS / f"{ahora().date().isoformat()}.jsonl"
    with open(archivo, "a", encoding="utf-8") as f:
        f.write(json.dumps(fila, ensure_ascii=False) + "\n")


def historial(fecha):
    return _leer_json(DIR_HISTORIAL / f"{fecha}.json", [])


def _registro_historial(p, fecha):
    resultado = p.get("resultado_final") or {}
    ultimo = (p.get("snapshots") or [{}])[-1]
    return {
        "fixture_id": p.get("fixture_id"),
        "fecha": fecha,
        "liga": p.get("liga"),
        "local": p.get("local"),
        "visitante": p.get("visitante"),
        "goles_local": resultado.get("goles_home"),
        "goles_visitante": resultado.get("goles_away"),
        "xg_final_home": ultimo.get("xg_home"),
        "xg_final_away": ultimo.get("xg_away"),
        "favorito": p.get("favorito"),
        "favorito_es_local": p.get("favorito_es_local"),
        "alertas_enviadas": p.get("alertas_enviadas", []),
        "total_alertas": len(p.get("alertas_enviadas", [])),
    }


def archivar(partidos):
    """
    Guarda en el historial los partidos terminados (sin duplicar) y devuelve
    la lista que sigue viva. Se puede llamar tantas veces como se quiera.
    """
    limite = ahora() - datetime.timedelta(hours=HORAS_CONSERVAR)
    vivos, salientes = [], []
    for p in partidos:
        inicio = inicio_partido(p)
        if inicio is not None and inicio >= limite:
            vivos.append(p)
        elif p.get("resultado_final") or p.get("alertas_enviadas"):
            salientes.append(p)
        # Sin fecha o sin resultado ni alertas: no aporta nada, se descarta.

    por_fecha = {}
    for p in salientes:
        inicio = inicio_partido(p)
        fecha = (inicio.date().isoformat() if inicio
                 else str(p.get("seleccionado_en", ""))[:10] or "sin_fecha")
        por_fecha.setdefault(fecha, []).append(p)

    for fecha, lista in por_fecha.items():
        registros = {r.get("fixture_id"): r for r in historial(fecha)}
        for p in lista:
            registros[p.get("fixture_id")] = _registro_historial(p, fecha)
        _escribir_json(DIR_HISTORIAL / f"{fecha}.json", list(registros.values()))
        _anadir_csv(fecha, lista)

    return vivos


def _anadir_csv(fecha, partidos):
    nuevo = not ARCHIVO_CSV.exists()
    DATA_DIR.mkdir(exist_ok=True)
    with open(ARCHIVO_CSV, "a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if nuevo:
            w.writerow(["fecha", "liga", "local", "visitante", "goles_local",
                        "goles_visitante", "favorito", "alertas", "aciertos"])
        for p in partidos:
            r = _registro_historial(p, fecha)
            w.writerow([fecha, r["liga"], r["local"], r["visitante"],
                        r["goles_local"], r["goles_visitante"], r["favorito"],
                        r["total_alertas"],
                        sum(a.get("resultado") == "acierto" for a in r["alertas_enviadas"])])


def guardar_en_git(mensaje="datos: actualizacion"):
    """
    Commit y push de data/. Solo actua si GUARDAR_GIT=1 (GitHub Actions).
    Si alguien subio codigo mientras tanto, hace rebase y reintenta.
    """
    if os.getenv("GUARDAR_GIT") != "1":
        return True

    def git(*args):
        return subprocess.run(["git", *args], cwd=RAIZ, capture_output=True, text=True)

    git("add", "data")
    if git("diff", "--cached", "--quiet").returncode != 0:
        r = git("commit", "-m", mensaje)
        if r.returncode != 0:
            print(f"[git] commit fallo: {r.stderr.strip()}")
            return False

    for _ in range(4):
        if git("push").returncode == 0:
            return True
        r = git("pull", "--rebase", "--autostash", "-X", "theirs")
        if r.returncode != 0:
            git("rebase", "--abort")
            print(f"[git] rebase fallo: {r.stderr.strip()}")
    print("[git] no se pudo hacer push; se reintentara en el proximo guardado.")
    return False
