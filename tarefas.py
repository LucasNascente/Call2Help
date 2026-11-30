"""Rotinas de segundo plano do Call2Help."""
from datetime import timedelta
from signal import SIGTERM, signal
from threading import Event
from time import monotonic

import click
from dotenv import load_dotenv

from banco import banco
from email_fila import notificar_chamado, processar_email


def encerrar_resolvidos(dias, *, limite=50):
    prazo = timedelta(days=dias)
    with banco() as db:
        candidatos = db.execute(
            """SELECT c.id, ultimo.id
               FROM chamados c JOIN LATERAL (
                   SELECT r.id, r.criado_em, r.resposta_cliente FROM relatorios_chamado r
                   WHERE r.chamado_id=c.id ORDER BY r.id DESC LIMIT 1
               ) ultimo ON true
               WHERE c.status='Resolvido' AND ultimo.resposta_cliente IS NULL
                 AND ultimo.criado_em <= CURRENT_TIMESTAMP - %s
               ORDER BY ultimo.criado_em, c.id LIMIT %s FOR UPDATE OF c SKIP LOCKED""",
            (prazo, limite),
        ).fetchall()
        encerrados = 0
        for chamado_id, relatorio_id in candidatos:
            atualizado = db.execute(
                """UPDATE relatorios_chamado SET resposta_cliente='automatico', respondido_em=clock_timestamp()
                   WHERE id=%s AND resposta_cliente IS NULL AND criado_em<=CURRENT_TIMESTAMP - %s
                     AND id=(SELECT max(id) FROM relatorios_chamado WHERE chamado_id=%s)
                   RETURNING id""", (relatorio_id, prazo, chamado_id),
            ).fetchone()
            if atualizado:
                db.execute("UPDATE chamados SET status='Encerrado' WHERE id=%s", (chamado_id,))
                notificar_chamado(db, chamado_id, "O chamado foi encerrado automaticamente após o prazo de resposta.")
                encerrados += 1
        return encerrados


@click.command()
@click.option("--dias", type=click.IntRange(min=1), default=7, envvar="CALL2HELP_ENCERRAR_APOS_DIAS", show_default=True)
@click.option("--uma-vez", is_flag=True, help="Executa um lote e encerra.")
def main(dias, uma_vez):
    from app import app

    parar = Event()
    if not uma_vez:
        signal(SIGTERM, lambda *_: parar.set())
    proxima_verificacao = 0
    with app.app_context():
        while not parar.is_set():
            try:
                if monotonic() >= proxima_verificacao:
                    if encerrar_resolvidos(dias) < 50:
                        proxima_verificacao = monotonic() + 60
                enviou = processar_email()
                if uma_vez:
                    return
                if not enviou:
                    parar.wait(2)
            except Exception:
                app.logger.exception("Falha na execução das tarefas do worker.")
                if uma_vez:
                    raise
                parar.wait(5)


if __name__ == "__main__":
    load_dotenv()
    main()
