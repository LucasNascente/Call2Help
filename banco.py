from atexit import register
from contextlib import contextmanager

from flask import current_app, g, has_request_context
from psycopg.rows import tuple_row
from psycopg_pool import ConnectionPool


def configurar_banco(app):
    pool = ConnectionPool(
        conninfo=app.config["DATABASE_DSN"],
        kwargs={"autocommit": True, "connect_timeout": 5},
        min_size=1, max_size=10, timeout=5, open=False,
        check=ConnectionPool.check_connection,
    )
    app.extensions["banco"] = pool
    app.teardown_request(devolver_conexao)
    register(pool.close)


def devolver_conexao(_erro=None):
    conexao = g.pop("conexao", None)
    if conexao is not None:
        current_app.extensions["banco"].putconn(conexao)


@contextmanager
def banco(*, row_factory=tuple_row):
    pool = current_app.extensions["banco"]
    if pool.closed:
        pool.open()
    avulsa = not has_request_context()
    if avulsa:
        conexao = pool.getconn()
    else:
        if "conexao" not in g:
            g.conexao = pool.getconn()
        conexao = g.conexao

    anterior = conexao.row_factory
    try:
        conexao.row_factory = row_factory
        with conexao.transaction():
            yield conexao
    finally:
        conexao.row_factory = anterior
        if avulsa:
            pool.putconn(conexao)
