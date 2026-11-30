"""
Conexión a la base de datos de Nova.

Con la variable de entorno DATABASE_URL (Render) usa PostgreSQL; sin ella usa un archivo
SQLite local, para poder probar el proyecto sin instalar nada. Las consultas se escriben
una sola vez con marcadores %s y aquí se adaptan a cada motor.
"""

import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

RUTA_BASE = Path(__file__).parent
URL_BASE_DATOS = os.environ.get("DATABASE_URL", "")
USA_POSTGRES = URL_BASE_DATOS.startswith(("postgres://", "postgresql://"))
RUTA_SQLITE = RUTA_BASE / "nova.db"

if USA_POSTGRES:
    import psycopg
    from psycopg.rows import dict_row


def adaptarSqlite(sql):
    sql = sql.replace("%s", "?")
    sql = sql.replace("SERIAL PRIMARY KEY", "INTEGER PRIMARY KEY AUTOINCREMENT")
    sql = sql.replace("TIMESTAMPTZ", "TEXT")
    return re.sub(r"DEFAULT NOW\(\)", "DEFAULT CURRENT_TIMESTAMP", sql)


def adaptarValor(valor):
    return valor.isoformat(timespec="seconds") if isinstance(valor, datetime) else valor


def convertirFila(fila):
    if fila is None:
        return None
    datos = dict(fila)
    for clave, valor in datos.items():
        if isinstance(valor, str) and clave.endswith("_en") and re.match(r"\d{4}-\d\d-\d\dT", valor):
            datos[clave] = datetime.fromisoformat(valor)
    return datos


@contextmanager
def conectar():
    if USA_POSTGRES:
        with psycopg.connect(URL_BASE_DATOS, row_factory=dict_row) as conexion:
            yield conexion
    else:
        conexion = sqlite3.connect(RUTA_SQLITE)
        conexion.row_factory = sqlite3.Row
        conexion.execute("PRAGMA foreign_keys = ON")
        try:
            yield conexion
            conexion.commit()
        finally:
            conexion.close()


def ejecutar(conexion, sql, parametros=()):
    if USA_POSTGRES:
        return conexion.execute(sql, parametros)
    return conexion.execute(adaptarSqlite(sql), [adaptarValor(valor) for valor in parametros])


def consultarTodos(conexion, sql, parametros=()):
    return [convertirFila(fila) for fila in ejecutar(conexion, sql, parametros).fetchall()]


def consultarUno(conexion, sql, parametros=()):
    return convertirFila(ejecutar(conexion, sql, parametros).fetchone())


def crearEsquema():
    """Ejecuta schema.sql (el DDL). Se llama cada vez que arranca la aplicación."""
    ddl = (RUTA_BASE / "schema.sql").read_text(encoding="utf-8")
    sentencias = [parte.strip() for parte in re.sub(r"--[^\n]*", "", ddl).split(";") if parte.strip()]
    with conectar() as conexion:
        for sentencia in sentencias:
            ejecutar(conexion, sentencia)


def motorActual():
    return "PostgreSQL" if USA_POSTGRES else "SQLite (local)"
