import os
import pymysql
import pymysql.cursors
from datetime import datetime, date, timedelta
from decimal import Decimal


# ──────────────────────────────────────────────────────────────────────────────
#  HELPERS
# ──────────────────────────────────────────────────────────────────────────────

def _valor_mysql(val):
    """Escapa un valor Python a literal SQL compatible con MySQL/MariaDB."""
    if val is None:
        return "NULL"
    if isinstance(val, bool):
        return "1" if val else "0"
    if isinstance(val, (int, float, Decimal)):
        return str(val)
    if isinstance(val, datetime):
        return f"'{val.strftime('%Y-%m-%d %H:%M:%S')}'"
    if isinstance(val, date):
        return f"'{val.strftime('%Y-%m-%d')}'"
    if isinstance(val, timedelta):  # columnas TIME
        total = int(val.total_seconds())
        signo = "-" if total < 0 else ""
        total = abs(total)
        return f"'{signo}{total // 3600:02d}:{(total % 3600) // 60:02d}:{total % 60:02d}'"
    if isinstance(val, (bytes, bytearray)):
        return f"0x{bytes(val).hex()}" if len(val) else "''"
    sanitizado = (str(val)
                  .replace("\\", "\\\\")
                  .replace("'", "\\'")
                  .replace("\n", "\\n")
                  .replace("\r", "\\r")
                  .replace("\x00", "\\0")
                  .replace("\x1a", "\\Z"))
    return f"'{sanitizado}'"


