"""Aplica os scripts SQL versionados em ordem e registra cada execução."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import re

from dotenv import load_dotenv
import psycopg


PASTA_SQL = Path(__file__).with_name("sql")


def migrar(db, *, adotar_ate=None):
    arquivos = [PASTA_SQL / "schema.sql", *sorted(PASTA_SQL.glob("[0-9]*.sql"))]
    nomes = [arquivo.name for arquivo in arquivos]
    if adotar_ate is not None and adotar_ate not in nomes:
        raise ValueError(f"Script desconhecido: {adotar_ate}")
    aplicado_ate = nomes.index(adotar_ate) if adotar_ate else -1
    aplicados_agora = []
    with db.transaction():
        db.execute("SELECT pg_advisory_xact_lock(63573019)")
        db.execute("""CREATE TABLE IF NOT EXISTS migracoes_call2help (
            arquivo text PRIMARY KEY, checksum text NOT NULL,
            aplicada_em timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        registros = dict(db.execute("SELECT arquivo, checksum FROM migracoes_call2help"))
        if not registros:
            existe = db.execute("""SELECT EXISTS (
                SELECT 1 FROM pg_tables WHERE schemaname=current_schema() AND tablename='chamados'
            )""").fetchone()[0]
            if existe and adotar_ate is None:
                raise ValueError("Banco existente sem histórico. Use --adotar-ate com o último script aplicado.")
            if not existe and adotar_ate is not None:
                raise ValueError("--adotar-ate exige um banco existente.")
        elif adotar_ate is not None:
            raise ValueError("O banco já possui histórico de migrações.")
        for indice, arquivo in enumerate(arquivos):
            fonte = arquivo.read_text(encoding="utf-8-sig")
            checksum = sha256(fonte.encode()).hexdigest()
            if arquivo.name in registros:
                if registros[arquivo.name] != checksum:
                    raise ValueError(f"Script já aplicado foi alterado: {arquivo.name}")
                continue
            if indice > aplicado_ate:
                corpo = re.sub(r"^\s*BEGIN;|COMMIT;\s*$", "", fonte, flags=re.IGNORECASE)
                db.execute(corpo)
                aplicados_agora.append(arquivo.name)
            db.execute(
                "INSERT INTO migracoes_call2help (arquivo, checksum) VALUES (%s, %s)",
                (arquivo.name, checksum),
            )
    return aplicados_agora


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adotar-ate", metavar="ARQUIVO_SQL", help="Registra um banco já atualizado manualmente.")
    args = parser.parse_args()
    load_dotenv()
    try:
        with psycopg.connect(os.getenv("DATABASE_URL", ""), connect_timeout=5) as db:
            aplicados = migrar(db, adotar_ate=args.adotar_ate)
    except (ValueError, psycopg.Error) as exc:
        parser.exit(1, f"Migração interrompida. {exc}\n")
    print(f"{len(aplicados)} migração(ões) aplicada(s).")


if __name__ == "__main__":
    main()
