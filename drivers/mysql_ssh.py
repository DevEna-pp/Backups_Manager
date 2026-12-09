import os
import shlex
import paramiko
from datetime import datetime


def _dump(ssh, c, remoto, extra=""):
    """Ejecuta mysqldump en el servidor. La contraseña va por variable de entorno: no se ve en `ps`."""
    conn = f" --protocol=tcp --host=127.0.0.1 --port={int(c.db_port)}" if c.db_port else ""
    cmd = (f"MYSQL_PWD={shlex.quote(c.db_password)} mysqldump{conn} --user={shlex.quote(c.db_user)} "
           f"--single-transaction --routines --triggers --events --hex-blob{extra} "
           f"{shlex.quote(c.database)} > {shlex.quote(remoto)}")
    _, out, err = ssh.exec_command(cmd)
    rc = out.channel.recv_exit_status()
    return rc, err.read().decode(errors="replace").strip()


def run(c, log, folder):
    s = c.server
    fecha = datetime.now().strftime("%Y-%m-%d_%H-%M")
    archivo = f"backup_{c.name}_{fecha}.sql"
    local = os.path.join(folder, archivo)
    remoto = f"/tmp/{archivo}"

    log(f"Conectando por SSH a {s.host}...")
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(s.host, port=s.ssh_port, username=s.ssh_user, password=s.ssh_password, timeout=15)
    log(f"Conexión SSH establecida ({s.host})", "ok")
    try:
        log(f"Ejecutando mysqldump de {c.database}...")
        rc, msg = _dump(ssh, c, remoto, " --set-gtid-purged=OFF")
        if rc != 0 and "gtid" in msg.lower():
            # El mysqldump de MariaDB no conoce esta opción (la de MySQL sí): se repite sin ella.
            log("Este mysqldump no admite --set-gtid-purged (es de MariaDB); reintentando sin esa opción")
            rc, msg = _dump(ssh, c, remoto)
        if rc != 0:
            raise RuntimeError(f"mysqldump falló: {msg or 'sin mensaje de error'}")
        sftp = ssh.open_sftp()
        try:
            sftp.get(remoto, local)
        finally:
            sftp.close()
    finally:
        try:
            ssh.exec_command(f"rm -f {shlex.quote(remoto)}")
        finally:
            ssh.close()

    size = os.path.getsize(local)
    if not size:
        raise RuntimeError("El archivo descargado está vacío")
    log(f"{archivo} — {size / 1024:.2f} KB", "ok")
    return [{"name": archivo, "path": local, "size": size}]