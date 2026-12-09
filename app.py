import os
import click
from dotenv import load_dotenv
load_dotenv()

from flask import Flask, render_template, request, redirect, url_for, send_file, flash, abort, session
from flask_login import LoginManager, login_user, logout_user, login_required
from markupsafe import escape
from sqlalchemy import func

from models import db, User, Server, DatabaseConnection, Backup
from crypto import enc
from ui import init_ui
import stats
import runner
import settings


# ── Pruebas de conexión ───────────────────────────────────────────────────────

def test_connection(c):
    s = c.server
    if c.mode == "ssh_dump":
        import paramiko, shlex
        ssh = paramiko.SSHClient()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        ssh.connect(s.host, port=s.ssh_port, username=s.ssh_user,
                    password=s.ssh_password, timeout=10)
        try:
            conn = f"--protocol=tcp -h 127.0.0.1 -P {int(c.db_port)} " if c.db_port else ""
            cmd = (f"MYSQL_PWD={shlex.quote(c.db_password)} mysql {conn}-u {shlex.quote(c.db_user)} "
                   f"-e 'SELECT 1' {shlex.quote(c.database)}")
            _, out, err = ssh.exec_command(cmd)
            if out.channel.recv_exit_status() != 0:
                raise RuntimeError(err.read().decode().strip() or "MySQL rechazó la conexión")
        finally:
            ssh.close()
        return "SSH y MySQL correctos"
    if c.mode == "direct_dump":
        import pymysql
        pymysql.connect(host=s.host, port=int(c.port), user=c.db_user, password=c.db_password,
                        database=c.database, connect_timeout=10,
                        read_timeout=10, write_timeout=10).close()
        return "Conexión MySQL/MariaDB correcta"
    import pymssql
    pymssql.connect(server=s.host, port=str(c.port), user=c.db_user, password=c.db_password,
                    database=c.database, login_timeout=10).close()
    return "Conexión SQL Server correcta"


def _port(v):
    """Devuelve el puerto como entero, o None si viene vacío. Lanza ValueError si no es válido."""
    v = (v or "").strip()
    if not v:
        return None
    p = int(v)
    if not 1 <= p <= 65535:
        raise ValueError(v)
    return p


def _fmt(v):
    """Formato de respaldo de SQL Server: solo .sql, solo .bak o ambos."""
    return v if v in ("sql", "bak", "both") else "sql"


def _err(e):
    return str(e).strip() or f"{type(e).__name__} (el error no trae mensaje)"


def test_server(s):
    """Devuelve una lista de (ok, texto) con cada comprobación hecha al servidor."""
    import socket
    results = []

    if s.ssh_user:
        try:
            import paramiko
            ssh = paramiko.SSHClient()
            ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            ssh.connect(s.host, port=s.ssh_port, username=s.ssh_user, password=s.ssh_password,
                        timeout=10, banner_timeout=10, auth_timeout=10)
            ssh.close()
            results.append((True, f"SSH correcto (puerto {s.ssh_port})"))
        except Exception as e:
            results.append((False, f"SSH falló: {_err(e)[:160]}"))

    labels = {"direct_dump": "MySQL/MariaDB", "sqlserver": "SQL Server"}
    checks = sorted({(d.mode, d.port) for d in DatabaseConnection.query.filter_by(server_id=s.id)
                     if d.mode in labels})
    for mode, port in checks:
        label = labels[mode]
        try:
            socket.create_connection((s.host, port), timeout=5).close()
            results.append((True, f"{label}: puerto {port} abierto"))
        except OSError:
            results.append((False, f"{label}: puerto {port} cerrado o bloqueado por el firewall"))

    if not results:
        results.append((False, "No hay nada que probar: el servidor no tiene SSH ni bases por conexión directa"))
    return results


