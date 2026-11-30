from datetime import timedelta
from secrets import compare_digest, token_urlsafe
from time import time

from flask import abort, current_app, flash, redirect, request, session, url_for
from markupsafe import Markup

from autenticacao import carregar_usuario


PRAZO_SESSAO = timedelta(hours=8)
METODOS_COM_CSRF = {"POST", "PUT", "PATCH", "DELETE"}
LIMITE_FOTO = 3 * 1024 * 1024 + 65536
LIMITE_ANEXO = 5 * 1024 * 1024 + 65536
ROTAS_COM_FOTO = {"chamados.abrir_chamado", "solicitacoes.solicitar_acesso", "perfil.conta"}


def configurar_seguranca(app):
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=app.config["PRODUCAO"],
        SESSION_REFRESH_EACH_REQUEST=False,
        PERMANENT_SESSION_LIFETIME=PRAZO_SESSAO,
        MAX_CONTENT_LENGTH=LIMITE_ANEXO,
    )
    app.before_request(proteger_requisicao)
    app.before_request(carregar_usuario)
    app.add_template_global(campo_csrf)


def iniciar_sessao():
    session.permanent = True
    session["sessao_iniciada"] = int(time())


def campo_csrf():
    if "csrf_token" not in session:
        session["csrf_token"] = token_urlsafe(32)
    return Markup('<input type="hidden" name="csrf_token" value="{}">').format(session["csrf_token"])


def proteger_requisicao():
    if request.endpoint == "static":
        return

    usuario_id = session.get("user_id")
    if usuario_id is not None:
        inicio = session.get("sessao_iniciada")
        if inicio is None:
            iniciar_sessao()
        elif time() >= inicio + current_app.permanent_session_lifetime.total_seconds():
            session.clear()
            flash("Sua sessão terminou. Entre novamente para continuar.")
            return redirect(url_for("acesso.login"), code=303)

    if request.method not in METODOS_COM_CSRF or request.endpoint is None:
        return

    # O limite precisa ser definido antes do primeiro acesso ao corpo multipart.
    if request.endpoint in ROTAS_COM_FOTO:
        request.max_content_length = LIMITE_FOTO
    esperado = session.get("csrf_token")
    if not esperado or not compare_digest(esperado.encode(), request.form.get("csrf_token", "").encode()):
        abort(403, description="Atualize a página antes de enviar o formulário novamente.")