def dump_mysql_completo(conn, db_name, ruta_archivo, tablas_excluir=None, tablas_vacias=None):
    """
    Genera un volcado SQL completo y restaurable de una base MySQL/MariaDB.

    tablas_excluir: tablas que no se respaldan (ni estructura ni datos)
    tablas_vacias : tablas que se respaldan solo con estructura (sin datos)

    Los datos se leen en streaming (SSCursor), así que no cargan la tabla completa en RAM.
    Retorna el tamaño del archivo en KB.
    """
    tablas_excluir = tablas_excluir or []
    tablas_vacias = tablas_vacias or []

    cursor = conn.cursor()

    with open(ruta_archivo, "w", encoding="utf-8", newline="\n") as f:
        # ── Cabecera ──────────────────────────────────────────────────────────
        f.write("-- ============================================================\n")
        f.write(f"-- Respaldo: {db_name}\n")
        f.write(f"-- Generado: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        if tablas_excluir:
            f.write(f"-- Tablas completamente excluidas: {', '.join(tablas_excluir)}\n")
        if tablas_vacias:
            f.write(f"-- Tablas exportadas solo estructura (sin datos): {', '.join(tablas_vacias)}\n")
        f.write("-- ============================================================\n\n")
        f.write("SET NAMES utf8mb4;\n")
        f.write("SET character_set_client = utf8mb4;\n")
        f.write("SET FOREIGN_KEY_CHECKS = 0;\n")
        f.write("SET SQL_MODE = 'NO_AUTO_VALUE_ON_ZERO';\n\n")
        f.write(f"CREATE DATABASE IF NOT EXISTS `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;\n")
        f.write(f"USE `{db_name}`;\n\n")

        # ── Tablas ────────────────────────────────────────────────────────────
        cursor.execute("SHOW FULL TABLES WHERE Table_type = 'BASE TABLE';")
        todas_tablas = [row[0] for row in cursor.fetchall()]
        tablas = [t for t in todas_tablas if t not in tablas_excluir]

        for tabla in tablas:
            cursor.execute(f"SHOW CREATE TABLE `{tabla}`;")
            ddl = cursor.fetchone()[1]
            f.write(f"-- Tabla: {tabla}\n")
            f.write(f"DROP TABLE IF EXISTS `{tabla}`;\n")
            f.write(f"{ddl};\n\n")

            if tabla in tablas_vacias:
                f.write(f"-- Tabla {tabla} exportada SIN DATOS (solo estructura)\n\n")
                continue

            cursor.execute(f"SELECT COUNT(*) FROM `{tabla}`;")
            total_filas = cursor.fetchone()[0]
            if total_filas == 0:
                f.write(f"-- Tabla {tabla} está vacía\n\n")
                continue

            cursor.execute(f"SHOW COLUMNS FROM `{tabla}`;")
            cols_str = ", ".join(f"`{c[0]}`" for c in cursor.fetchall())

            f.write(f"LOCK TABLES `{tabla}` WRITE;\n")
            f.write(f"ALTER TABLE `{tabla}` DISABLE KEYS;\n")

            # Cursor de streaming: lee fila a fila sin cargar todo en memoria
            LOTE = 500
            cur_data = conn.cursor(pymysql.cursors.SSCursor)
            try:
                cur_data.execute(f"SELECT * FROM `{tabla}`;")
                while True:
                    bloque = cur_data.fetchmany(LOTE)
                    if not bloque:
                        break
                    f.write(f"INSERT INTO `{tabla}` ({cols_str}) VALUES\n")
                    lineas = []
                    for fila in bloque:
                        vals = ", ".join(_valor_mysql(v) for v in fila)
                        lineas.append(f"  ({vals})")
                    f.write(",\n".join(lineas) + ";\n")
            finally:
                cur_data.close()

            f.write(f"ALTER TABLE `{tabla}` ENABLE KEYS;\n")
            f.write("UNLOCK TABLES;\n\n")

        # ── Vistas ────────────────────────────────────────────────────────────
        cursor.execute("SHOW FULL TABLES WHERE Table_type = 'VIEW';")
        vistas = [row[0] for row in cursor.fetchall()]
        if vistas:
            f.write("-- ── Vistas ──────────────────────────────────────────────\n\n")
        for vista in vistas:
            if vista in tablas_excluir:
                continue
            cursor.execute(f"SHOW CREATE VIEW `{vista}`;")
            ddl_vista = cursor.fetchone()[1]
            f.write(f"DROP VIEW IF EXISTS `{vista}`;\n")
            f.write(f"{ddl_vista};\n\n")

        # ── Procedimientos y funciones almacenadas ────────────────────────────
        for tipo in ("PROCEDURE", "FUNCTION"):
            try:
                cursor.execute(f"SHOW {tipo} STATUS WHERE Db = %s;", (db_name,))
                nombres = [row[1] for row in cursor.fetchall()]
                bloques = []
                for nombre in nombres:
                    cursor.execute(f"SHOW CREATE {tipo} `{nombre}`;")
                    fila = cursor.fetchone()
                    if fila and fila[2]:  # None si el usuario no tiene permiso
                        bloques.append((nombre, fila[2]))
                if bloques:
                    f.write("DELIMITER //\n")
                    f.write(f"-- ── {tipo} almacenados ────────────────────────────\n\n")
                    for nombre, ddl in bloques:
                        f.write(f"DROP {tipo} IF EXISTS `{nombre}` //\n")
                        f.write(f"{ddl} //\n\n")
                    f.write("DELIMITER ;\n\n")
            except Exception as e:
                f.write(f"-- No se pudieron respaldar los {tipo}: {e}\n\n")

        # ── Triggers ──────────────────────────────────────────────────────────
        try:
            cursor.execute(f"SHOW TRIGGERS FROM `{db_name}`;")
            nombres_trig = [t[0] for t in cursor.fetchall()]
            bloques = []
            for nombre in nombres_trig:
                cursor.execute(f"SHOW CREATE TRIGGER `{nombre}`;")
                fila = cursor.fetchone()
                if fila and fila[2]:
                    bloques.append((nombre, fila[2]))
            if bloques:
                f.write("DELIMITER //\n")
                f.write("-- ── Triggers ────────────────────────────────────────────\n\n")
                for nombre, ddl in bloques:
                    f.write(f"DROP TRIGGER IF EXISTS `{nombre}` //\n")
                    f.write(f"{ddl} //\n\n")
                f.write("DELIMITER ;\n\n")
        except Exception as e:
            f.write(f"-- No se pudieron respaldar los triggers: {e}\n\n")

        # ── Pie ───────────────────────────────────────────────────────────────
        f.write("SET FOREIGN_KEY_CHECKS = 1;\n")
        f.write(f"-- Fin del respaldo: {db_name}\n")

    cursor.close()
    return round(os.path.getsize(ruta_archivo) / 1024, 2)


# ──────────────────────────────────────────────────────────────────────────────
#  PUNTO DE ENTRADA DEL DRIVER (lo llama runner.py)
# ──────────────────────────────────────────────────────────────────────────────

def run(c, log, folder):
    s = c.server
    log(f"Conectando a MariaDB/MySQL en {s.host}:{c.port}...")
    conn = pymysql.connect(
        host=s.host,
        port=int(c.port),
        user=c.db_user,
        password=c.db_password,
        database=c.database,
        charset="utf8mb4",
        connect_timeout=30,
        read_timeout=3600,
        write_timeout=3600,
    )
    log("Conexión establecida", "ok")

    try:
        archivo = f"backup_{c.name}_{datetime.now():%Y-%m-%d_%H-%M}.sql"
        local = os.path.join(folder, archivo)

        solo_estructura = c.only_structure
        log(f"Volcando {c.database} (solo estructura: {', '.join(solo_estructura) or 'ninguna'})...")

        kb = dump_mysql_completo(conn, c.database, local, tablas_vacias=solo_estructura)
    finally:
        conn.close()

    size = os.path.getsize(local)
    if not size:
        raise RuntimeError("El archivo generado está vacío")

    log(f"{archivo} — {kb} KB", "ok")
    return [{"name": archivo, "path": local, "size": size}]