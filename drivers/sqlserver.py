import os
import paramiko
import pymssql
from datetime import datetime, date
from decimal import Decimal


# ──────────────────────────────────────────────────────────────────────────────
#  HELPERS
# ──────────────────────────────────────────────────────────────────────────────

def _valor_mssql(val):
    """Escapa un valor Python a literal SQL compatible con SQL Server."""
    if val is None:
        return "NULL"
    if isinstance(val, bool):
        return "1" if val else "0"
    if isinstance(val, (int, float, Decimal)):
        return str(val)
    if isinstance(val, datetime):
        return f"'{val.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]}'"
    if isinstance(val, date):
        return f"'{val.strftime('%Y-%m-%d')}'"
    if isinstance(val, (bytes, bytearray)):
        return f"0x{bytes(val).hex()}" if len(val) else "0x"
    sanitizado = str(val).replace("'", "''")
    return f"N'{sanitizado}'"


def dump_sqlserver_sql(conn, db_name, ruta_archivo):
    """
    Genera un volcado SQL de una base SQL Server.
    Incluye: tablas (DDL con tipos, PK, defaults), datos (INSERT),
    índices, claves foráneas, restricciones CHECK, vistas y procedimientos.
    Retorna el tamaño del archivo en KB.
    """
    cur = conn.cursor(as_dict=True)

    with open(ruta_archivo, "w", encoding="utf-8", newline="\n") as f:
        # ── Cabecera ──────────────────────────────────────────────────────────
        f.write("-- ============================================================\n")
        f.write(f"-- Respaldo SQL: {db_name}\n")
        f.write(f"-- Generado: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write("-- ============================================================\n\n")
        f.write(f"USE [{db_name}];\nGO\n\n")
        f.write("SET ANSI_NULLS ON;\nSET QUOTED_IDENTIFIER ON;\nSET NOCOUNT ON;\nGO\n\n")

        # ── Listado de tablas ─────────────────────────────────────────────────
        cur.execute("""
            SELECT t.TABLE_NAME
            FROM INFORMATION_SCHEMA.TABLES t
            WHERE t.TABLE_TYPE = 'BASE TABLE'
              AND t.TABLE_CATALOG = DB_NAME()
              AND t.TABLE_NAME NOT LIKE 'sys%'
              AND t.TABLE_NAME NOT LIKE 'MS%'
            ORDER BY t.TABLE_NAME;
        """)
        tablas = [r["TABLE_NAME"] for r in cur.fetchall()]

        for tabla in tablas:
            f.write(f"-- ── Tabla: {tabla} ─────────────────────────────────────\n\n")

            # ── DDL de columnas ───────────────────────────────────────────────
            cur.execute("""
                SELECT c.COLUMN_NAME,
                       c.DATA_TYPE,
                       c.CHARACTER_MAXIMUM_LENGTH,
                       c.NUMERIC_PRECISION,
                       c.NUMERIC_SCALE,
                       c.IS_NULLABLE,
                       c.COLUMN_DEFAULT,
                       COLUMNPROPERTY(OBJECT_ID(c.TABLE_NAME), c.COLUMN_NAME, 'IsIdentity') AS is_identity,
                       IDENT_SEED(c.TABLE_NAME)                                             AS identity_seed,
                       IDENT_INCR(c.TABLE_NAME)                                             AS identity_incr
                FROM INFORMATION_SCHEMA.COLUMNS c
                WHERE c.TABLE_NAME = %s
                ORDER BY c.ORDINAL_POSITION;
            """, (tabla,))
            columnas_info = cur.fetchall()

            # ── Clave primaria ────────────────────────────────────────────────
            cur.execute("""
                SELECT kcu.COLUMN_NAME
                FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc
                         JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE kcu
                              ON tc.CONSTRAINT_NAME = kcu.CONSTRAINT_NAME
                WHERE tc.TABLE_NAME = %s
                  AND tc.CONSTRAINT_TYPE = 'PRIMARY KEY'
                ORDER BY kcu.ORDINAL_POSITION;
            """, (tabla,))
            pk_cols = [r["COLUMN_NAME"] for r in cur.fetchall()]

            columnas_def = []
            nombres_cols = []
            identity_col = None

            for col in columnas_info:
                c_nombre = col["COLUMN_NAME"]
                c_tipo = col["DATA_TYPE"].upper()
                c_long = col["CHARACTER_MAXIMUM_LENGTH"]
                c_prec = col["NUMERIC_PRECISION"]
                c_scale = col["NUMERIC_SCALE"]
                c_nulo = col["IS_NULLABLE"]
                c_default = col["COLUMN_DEFAULT"]
                c_identity = col["is_identity"]
                c_seed = col["identity_seed"]
                c_incr = col["identity_incr"]

                nombres_cols.append(f"[{c_nombre}]")

                if c_tipo in ("VARCHAR", "NVARCHAR", "CHAR", "NCHAR", "VARBINARY", "BINARY"):
                    if c_long == -1:
                        tipo_str = f"{c_tipo}(MAX)"
                    elif c_long:
                        tipo_str = f"{c_tipo}({c_long})"
                    else:
                        tipo_str = c_tipo
                elif c_tipo in ("DECIMAL", "NUMERIC") and c_prec is not None:
                    tipo_str = f"{c_tipo}({c_prec},{c_scale if c_scale is not None else 0})"
                else:
                    tipo_str = c_tipo

                null_str = "NULL" if c_nulo == "YES" else "NOT NULL"
                identity_str = ""
                if c_identity:
                    identity_col = c_nombre
                    seed = int(c_seed) if c_seed else 1
                    incr = int(c_incr) if c_incr else 1
                    identity_str = f" IDENTITY({seed},{incr})"

                default_str = ""
                if c_default and not c_identity:
                    default_str = f" DEFAULT {c_default}"

                columnas_def.append(f"    [{c_nombre}] {tipo_str}{identity_str} {null_str}{default_str}")

            if pk_cols:
                pk_str = ", ".join(f"[{c}]" for c in pk_cols)
                columnas_def.append(f"    CONSTRAINT [PK_{tabla}] PRIMARY KEY CLUSTERED ({pk_str})")

            f.write(f"IF OBJECT_ID(N'[{tabla}]', N'U') IS NOT NULL DROP TABLE [{tabla}];\nGO\n\n")
            f.write(f"CREATE TABLE [{tabla}] (\n" + ",\n".join(columnas_def) + "\n);\nGO\n\n")

            # ── Datos ─────────────────────────────────────────────────────────
            cur2 = conn.cursor()
            cur2.execute(f"SELECT COUNT(*) FROM [{tabla}];")
            total_filas = cur2.fetchone()[0]

            if total_filas > 0:
                if identity_col:
                    f.write(f"SET IDENTITY_INSERT [{tabla}] ON;\nGO\n")

                cols_str = ", ".join(nombres_cols)
                cur2.execute(f"SELECT * FROM [{tabla}];")

                LOTE = 500
                contador = 0
                for fila in cur2:
                    vals = ", ".join(_valor_mssql(v) for v in fila)
                    f.write(f"INSERT INTO [{tabla}] ({cols_str}) VALUES ({vals});\n")
                    contador += 1
                    if contador % LOTE == 0:
                        f.write("GO\n")
                if contador % LOTE != 0:
                    f.write("GO\n")

                if identity_col:
                    f.write(f"SET IDENTITY_INSERT [{tabla}] OFF;\nGO\n")

            cur2.close()
            f.write("\n")

        # ── Índices (no PK) ───────────────────────────────────────────────────
        try:
            cur.execute("""
                SELECT i.name AS index_name,
                       t.name AS table_name,
                       i.is_unique,
                       STRING_AGG(c.name, ', ') WITHIN GROUP (ORDER BY ic.key_ordinal) AS cols
                FROM sys.indexes i
                    JOIN sys.tables t ON i.object_id = t.object_id
                    JOIN sys.index_columns ic ON i.object_id = ic.object_id AND i.index_id = ic.index_id
                    JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id
                WHERE i.is_primary_key = 0 AND i.type > 0 AND t.is_ms_shipped = 0
                GROUP BY i.name, t.name, i.is_unique;
            """)
            indices = cur.fetchall()
            if indices:
                f.write("-- ── Índices ─────────────────────────────────────────────\n\n")
                for idx in indices:
                    unique_str = "UNIQUE " if idx["is_unique"] else ""
                    cols_idx = ", ".join(f"[{x.strip()}]" for x in idx["cols"].split(","))
                    f.write(
                        f"CREATE {unique_str}INDEX [{idx['index_name']}] "
                        f"ON [{idx['table_name']}] ({cols_idx});\nGO\n\n"
                    )
        except Exception as e:  # STRING_AGG requiere SQL Server 2017+
            f.write(f"-- No se pudieron respaldar los índices: {e}\n\n")

        # ── Claves foráneas ───────────────────────────────────────────────────
        cur.execute("""
            SELECT fk.name AS fk_name,
                   tp.name AS parent_table,
                   cp.name AS parent_col,
                   tr.name AS ref_table,
                   cr.name AS ref_col
            FROM sys.foreign_keys fk
                     JOIN sys.foreign_key_columns fkc ON fk.object_id = fkc.constraint_object_id
                     JOIN sys.tables tp ON fkc.parent_object_id = tp.object_id
                     JOIN sys.columns cp
                          ON fkc.parent_object_id = cp.object_id AND fkc.parent_column_id = cp.column_id
                     JOIN sys.tables tr ON fkc.referenced_object_id = tr.object_id
                     JOIN sys.columns cr ON fkc.referenced_object_id = cr.object_id AND
                                            fkc.referenced_column_id = cr.column_id;
        """)
        fks = cur.fetchall()
        if fks:
            f.write("-- ── Claves foráneas ─────────────────────────────────────\n\n")
            for fk in fks:
                f.write(
                    f"ALTER TABLE [{fk['parent_table']}] ADD CONSTRAINT [{fk['fk_name']}] "
                    f"FOREIGN KEY ([{fk['parent_col']}]) REFERENCES [{fk['ref_table']}] ([{fk['ref_col']}]);\nGO\n\n"
                )

        # ── Restricciones CHECK ───────────────────────────────────────────────
        cur.execute("""
            SELECT cc.name AS cc_name, t.name AS table_name, cc.definition
            FROM sys.check_constraints cc
                     JOIN sys.tables t ON cc.parent_object_id = t.object_id
            WHERE t.is_ms_shipped = 0;
        """)
        checks = cur.fetchall()
        if checks:
            f.write("-- ── Restricciones CHECK ─────────────────────────────────\n\n")
            for ck in checks:
                f.write(
                    f"ALTER TABLE [{ck['table_name']}] ADD CONSTRAINT [{ck['cc_name']}] "
                    f"CHECK {ck['definition']};\nGO\n\n"
                )

        # ── Vistas ────────────────────────────────────────────────────────────
        cur.execute("SELECT name FROM sys.views WHERE is_ms_shipped = 0 ORDER BY name;")
        vistas = [r["name"] for r in cur.fetchall()]
        if vistas:
            f.write("-- ── Vistas ──────────────────────────────────────────────\n\n")
            for vista in vistas:
                cur.execute("SELECT OBJECT_DEFINITION(OBJECT_ID(%s)) AS def;", (vista,))
                row = cur.fetchone()
                if row and row["def"]:
                    f.write(f"IF OBJECT_ID(N'[{vista}]', N'V') IS NOT NULL DROP VIEW [{vista}];\nGO\n")
                    f.write(f"{row['def']}\nGO\n\n")

        # ── Procedimientos almacenados ────────────────────────────────────────
        cur.execute("SELECT name FROM sys.procedures WHERE is_ms_shipped = 0 ORDER BY name;")
        procs = [r["name"] for r in cur.fetchall()]
        if procs:
            f.write("-- ── Procedimientos almacenados ──────────────────────────\n\n")
            for proc in procs:
                cur.execute("SELECT OBJECT_DEFINITION(OBJECT_ID(%s)) AS def;", (proc,))
                row = cur.fetchone()
                if row and row["def"]:
                    f.write(f"IF OBJECT_ID(N'[{proc}]', N'P') IS NOT NULL DROP PROCEDURE [{proc}];\nGO\n")
                    f.write(f"{row['def']}\nGO\n\n")

        f.write(f"-- Fin del respaldo SQL: {db_name}\n")

    cur.close()
    return round(os.path.getsize(ruta_archivo) / 1024, 2)


def generar_bak_sqlserver(conn, db_name, host_mssql, user_ssh, pass_ssh,
                          ruta_carpeta_local, fecha, logger_fn, puerto_ssh=22):
    """
    Ejecuta BACKUP DATABASE en el servidor y descarga el .bak por SFTP.
    Retorna (ruta_local_bak, tamaño_mb). Si no se pudo descargar, tamaño = 0.
    """
    nombre_bak = f"backup_{db_name.replace(' ', '_')}_{fecha}.bak"
    ruta_remota_bak = f"C:\\Windows\\Temp\\{nombre_bak}"
    ruta_local_bak = os.path.join(ruta_carpeta_local, nombre_bak)

    cur = conn.cursor()

    logger_fn(f"Ejecutando BACKUP DATABASE en el servidor ({host_mssql})...")
    try:
        cur.execute(f"""
            BACKUP DATABASE [{db_name}]
            TO DISK = N'{ruta_remota_bak}'
            WITH FORMAT, INIT, SKIP, NOREWIND, NOUNLOAD, STATS = 10,
                 NAME = N'{db_name} - Backup Completo';
        """)
        # Consumir los mensajes/resultados pendientes del BACKUP
        while cur.nextset():
            pass
        logger_fn(f"BACKUP DATABASE ejecutado. Descargando {nombre_bak} vía SFTP...")
    except Exception as e:
        logger_fn(f"Error ejecutando BACKUP DATABASE: {e}", "error")
        raise

    ssh_win = None
    sftp_win = None
    try:
        ssh_win = paramiko.SSHClient()
        ssh_win.set_missing_host_key_policy(paramiko.AutoAddPolicy())

        try:
            ssh_win.connect(host_mssql, port=puerto_ssh, username=user_ssh, password=pass_ssh, timeout=30)
        except paramiko.AuthenticationException:
            logger_fn("Autenticación fallida con usuario específico, intentando con Administrator...", "warn")
            ssh_win.connect(host_mssql, port=puerto_ssh, username="Administrator", password=pass_ssh, timeout=30)

        sftp_win = ssh_win.open_sftp()
        ruta_remota_unix = ruta_remota_bak.replace("\\", "/")
        sftp_win.get(ruta_remota_unix, ruta_local_bak)

        # Limpieza remota: se espera a que termine antes de cerrar la conexión
        try:
            _, salida, _ = ssh_win.exec_command(f'del /F /Q "{ruta_remota_bak}"')
            if salida.channel.recv_exit_status() != 0:
                logger_fn(f"No se pudo borrar el .bak del servidor: {ruta_remota_bak}", "warn")
        except Exception as e_del:
            logger_fn(f"No se pudo borrar el .bak del servidor ({ruta_remota_bak}): {e_del}", "warn")

        tamano_mb = round(os.path.getsize(ruta_local_bak) / 1024 / 1024, 2)
        return ruta_local_bak, tamano_mb

    except Exception as e_sftp:
        logger_fn(f"No se pudo descargar el .bak vía SFTP: {e_sftp}", "warn")
        logger_fn(f"El archivo .bak quedó en el servidor en: {ruta_remota_bak}", "warn")
        return ruta_local_bak, 0

    finally:
        if sftp_win:
            sftp_win.close()
        if ssh_win:
            ssh_win.close()


# ──────────────────────────────────────────────────────────────────────────────
#  PUNTO DE ENTRADA DEL DRIVER (lo llama runner.py)
# ──────────────────────────────────────────────────────────────────────────────

def _ssh_precheck(s):
    """Comprueba el SSH ANTES de crear el .bak, para no dejar archivos huérfanos en el servidor."""
    if not s.ssh_user:
        raise RuntimeError("el servidor no tiene usuario SSH configurado (Servidores > Editar)")
    puerto = s.ssh_port or 22
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        try:
            ssh.connect(s.host, port=puerto, username=s.ssh_user, password=s.ssh_password, timeout=15)
        except paramiko.AuthenticationException:
            ssh.connect(s.host, port=puerto, username="Administrator", password=s.ssh_password, timeout=15)
    except Exception as e:
        raise RuntimeError(f"no hay conexión SSH con {s.host}:{puerto} "
                           f"({str(e).strip() or type(e).__name__})") from None
    finally:
        ssh.close()


FORMATOS = {"sql": "solo .sql", "bak": "solo .bak", "both": ".sql y .bak"}


def run(c, log, folder):
    s = c.server
    fecha = datetime.now().strftime("%Y-%m-%d_%H-%M")
    quiere_sql, quiere_bak = c.wants_sql, c.wants_bak
    log(f"Formato configurado: {FORMATOS.get(c.backup_format or 'sql')}")

    warn = False
    # Si se pidió el .bak, se verifica el SSH antes de tocar el servidor.
    if quiere_bak:
        try:
            _ssh_precheck(s)
        except Exception as e:
            if not quiere_sql:
                raise RuntimeError(f"No se puede generar el .bak: {e}") from None
            log(f"Se omite el .bak: {e}", "warn")
            quiere_bak, warn = False, True

    log(f"Conectando a SQL Server en {s.host}:{c.port}...")
    conn = pymssql.connect(
        server=s.host,
        port=str(c.port),
        user=c.db_user,
        password=c.db_password,
        database=c.database,
        autocommit=True,
        timeout=0,          # sin límite: BACKUP DATABASE puede tardar
        login_timeout=15,
    )
    log("Conexión a SQL Server establecida", "ok")

    files = []
    try:
        # ── .sql ──────────────────────────────────────────────────────────────
        if quiere_sql:
            sql_name = f"backup_{c.name}_{fecha}.sql"
            sql_path = os.path.join(folder, sql_name)
            log("Generando volcado .sql (estructura + datos + objetos)...")
            kb = dump_sqlserver_sql(conn, c.database, sql_path)
            log(f"{sql_name} — {kb} KB", "ok")
            files.append({"name": sql_name, "path": sql_path, "size": os.path.getsize(sql_path)})

        # ── .bak nativo ───────────────────────────────────────────────────────
        if quiere_bak:
            log("Generando .bak nativo con BACKUP DATABASE...")
            try:
                ruta_bak, mb = generar_bak_sqlserver(
                    conn, c.database, s.host, s.ssh_user, s.ssh_password, folder, fecha, log,
                    puerto_ssh=s.ssh_port or 22,
                )
                if mb > 0:
                    log(f"{os.path.basename(ruta_bak)} — {mb} MB", "ok")
                    files.append({"name": os.path.basename(ruta_bak),
                                  "path": ruta_bak,
                                  "size": os.path.getsize(ruta_bak)})
                else:
                    msg = "El .bak se generó pero no se pudo descargar; quedó en C:\\Windows\\Temp del servidor"
                    if not quiere_sql:
                        raise RuntimeError(msg)
                    log(msg, "warn")
                    warn = True
            except Exception as e_bak:
                if not quiere_sql:
                    raise                      # sin .sql de respaldo, esto sí es un fallo
                log(f"Error generando .bak: {e_bak}", "error")
                warn = True                    # el .sql sí se generó, no es un fallo total
    finally:
        conn.close()

    return files, warn
