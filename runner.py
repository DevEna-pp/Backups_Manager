import os
import re
import uuid
import traceback
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from models import db, Backup, DatabaseConnection
import settings
from drivers import mysql_ssh, mysql_direct, sqlserver

DRIVERS = {"ssh_dump": mysql_ssh, "direct_dump": mysql_direct, "sqlserver": sqlserver}
executor = ThreadPoolExecutor(max_workers=1)      # un respaldo a la vez
scheduler = BackgroundScheduler()
STORAGE = settings.DEFAULT_DIR      # carpeta por defecto; la real se lee de Configuración con backup_dir()


def backup_dir():
    """Carpeta raíz de los respaldos según Configuración. Requiere contexto de la app."""
    return settings.backup_dir()


def _safe_name(name):
    """Alias de la base convertido en un nombre de carpeta válido en Windows."""
    return re.sub(r'[<>:"/\\|?*]+', "_", name).strip(" .") or "base"


def _logger(app, backup_id):
    def log(msg, level="info"):
        lines = [l for l in str(msg).strip().splitlines() if l.strip()] or ["(sin detalle)"]
        with app.app_context():
            b = db.session.get(Backup, backup_id)
            t = f"{datetime.now():%H:%M:%S}"
            b.log = (b.log or "") + "".join(f"{t}|{level}|{l}\n" for l in lines)
            db.session.commit()
    return log


def _execute(app, backup_id):
    log = _logger(app, backup_id)
    with app.app_context():
        b = db.session.get(Backup, backup_id)
        b.status = "running"
        db.session.commit()
        c = b.connection
        folder = os.path.join(backup_dir(), _safe_name(c.name))
        os.makedirs(folder, exist_ok=True)
        try:
            result = DRIVERS[c.mode].run(c, log, folder)
            files, warn = result if isinstance(result, tuple) else (result, False)
            b.files, b.status = files, ("warning" if warn else "success")
        except Exception as e:
            log(str(e).strip() or f"{type(e).__name__} (el error no trae mensaje)", "error")
            b.status = "failed"
            app.logger.error(traceback.format_exc())
        b.finished_at = datetime.now()
        db.session.commit()


def enqueue_one(app, connection_id, run_id=None):
    with app.app_context():
        b = Backup(connection_id=connection_id, run_id=run_id or str(uuid.uuid4()))
        db.session.add(b)
        db.session.commit()
        executor.submit(_execute, app, b.id)


def enqueue_all(app, run_id=None):
    run_id = run_id or str(uuid.uuid4())
    with app.app_context():
        ids = [c.id for c in DatabaseConnection.query.filter_by(enabled=True).all()]
    for cid in ids:
        enqueue_one(app, cid, run_id)
    return run_id


def cleanup_old(app):
    """Retención: borra archivos y registros más viejos que retention_days."""
    with app.app_context():
        for c in DatabaseConnection.query.all():
            limite = datetime.now() - timedelta(days=c.retention_days)
            for b in Backup.query.filter(Backup.connection_id == c.id, Backup.created_at < limite):
                for f in b.files or []:
                    if os.path.exists(f["path"]):
                        os.remove(f["path"])
                db.session.delete(b)
        db.session.commit()


def _auto_run(app):
    enqueue_all(app)


def apply_schedule(app):
    """Lee los horarios de Configuración y reprograma los respaldos automáticos al instante."""
    for job in list(scheduler.get_jobs()):
        if job.id.startswith("auto-"):
            scheduler.remove_job(job.id)
    with app.app_context():
        enabled, times = settings.schedule_enabled(), settings.schedule_times()
    if not enabled:
        return []
    for i, hhmm in enumerate(times):
        h, m = hhmm.split(":")
        scheduler.add_job(_auto_run, CronTrigger(hour=int(h), minute=int(m)), args=[app],
                          id=f"auto-{i}", coalesce=True, max_instances=1, misfire_grace_time=900)
    return times


def next_auto_run():
    """Fecha del próximo respaldo automático (hora local, sin zona) o None si no hay ninguno programado."""
    runs = [j.next_run_time for j in scheduler.get_jobs()
            if j.id.startswith("auto-") and getattr(j, "next_run_time", None)]
    return min(runs).replace(tzinfo=None) if runs else None


def start_scheduler(app):
    apply_schedule(app)
    scheduler.add_job(lambda: cleanup_old(app), "cron", hour=4, minute=0, id="cleanup")
    scheduler.start()
