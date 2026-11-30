"""Rotinas de segundo plano do Call2Help."""
from signal import SIGTERM, signal
from threading import Event

import click
from dotenv import load_dotenv

from email_fila import processar_email


@click.command()
@click.option("--uma-vez", is_flag=True, help="Executa um lote e encerra.")
def main(uma_vez):
    from app import app

    parar = Event()
    if not uma_vez:
        signal(SIGTERM, lambda *_: parar.set())
    with app.app_context():
        while not parar.is_set():
            try:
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
