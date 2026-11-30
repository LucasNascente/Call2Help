"""Fila transacional de e-mails. O worker entrega fora da requisição."""
from datetime import timedelta
from email.message import EmailMessage
import os
import smtplib
import ssl
from urllib.parse import urlsplit
from uuid import uuid4

from flask import current_app, url_for
from psycopg.rows import dict_row, tuple_row

from banco import banco


MAX_TENTATIVAS = 5


def configurar_email(app):
    app.config.from_mapping(
        SMTP_HOST=os.getenv("CALL2HELP_SMTP_HOST"),
        SMTP_PORT=int(os.getenv("CALL2HELP_SMTP_PORT", "587")),
        SMTP_MODO=os.getenv("CALL2HELP_SMTP_MODO", "starttls"),
        SMTP_USUARIO=os.getenv("CALL2HELP_SMTP_USUARIO"),
        SMTP_SENHA=os.getenv("CALL2HELP_SMTP_SENHA"),
        EMAIL_DE=os.getenv("CALL2HELP_EMAIL_DE"),
        URL_PUBLICA=os.getenv("CALL2HELP_URL_PUBLICA", "").strip().rstrip("/"),
    )


def validar_email(app):
    if not app.config["SMTP_HOST"]:
        return
    base = urlsplit(app.config["URL_PUBLICA"])
    esquemas = {"https"} if app.config["PRODUCAO"] else {"http", "https"}
    if base.scheme not in esquemas or not base.hostname or base.username or base.path or base.query or base.fragment:
        raise RuntimeError("Defina CALL2HELP_URL_PUBLICA com a origem do portal para ativar o e-mail.")
    if not app.config["EMAIL_DE"] or app.config["SMTP_MODO"] not in {"starttls", "ssl", "sem-tls"}:
        raise RuntimeError("Configure CALL2HELP_EMAIL_DE e o modo SMTP.")
    if app.config["PRODUCAO"] and app.config["SMTP_MODO"] == "sem-tls":
        raise RuntimeError("O SMTP de produção requer TLS.")


def email_ativo():
    return bool(current_app.config["SMTP_HOST"])


def link_publico(endpoint, **valores):
    # A origem canônica vem da configuração, e não do Host da requisição.
    return current_app.config["URL_PUBLICA"] + url_for(endpoint, _external=False, **valores)


def enfileirar(db, destinatario, assunto, corpo, *, validade_minutos=None):
    if email_ativo():
        validade = timedelta(minutes=validade_minutos) if validade_minutos is not None else None
        db.execute(
            """INSERT INTO fila_email (destinatario, assunto, corpo, expira_em)
               VALUES (%s, %s, %s, CURRENT_TIMESTAMP + %s::interval)""",
            (destinatario, assunto, corpo, validade),
        )


def notificar_chamado(db, chamado_id, texto):
    if not email_ativo():
        return
    with db.cursor(row_factory=tuple_row) as cursor:
        autor = cursor.execute(
            """SELECT u.email FROM chamados c JOIN usuarios u ON u.id=c.autor_id AND u.empresa_id=c.empresa_id
               JOIN empresas e ON e.id=c.empresa_id
               WHERE c.id=%s AND u.ativa AND u.perfil='cliente' AND e.arquivada_em IS NULL""",
            (chamado_id,),
        ).fetchone()
    if autor:
        link = f"{current_app.config['URL_PUBLICA']}/chamados/{chamado_id}"
        enfileirar(db, autor[0], f"Call2Help · chamado #{chamado_id}", f"{texto}\n\nAcompanhe no portal: {link}")