def create_app():
    app = Flask(__name__)
    app.config.update(SECRET_KEY=os.environ["SECRET_KEY"],
                      SQLALCHEMY_DATABASE_URI="sqlite:///backups.db")
    db.init_app(app)
    init_ui(app)

    lm = LoginManager(app)
    lm.login_view = "login"
    lm.user_loader(lambda uid: db.session.get(User, int(uid)))

    with app.app_context():
        db.create_all()
        # Migración: las bases creadas antes de existir el puerto no tienen esa columna.
        from sqlalchemy import inspect, text
        have = [c["name"] for c in inspect(db.engine).get_columns("database_connection")]
        for col, ddl in (("db_port", "INTEGER"), ("backup_format", "VARCHAR(10) DEFAULT 'sql'")):
            if col not in have:
                db.session.execute(text(f"ALTER TABLE database_connection ADD COLUMN {col} {ddl}"))
        db.session.commit()

    # ── Comandos CLI ──────────────────────────────────────────────────────────
    @app.cli.command("create-user")
    def create_user():
        import getpass
        email = input("Email: ")
        u = User(email=email)
        u.set_password(getpass.getpass("Password: "))
        db.session.add(u)
        db.session.commit()
        print("Usuario creado")

    @app.cli.command("invite-user")
    @click.argument("emails", nargs=-1, required=True)
    def invite_user(emails):
        """Crea usuarios sin contraseña: la crean ellos en su primer inicio de sesión."""
        for email in emails:
            email = email.strip().lower()
            if User.query.filter(func.lower(User.email) == email).first():
                print(f"{email}: ya existe, no se toca.")
                continue
            db.session.add(User(email=email, password_hash=""))
            print(f"{email}: creado (definirá su contraseña al entrar).")
        db.session.commit()

    @app.cli.command("seed")
    def seed():
        """Crea los 3 servidores y 4 bases de la infraestructura (solo la primera vez)."""
        import getpass

        def ask(label, env=None):
            return (env and os.environ.get(env)) or getpass.getpass(f"{label}: ")

        if Server.query.count():
            print("Ya hay servidores registrados, no se hace nada.")
            return

        print("Ingresa las contraseñas (no se muestran en pantalla):")
        ub_ssh = ask("Ubuntu · SSH (usuario glpi)")
        ub_db = ask("Ubuntu · MySQL (usuario tickets)")
        bod_db = ask("Bodega · MariaDB (usuario externo)")
        sip_db = ask("SIPAG · SQL Server (usuario user_backup)")
        sip_ssh = ask("SIPAG · SSH (usuario Administrador)")

        ubuntu = Server(name="Ubuntu", host="172.100.11.4", os="linux",
                        ssh_port=22, ssh_user="glpi", ssh_password_enc=enc(ub_ssh))
        bodega = Server(name="Windows · Bodega", host="172.100.11.2", os="windows")
        sipag = Server(name="Windows · SIPAG", host="172.100.11.3", os="windows",
                       ssh_port=22, ssh_user="Administrador", ssh_password_enc=enc(sip_ssh))
        db.session.add_all([ubuntu, bodega, sipag])
        db.session.flush()

        db.session.add_all([
            DatabaseConnection(server_id=ubuntu.id, name="inventario", mode="ssh_dump",
                               database="snipeit_db", db_user="tickets",
                               db_password_enc=enc(ub_db)),
            DatabaseConnection(server_id=ubuntu.id, name="tickets", mode="ssh_dump",
                               database="tickets", db_user="tickets",
                               db_password_enc=enc(ub_db)),
            DatabaseConnection(server_id=bodega.id, name="bodega", mode="direct_dump",
                               database="bodega", db_user="externo",
                               db_password_enc=enc(bod_db),
                               structure_only_tables="cache"),
            DatabaseConnection(server_id=sipag.id, name="sipag", mode="sqlserver",
                               database="SIPAG-ENA_2", db_user="user_backup", db_port=14222,
                               db_password_enc=enc(sip_db)),
        ])
        db.session.commit()
        print("✓ 3 servidores y 4 bases creados")

    @app.cli.command("reset-passwords")
    def reset_passwords():
        """Vuelve a escribir las contraseñas guardadas (sirve si cambió la FERNET_KEY)."""
        import getpass
        print("Escribe la contraseña de cada elemento. Enter la deja como está.")
        for s in Server.query.order_by(Server.name):
            if s.ssh_user:
                p = getpass.getpass(f"SSH · {s.name} ({s.ssh_user}@{s.host}): ")
                if p:
                    s.ssh_password_enc = enc(p)
        for c in DatabaseConnection.query.order_by(DatabaseConnection.name):
            p = getpass.getpass(f"Base · {c.name} (usuario {c.db_user}): ")
            if p:
                c.db_password_enc = enc(p)
        db.session.commit()
        print("✓ Contraseñas actualizadas")

    # ── Auth ──────────────────────────────────────────────────────────────────
    @app.route("/login", methods=["GET", "POST"])
    def login():
        # Paso 1: solo el correo. Paso 2: la contraseña (o crearla si es su primer acceso).
        email = ""
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            u = User.query.filter(func.lower(User.email) == email).first()
            if not u:
                flash("No existe un usuario con ese correo.")
                return render_template("login.html", email=email, step=1)
            if u.needs_password:
                session["setup_uid"] = u.id
                return redirect(url_for("first_password", next=request.args.get("next")))
            if "password" not in request.form:
                return render_template("login.html", email=u.email, step=2)
            if u.check_password(request.form["password"]):
                login_user(u)
                return redirect(request.args.get("next") or url_for("dashboard"))
            flash("La contraseña no es correcta.")
            return render_template("login.html", email=u.email, step=2)
        return render_template("login.html", email=email, step=1)

    @app.route("/primer-acceso", methods=["GET", "POST"])
    def first_password():
        u = db.session.get(User, session.get("setup_uid") or 0)
        if not u or not u.needs_password:
            session.pop("setup_uid", None)
            return redirect(url_for("login"))
        if request.method == "POST":
            p1, p2 = request.form.get("password", ""), request.form.get("password2", "")
            if len(p1) < 8:
                flash("La contraseña debe tener al menos 8 caracteres.")
            elif p1 != p2:
                flash("Las contraseñas no coinciden.")
            else:
                u.set_password(p1)
                db.session.commit()
                session.pop("setup_uid", None)
                login_user(u)
                return redirect(request.args.get("next") or url_for("dashboard"))
        return render_template("first_password.html", email=u.email)

    @app.route("/logout")
    def logout():
        logout_user()
        return redirect(url_for("login"))

    # ── Dashboard ─────────────────────────────────────────────────────────────
    @app.route("/")
    @login_required
    def dashboard():
        return render_template("dashboard.html", **stats.dashboard_data())

    @app.route("/partials/health")
    @login_required
    def partial_health():
        return render_template("partials/_health.html",
                               health=stats.health_data(), progress=stats.batch_progress())

    @app.route("/partials/runs")
    @login_required
    def partial_runs():
        return render_template("partials/_runs.html", backups=stats.recent(10))

    # ── Historial ─────────────────────────────────────────────────────────────
    @app.route("/history")
    @login_required
    def history():
        cid = request.args.get("db", type=int)
        st = request.args.get("status") or None
        q = Backup.query.order_by(Backup.id.desc())
        if cid:
            q = q.filter_by(connection_id=cid)
        if st:
            q = q.filter_by(status=st)
        p = q.paginate(page=request.args.get("page", 1, type=int), per_page=20, error_out=False)
        return render_template("history.html", p=p, cid=cid, st=st,
                               dbs=DatabaseConnection.query.order_by(DatabaseConnection.name).all())

    # ── Acciones de respaldo ──────────────────────────────────────────────────
    @app.post("/backups/run-all")
    @login_required
    def run_all():
        runner.enqueue_all(app)
        flash("Respaldo de todas las bases en cola.")
        return redirect(url_for("dashboard"))

    @app.post("/backups/run/<int:cid>")
    @login_required
    def run_one(cid):
        c = db.get_or_404(DatabaseConnection, cid)
        runner.enqueue_one(app, cid)
        flash(f"Respaldo de {c.name} en cola.")
        return redirect(request.referrer or url_for("dashboard"))

    @app.route("/backups/<int:bid>")
    @login_required
    def backup_detail(bid):
        b = db.get_or_404(Backup, bid)
        return render_template("backup_detail.html", b=b, lines=_log_lines(b))

    @app.route("/backups/<int:bid>/panel")      # lo consulta HTMX mientras corre
    @login_required
    def backup_panel(bid):
        b = db.get_or_404(Backup, bid)
        return render_template("partials/_detail.html", b=b, lines=_log_lines(b))

    @app.route("/backups/<int:bid>/download/<int:idx>")
    @login_required
    def download(bid, idx):
        b = db.get_or_404(Backup, bid)
        try:
            f = b.files[idx]
        except (IndexError, TypeError):
            abort(404)
        return send_file(f["path"], as_attachment=True, download_name=f["name"])

    # ── Configuración ─────────────────────────────────────────────────────────
    @app.route("/settings")
    @login_required
    def settings_page():
        import shutil
        folder = settings.backup_dir()
        try:
            du = shutil.disk_usage(folder if os.path.isdir(folder) else os.path.dirname(folder) or folder)
            disk = {"free": du.free, "total": du.total}
        except Exception:
            disk = None
        sql_dbs = DatabaseConnection.query.filter_by(mode="sqlserver").order_by(DatabaseConnection.name).all()
        subfolders = [runner._safe_name(c.name) for c in DatabaseConnection.query.order_by(DatabaseConnection.name).all()]
        return render_template(
            "settings.html",
            auto_enabled=settings.schedule_enabled(), times=settings.schedule_times(),
            next_run=runner.next_auto_run() if runner.scheduler.running else None,
            scheduler_on=runner.scheduler.running,
            folder=folder, folder_custom=settings.get("backup_dir").strip(),
            default_dir=settings.DEFAULT_DIR, disk=disk, sql_dbs=sql_dbs, subfolders=subfolders)

    @app.post("/settings/schedule")
    @login_required
    def settings_schedule():
        enabled = bool(request.form.get("enabled"))
        try:
            times = settings.parse_times(request.form.getlist("times"))
        except ValueError as e:
            flash(str(e), "error")
            return redirect(url_for("settings_page"))
        if enabled and not times:
            flash("Agrega al menos una hora, o desactiva los respaldos automáticos.", "error")
            return redirect(url_for("settings_page"))
        settings.put("schedule_enabled", "1" if enabled else "0")
        settings.put("schedule_times", ",".join(times))
        runner.apply_schedule(app)
        if enabled:
            flash(f"Horarios guardados: {len(times)} respaldo{'s' if len(times) != 1 else ''} por día ({', '.join(times)}).")
        else:
            flash("Respaldos automáticos desactivados.")
        return redirect(url_for("settings_page"))

    @app.post("/settings/folder")
    @login_required
    def settings_folder():
        if request.form.get("reset"):
            settings.put("backup_dir", "")
            flash("Se volvió a la carpeta por defecto.")
        else:
            try:
                path = settings.validate_dir(request.form.get("path"))
            except ValueError as e:
                flash(str(e), "error")
                return redirect(url_for("settings_page"))
            settings.put("backup_dir", path)
            flash(f"Los nuevos respaldos se guardarán en {path}")
        return redirect(url_for("settings_page"))

    @app.post("/settings/formats")
    @login_required
    def settings_formats():
        changed = 0
        for d in DatabaseConnection.query.filter_by(mode="sqlserver"):
            v = request.form.get(f"fmt_{d.id}")
            if v in ("sql", "bak", "both") and v != d.backup_format:
                d.backup_format = v
                changed += 1
                if v in ("bak", "both") and not d.server.ssh_user:
                    flash(f"{d.name}: el servidor {d.server.name} no tiene usuario SSH. "
                          f"Configúralo en Servidores o el .bak no se podrá descargar.", "error")
        db.session.commit()
        flash("Formato de SQL Server guardado." if changed else "No hubo cambios en los formatos.")
        return redirect(url_for("settings_page"))

    # ── Servidores ────────────────────────────────────────────────────────────
    @app.route("/servers", methods=["GET", "POST"])
    @login_required
    def servers():
        if request.method == "POST":
            f = request.form
            db.session.add(Server(
                name=f["name"], host=f["host"], os=f["os"],
                ssh_port=int(f.get("ssh_port") or 22),
                ssh_user=f.get("ssh_user") or None,
                ssh_password_enc=enc(f.get("ssh_password")),
            ))
            db.session.commit()
            flash("Servidor agregado.")
            return redirect(url_for("servers"))
        dbs_by = {}
        for d in DatabaseConnection.query.order_by(DatabaseConnection.name).all():
            dbs_by.setdefault(d.server_id, []).append(d)
        return render_template("servers.html", dbs_by=dbs_by,
                               servers=Server.query.order_by(Server.name).all())

    @app.post("/servers/<int:sid>/test")
    @login_required
    def server_test(sid):
        from markupsafe import escape
        s = db.get_or_404(Server, sid)
        items = "".join(
            f'<li class="{"text-emerald-400" if ok else "text-red-400"}">{"✓" if ok else "✗"} {escape(t)}</li>'
            for ok, t in test_server(s))
        return f'<ul class="space-y-1">{items}</ul>'

    @app.post("/servers/<int:sid>/edit")
    @login_required
    def server_edit(sid):
        s = db.get_or_404(Server, sid)
        f = request.form
        s.name = f["name"]
        s.host = f["host"]
        s.os = f["os"]
        s.ssh_port = int(f.get("ssh_port") or 22)
        s.ssh_user = f.get("ssh_user") or None
        if f.get("ssh_password"):               # vacío = conservar la contraseña actual
            s.ssh_password_enc = enc(f["ssh_password"])
        db.session.commit()
        flash(f"Servidor {s.name} actualizado.")
        return redirect(url_for("servers"))

    @app.post("/servers/<int:sid>/delete")
    @login_required
    def server_delete(sid):
        s = db.get_or_404(Server, sid)
        if DatabaseConnection.query.filter_by(server_id=sid).count():
            flash("Primero elimina las bases de datos de ese servidor.", "error")
        else:
            db.session.delete(s)
            db.session.commit()
            flash("Servidor eliminado.")
        return redirect(url_for("servers"))

    # ── Bases de datos ────────────────────────────────────────────────────────
    @app.route("/databases", methods=["GET", "POST"])
    @login_required
    def databases():
        if request.method == "POST":
            f = request.form
            try:
                port = _port(f.get("db_port"))
            except ValueError:
                flash("El puerto debe ser un número entre 1 y 65535.", "error")
                return redirect(url_for("databases"))
            db.session.add(DatabaseConnection(
                server_id=int(f["server_id"]), name=f["name"], mode=f["mode"],
                database=f["database"], db_user=f["db_user"], db_port=port,
                backup_format=_fmt(f.get("backup_format")),
                db_password_enc=enc(f["db_password"]),
                structure_only_tables=f.get("structure_only_tables", ""),
                retention_days=int(f.get("retention_days") or 30),
            ))
            db.session.commit()
            flash("Base de datos agregada.")
            return redirect(url_for("databases"))
        return render_template("databases.html", health=stats.health_data(),
                               servers=Server.query.order_by(Server.name).all())

    @app.post("/databases/<int:cid>/edit")
    @login_required
    def database_edit(cid):
        c = db.get_or_404(DatabaseConnection, cid)
        f = request.form
        try:
            port = _port(f.get("db_port"))
        except ValueError:
            flash("El puerto debe ser un número entre 1 y 65535.", "error")
            return redirect(url_for("databases"))
        c.name = f["name"]
        c.database = f["database"]
        c.db_user = f["db_user"]
        c.db_port = port
        if c.mode == "sqlserver":
            c.backup_format = _fmt(f.get("backup_format"))
        c.structure_only_tables = f.get("structure_only_tables", "")
        c.retention_days = int(f.get("retention_days") or 30)
        if f.get("db_password"):                # vacío = conservar la contraseña actual
            c.db_password_enc = enc(f["db_password"])
        db.session.commit()
        flash(f"Base {c.name} actualizada.")
        return redirect(url_for("databases"))

    @app.post("/databases/<int:cid>/toggle")
    @login_required
    def database_toggle(cid):
        c = db.get_or_404(DatabaseConnection, cid)
        c.enabled = not c.enabled
        db.session.commit()
        flash(f"{c.name} {'activada' if c.enabled else 'pausada'}.")
        return redirect(url_for("databases"))

    @app.post("/databases/<int:cid>/delete")
    @login_required
    def database_delete(cid):
        c = db.get_or_404(DatabaseConnection, cid)
        for b in Backup.query.filter_by(connection_id=cid):
            for f in b.files or []:
                if os.path.exists(f["path"]):
                    os.remove(f["path"])
            db.session.delete(b)
        db.session.delete(c)
        db.session.commit()
        flash("Base de datos eliminada junto con sus respaldos.")
        return redirect(url_for("databases"))

    @app.post("/databases/<int:cid>/test")
    @login_required
    def database_test(cid):
        c = db.get_or_404(DatabaseConnection, cid)
        try:
            return f'<span class="text-emerald-400">{test_connection(c)}</span>'
        except Exception as e:
            return f'<span class="text-red-400">{escape(_err(e)[:200])}</span>'

    return app


def _log_lines(b):
    return [l.split("|", 2) for l in (b.log or "").splitlines() if l.count("|") >= 2]


app = create_app()

if __name__ == "__main__":
    runner.start_scheduler(app)
    from waitress import serve
    serve(app, host="0.0.0.0", port=8000, threads=4)
