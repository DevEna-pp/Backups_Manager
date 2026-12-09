"""Consultas que alimentan el dashboard y las pantallas de listado."""
import os
import shutil
from datetime import datetime, timedelta, date

from models import db, Backup, DatabaseConnection, Server
import runner
import settings

DONE = ("success", "warning")
FINISHED = ("success", "warning", "failed")
STALE_AFTER = timedelta(hours=26)


def _size(b):
    return sum(f.get("size", 0) for f in (b.files or []))


def _norm(p):
    return os.path.normcase(os.path.abspath(str(p)))


def _in_dir(f, root):
    """True si el archivo del respaldo vive dentro de la carpeta actual."""
    try:
        base = _norm(root)
        path = _norm(f.get("path", ""))
        return path == base or path.startswith(base.rstrip("\\/") + os.sep)
    except Exception:
        return False


def _size_in(b, root):
    """Peso de los archivos de un respaldo que están en la carpeta actual."""
    return sum(f.get("size", 0) for f in (b.files or []) if _in_dir(f, root))


def recent(n=10):
    return Backup.query.order_by(Backup.id.desc()).limit(n).all()


def health_data(ndays=14):
    """Una fila por base: estado, último respaldo y las barras de los últimos ndays días."""
    now = datetime.now()
    root = runner.backup_dir()
    today = date.today()
    days = [today - timedelta(days=i) for i in range(ndays - 1, -1, -1)]
    since = datetime.combine(days[0], datetime.min.time())

    rank = {"success": 1, "warning": 2, "failed": 3}
    cells = {}
    for b in Backup.query.filter(Backup.created_at >= since, Backup.status.in_(tuple(rank))).all():
        key = (b.connection_id, b.created_at.date())
        cur = cells.setdefault(key, {"status": None, "n": 0})
        cur["n"] += 1
        if cur["status"] is None or rank[b.status] > rank[cur["status"]]:
            cur["status"] = b.status

    out = []
    for c in DatabaseConnection.query.order_by(DatabaseConnection.name).all():
        q = Backup.query.filter_by(connection_id=c.id)
        last = q.order_by(Backup.id.desc()).first()
        ok_list = q.filter(Backup.status.in_(DONE)).order_by(Backup.id.desc()).all()
        last_ok = ok_list[0] if ok_list else None

        if not c.enabled:
            state = "paused"
        elif last is None:
            state = "never"
        elif last.status in ("pending", "running"):
            state = "running"
        elif last.status == "failed":
            state = "failed"
        elif last_ok and (now - last_ok.created_at) > STALE_AFTER:
            state = "stale"
        elif last.status == "warning":
            state = "warning"
        else:
            state = "ok"

        bars = []
        for d in days:
            x = cells.get((c.id, d), {"status": None, "n": 0})
            bars.append({"day": d, "status": x["status"], "n": x["n"]})

        out.append({
            "c": c,
            "state": state,
            "last": last,
            "last_ok": last_ok,
            "last_size": _size(last_ok) if last_ok else 0,
            "total": q.count(),
            "size": sum(_size_in(b, root) for b in ok_list),
            "bars": bars,
        })
    return out


def batch_progress():
    """Avance del último lote de respaldos, o None si no hay nada en curso."""
    last = Backup.query.order_by(Backup.id.desc()).first()
    if not last:
        return None
    batch = Backup.query.filter_by(run_id=last.run_id).all()
    active = [b for b in batch if b.status in ("pending", "running")]
    if not active:
        return None
    done = len(batch) - len(active)
    return {"total": len(batch), "done": done,
            "pct": int(done / len(batch) * 100), "active": active}


def dashboard_data():
    now = datetime.now()

    fin = Backup.query.filter(Backup.created_at >= now - timedelta(days=30),
                              Backup.status.in_(FINISHED)).all()
    total30 = len(fin)
    ok30 = sum(b.status != "failed" for b in fin)
    rate = round(ok30 / total30 * 100) if total30 else None
    failed7 = sum(b.status == "failed" and b.created_at >= now - timedelta(days=7) for b in fin)
    durs = [(b.finished_at - b.created_at).total_seconds() for b in fin if b.finished_at]

    all_ok = Backup.query.filter(Backup.status.in_(DONE)).order_by(Backup.id.desc()).all()
    used = sum(_size_in(b, runner.backup_dir()) for b in all_ok)
    used_all = sum(_size(b) for b in all_ok)

    try:
        folder = runner.backup_dir()
        os.makedirs(folder, exist_ok=True)
        du = shutil.disk_usage(folder)
        disk = {"total": du.total, "free": du.free,
                "pct": round((du.total - du.free) / du.total * 100)}
    except Exception:
        disk = None

    next_run = next_in = None
    try:
        next_run = runner.next_auto_run() if runner.scheduler.running else None
        if next_run:
            mins = max(int((next_run - now).total_seconds()) // 60, 0)
            h, m = divmod(mins, 60)
            next_in = f"en {h} h {m} min" if h else f"en {m} min"
    except Exception:
        pass

    dbs = DatabaseConnection.query.all()
    return {
        "dbs_total": len(dbs),
        "dbs_active": sum(1 for d in dbs if d.enabled),
        "servers_total": Server.query.count(),
        "rate": rate, "ok30": ok30, "total30": total30, "failed7": failed7,
        "avg_dur": sum(durs) / len(durs) if durs else None,
        "used": used, "used_all": used_all, "folder_now": runner.backup_dir(), "disk": disk,
        "next_run": next_run, "next_in": next_in,
        "auto_enabled": settings.schedule_enabled(), "auto_times": settings.schedule_times(),
        "last_ok": all_ok[0] if all_ok else None,
        "health": health_data(),
        "progress": batch_progress(),
        "backups": recent(10),
    }