def _reservar():
    with banco(row_factory=dict_row) as db:
        db.execute(
            """UPDATE fila_email SET corpo=NULL, descartado_em=CURRENT_TIMESTAMP,
                      reserva=NULL, reservado_ate=NULL, ultimo_erro=coalesce(ultimo_erro, 'Prazo ou tentativas esgotados')
               WHERE enviado_em IS NULL AND descartado_em IS NULL
                 AND (reservado_ate IS NULL OR reservado_ate<=CURRENT_TIMESTAMP)
                 AND (expira_em<=CURRENT_TIMESTAMP OR tentativas>=%s)""", (MAX_TENTATIVAS,),
        )
        return db.execute(
            """WITH proximo AS (
                   SELECT id FROM fila_email
                   WHERE enviado_em IS NULL AND descartado_em IS NULL AND enviar_apos<=CURRENT_TIMESTAMP
                     AND (expira_em IS NULL OR expira_em>CURRENT_TIMESTAMP) AND tentativas<%s
                     AND (reservado_ate IS NULL OR reservado_ate<=CURRENT_TIMESTAMP)
                   ORDER BY enviar_apos, id LIMIT 1 FOR UPDATE SKIP LOCKED
               )
               UPDATE fila_email f
               SET reserva=%s, reservado_ate=CURRENT_TIMESTAMP + interval '10 minutes', tentativas=tentativas+1
               FROM proximo p WHERE f.id=p.id
               RETURNING f.id, f.destinatario, f.assunto, f.corpo, f.tentativas, f.reserva""", (MAX_TENTATIVAS, uuid4()),
        ).fetchone()


def entregar_smtp(item):
    cfg = current_app.config
    mensagem = EmailMessage()
    mensagem["From"] = cfg["EMAIL_DE"]
    mensagem["To"] = item["destinatario"]
    mensagem["Subject"] = item["assunto"]
    mensagem["Message-ID"] = f"<call2help-{item['id']}@{urlsplit(cfg['URL_PUBLICA']).hostname}>"
    mensagem.set_content(item["corpo"])
    contexto = ssl.create_default_context()
    endereco = (cfg["SMTP_HOST"], cfg["SMTP_PORT"])
    smtp = (smtplib.SMTP_SSL(*endereco, timeout=15, context=contexto) if cfg["SMTP_MODO"] == "ssl"
            else smtplib.SMTP(*endereco, timeout=15))
    with smtp:
        if cfg["SMTP_MODO"] == "starttls":
            smtp.starttls(context=contexto)
        if cfg["SMTP_USUARIO"]:
            smtp.login(cfg["SMTP_USUARIO"], cfg["SMTP_SENHA"] or "")
        smtp.send_message(mensagem)


def processar_email(entregar=entregar_smtp):
    if not email_ativo():
        return False
    item = _reservar()
    if not item:
        return False
    try:
        entregar(item)
    except (OSError, smtplib.SMTPException, ValueError) as erro:
        codigo = getattr(erro, "smtp_code", None)
        permanente = (isinstance(codigo, int) and 500 <= codigo < 600) or isinstance(erro, ValueError)
        if isinstance(erro, smtplib.SMTPRecipientsRefused):
            permanente = all(500 <= resposta[0] < 600 for resposta in erro.recipients.values())
        descartar = permanente or item["tentativas"] >= MAX_TENTATIVAS
        espera = timedelta(minutes=2 ** (item["tentativas"] - 1))
        with banco() as db:
            db.execute(
                """UPDATE fila_email SET reserva=NULL, reservado_ate=NULL, ultimo_erro=%s,
                          enviar_apos=CURRENT_TIMESTAMP + %s, descartado_em=CASE WHEN %s THEN CURRENT_TIMESTAMP END,
                          corpo=CASE WHEN %s THEN NULL ELSE corpo END
                   WHERE id=%s AND reserva=%s""",
                (type(erro).__name__, espera, descartar, descartar, item["id"], item["reserva"]),
            )
    else:
        with banco() as db:
            db.execute(
                """UPDATE fila_email SET corpo=NULL, reserva=NULL, reservado_ate=NULL,
                          enviado_em=CURRENT_TIMESTAMP, ultimo_erro=NULL WHERE id=%s AND reserva=%s""",
                (item["id"], item["reserva"]),
            )
    return True
