"""Ajustes configurables desde la pantalla de Configuración."""
import os
import re
import uuid

from models import db, Setting

DEFAULT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "storage")
DEFAULTS = {
    "schedule_enabled": "1",
    "schedule_times": "02:00",     # horas separadas por coma, formato 24 h
    "backup_dir": "",              # vacío = carpeta storage junto a la app
}
MAX_TIMES = 24
_HHMM = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def get(key):
    row = db.session.get(Setting, key)
    return row.value if row is not None else DEFAULTS[key]


def put(key, value):
    row = db.session.get(Setting, key)
    if row is None:
        db.session.add(Setting(key=key, value=value))
    else:
        row.value = value
    db.session.commit()


# ── Horarios ──────────────────────────────────────────────────────────────────

def parse_times(raw):
    """Acepta una lista o un texto \"02:00,14:30\" y devuelve horas únicas y ordenadas (HH:MM).
    Lanza ValueError con un mensaje claro si algo no es válido."""
    items = raw if isinstance(raw, (list, tuple)) else str(raw or "").split(",")
    out = set()
    for it in items:
        it = (it or "").strip()
        if not it:
            continue
        m = _HHMM.match(it)
        if not m:
            raise ValueError(f"\"{it}\" no es una hora válida. Usa el formato 24 horas, por ejemplo 14:30.")
        out.add(f"{int(m.group(1)):02d}:{m.group(2)}")
    if len(out) > MAX_TIMES:
        raise ValueError(f"El máximo es {MAX_TIMES} respaldos por día.")
    return sorted(out)


def schedule_times():
    try:
        return parse_times(get("schedule_times"))
    except ValueError:
        return parse_times(DEFAULTS["schedule_times"])


def schedule_enabled():
    return get("schedule_enabled") == "1"


# ── Carpeta de respaldos ─────────────────────────────────────────────────────

def backup_dir():
    """Carpeta raíz donde se guardan los respaldos (la configurada o la de por defecto)."""
    return get("backup_dir").strip() or DEFAULT_DIR


def validate_dir(path):
    """Comprueba que la carpeta exista (o se pueda crear) y que se pueda escribir en ella.
    Devuelve la ruta normalizada o lanza ValueError con el motivo."""
    path = (path or "").strip().strip('"')
    if not path:
        raise ValueError("Escribe la ruta de la carpeta.")
    if not os.path.isabs(path):
        raise ValueError("Escribe la ruta completa, por ejemplo D:\\Respaldos (no una ruta relativa).")
    path = os.path.normpath(path)
    try:
        os.makedirs(path, exist_ok=True)
    except OSError as e:
        raise ValueError(f"No se pudo crear la carpeta: {e.strerror or e}")
    probe = os.path.join(path, f".prueba_{uuid.uuid4().hex}")
    try:
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
    except OSError as e:
        raise ValueError(f"No se puede escribir en esa carpeta: {e.strerror or e}")
    return path
