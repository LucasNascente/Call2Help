import os
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from werkzeug.security import generate_password_hash

from app import criar_app
from migrar import migrar


SENHA = "ChaveDeTeste#812"


def pytest_sessionstart(session):
    if not session.config.option.collectonly and not (os.getenv("CALL2HELP_TEST_DSN") or "").strip():
        raise pytest.UsageError("Defina CALL2HELP_TEST_DSN para executar os testes de integração.")


@pytest.fixture
def sistema(tmp_path):
    dsn = os.environ["CALL2HELP_TEST_DSN"]
    schema = "teste_call2help_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True, connect_timeout=5) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        isolado = make_conninfo(dsn, options=f"-c search_path={schema}")
        app = criar_app({"TESTING": True, "SECRET_KEY": "teste-local", "DATABASE_DSN": isolado, "ARQUIVOS_DIR": tmp_path / "arquivos"})
        try:
            with psycopg.connect(isolado, autocommit=True) as db:
                assert migrar(db)
                assert migrar(db) == []
                empresa = db.execute("INSERT INTO empresas (nome) VALUES ('Empresa A') RETURNING id").fetchone()[0]
                outra = db.execute("INSERT INTO empresas (nome) VALUES ('Empresa B') RETURNING id").fetchone()[0]
                hash_senha = generate_password_hash(SENHA)
                ids = {}
                for nome, perfil, nivel, unidade in (
                    ("admin", "administrador", 1, None), ("gestor", "gestor", 1, None),
                    ("tecnico", "tecnico", 1, None), ("especialista", "tecnico", 3, None),
                    ("logistica", "logistica", 1, None), ("cliente", "cliente", 1, empresa),
                    ("externo", "cliente", 1, outra),
                ):
                    ids[nome] = db.execute(
                        """INSERT INTO usuarios (nome,email,perfil,senha_hash,nivel_tecnico,empresa_id)
                           VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""",
                        (nome, f"{nome}@example.test", perfil, hash_senha, nivel, unidade),
                    ).fetchone()[0]
                yield app, db, ids, empresa
        finally:
            app.extensions["banco"].close()
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def enviar(cliente, rota, **campos):
    with cliente.session_transaction() as sessao:
        campos.setdefault("csrf_token", sessao.get("csrf_token", ""))
    return cliente.post(rota, data=campos)


def entrar(app, nome, senha=SENHA):
    cliente = app.test_client()
    assert cliente.get("/login").status_code == 200
    resposta = enviar(cliente, "/login", email=f"{nome}@example.test", senha=senha)
    assert resposta.location == "/painel"
    assert cliente.get("/painel").status_code == 200
    assert cliente.get("/perfil").status_code == 200
    return cliente
