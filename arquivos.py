"""Armazena os dados binários fora do PostgreSQL, atrás das rotas autenticadas."""
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4

import click
from flask import abort, current_app
from flask.cli import with_appcontext
from psycopg import sql

from banco import banco


MIDIAS = (
    ("usuarios", "foto_perfil", "foto_arquivo"),
    ("solicitacoes_acesso", "foto_perfil", "foto_arquivo"),
    ("chamados", "foto_problema", "foto_arquivo"),
    ("mensagens_chamado", "anexo_dados", "anexo_arquivo"),
)


def pasta():
    return Path(current_app.config["ARQUIVOS_DIR"] or Path(current_app.instance_path) / "arquivos")


def salvar(dados):
    if dados is None:
        return None
    raiz = pasta()
    raiz.mkdir(parents=True, exist_ok=True)
    chave = uuid4()
    with NamedTemporaryFile(dir=raiz, delete=False) as arquivo:
        temporario = Path(arquivo.name)
        try:
            arquivo.write(dados)
            arquivo.close()
            temporario.replace(raiz / chave.hex)
        finally:
            arquivo.close()
            temporario.unlink(missing_ok=True)
    return chave


def fonte(chave, legado):
    if chave is None:
        if legado is None:
            abort(404)
        return BytesIO(legado)
    caminho = pasta() / UUID(str(chave)).hex
    if not caminho.is_file():
        current_app.logger.error("Arquivo referenciado está ausente: %s", chave)
        abort(404)
    return caminho


@click.command("migrar-arquivos")
@with_appcontext
def migrar_arquivos():
    """Move fotos e anexos existentes para o diretório de arquivos."""
    total = 0
    for tabela, dados, referencia in MIDIAS:
        t, d, r = map(sql.Identifier, (tabela, dados, referencia))
        while True:
            with banco() as conexao:
                linhas = conexao.execute(sql.SQL(
                    "SELECT id, {d} FROM {t} WHERE {d} IS NOT NULL ORDER BY id LIMIT 20 FOR UPDATE"
                ).format(d=d, t=t)).fetchall()
                if not linhas:
                    break
                for id_linha, conteudo in linhas:
                    conexao.execute(sql.SQL(
                        "UPDATE {t} SET {r}=%s, {d}=NULL WHERE id=%s"
                    ).format(t=t, r=r, d=d), (salvar(conteudo), id_linha))
            total += len(linhas)
    click.echo(f"{total} arquivo(s) migrado(s).")
