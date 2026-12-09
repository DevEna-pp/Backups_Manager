from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from crypto import dec

db = SQLAlchemy()


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)

    def set_password(self, p):
        self.password_hash = generate_password_hash(p)

    def check_password(self, p):
        return bool(self.password_hash) and check_password_hash(self.password_hash, p)

    @property
    def needs_password(self):
        """Usuario creado sin contraseña: debe crearla en su primer inicio de sesión."""
        return not self.password_hash


class Server(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    host = db.Column(db.String(120), nullable=False)
    os = db.Column(db.String(10), default="linux")          # linux | windows
    ssh_port = db.Column(db.Integer, default=22)
    ssh_user = db.Column(db.String(80))
    ssh_password_enc = db.Column(db.Text)

    @property
    def ssh_password(self):
        return dec(self.ssh_password_enc)


class DatabaseConnection(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    server_id = db.Column(db.ForeignKey("server.id"), nullable=False)
    server = db.relationship("Server")
    name = db.Column(db.String(80), nullable=False)          # inventario, tickets, bodega, sipag
    mode = db.Column(db.String(20), nullable=False)          # ssh_dump | direct_dump | sqlserver
    database = db.Column(db.String(120), nullable=False)
    db_user = db.Column(db.String(80))
    db_password_enc = db.Column(db.Text)
    structure_only_tables = db.Column(db.String(255), default="")   # "cache,sessions"
    backup_format = db.Column(db.String(10), default="sql")   # SQL Server: sql | bak | both
    db_port = db.Column(db.Integer)                          # vacío = puerto por defecto del motor
    retention_days = db.Column(db.Integer, default=30)
    enabled = db.Column(db.Boolean, default=True)

    @property
    def db_password(self):
        return dec(self.db_password_enc)

    @property
    def wants_sql(self):
        return (self.backup_format or "sql") in ("sql", "both")

    @property
    def wants_bak(self):
        return (self.backup_format or "sql") in ("bak", "both")

    @property
    def port(self):
        """Puerto a usar: el configurado o el estándar del motor (None si es MySQL por SSH sin puerto)."""
        return self.db_port or {"direct_dump": 3306, "sqlserver": 1433}.get(self.mode)

    @property
    def only_structure(self):
        return [t.strip() for t in (self.structure_only_tables or "").split(",") if t.strip()]


class Backup(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    connection_id = db.Column(db.ForeignKey("database_connection.id"), nullable=False)
    connection = db.relationship("DatabaseConnection", backref="backups")
    run_id = db.Column(db.String(36), index=True)
    status = db.Column(db.String(10), default="pending")     # pending|running|success|warning|failed
    files = db.Column(db.JSON, default=list)                 # [{name, path, size}]
    log = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=datetime.now)
    finished_at = db.Column(db.DateTime)


class Setting(db.Model):
    """Ajustes de la app en formato clave/valor (horarios, carpeta de respaldos...)."""
    key = db.Column(db.String(50), primary_key=True)
    value = db.Column(db.Text, nullable=False, default="")
