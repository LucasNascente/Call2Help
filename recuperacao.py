from hashlib import sha256
import re
from secrets import compare_digest, token_urlsafe

import psycopg
from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from psycopg.rows import dict_row
from werkzeug.security import generate_password_hash

from acesso import resposta_limite
from limites_autenticacao import reservar_tentativa
from notificacoes import listar_notificacoes
from perfil import CHAVES, identidade
from senhas import REGRA_SENHA, senha_valida


recuperacao = Blueprint("recuperacao", __name__)
PRAZO_LINK_MINUTOS = 30
CONTA_ATIVA = "(u.perfil <> 'cliente' OR e.arquivada_em IS NULL)"
PEDIDOS_ABERTOS = f"""
    FROM recuperacoes_senha r
    JOIN usuarios u ON u.id=r.usuario_id
    LEFT JOIN empresas e ON e.id=u.empresa_id
    WHERE r.resolvida_em IS NULL AND {CONTA_ATIVA}
"""


@recuperacao.before_app_request
def verificar_versao_da_sessao():
    if request.endpoint == "static":
        return
    usuario_id, papel = identidade()
    if usuario_id is None:
        return
    with psycopg.connect() as db:
        linha = db.execute(
            f"""SELECT u.sessao_versao FROM usuarios u
                LEFT JOIN empresas e ON e.id=u.empresa_id
                WHERE u.id=%s AND u.perfil=%s AND {CONTA_ATIVA}""", (usuario_id, papel),
        ).fetchone()
    if not linha or linha[0] != session.get("sessao_versao", 0):
        session.clear()
        return redirect(url_for("acesso.login"), code=303)


@recuperacao.after_request
def proteger_dados_da_recuperacao(resposta):
    resposta.cache_control.no_store = True
    resposta.headers["Referrer-Policy"] = "no-referrer"
    return resposta


def conferir_formulario(chave):
    if chave not in session:
        session[chave] = token_urlsafe(32)
    if request.method == "POST":
        enviado = request.form.get("token_recuperacao", "")
        if not compare_digest(session[chave].encode(), enviado.encode()):
            abort(403)


def conferir_administrador():
    if not session.get("admin_id"):
        abort(403)


@recuperacao.app_template_global()
def total_notificacoes_novas():
    return sum(item["nova"] for item in listar_notificacoes())


@recuperacao.route("/esqueci-senha", methods=["GET", "POST"])
def solicitar():
    conferir_formulario("token_pedir_recuperacao")
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            return render_template("esqueci_senha.html", erro="Informe um e-mail válido."), 400
        segundos = reservar_tentativa(email)
        if segundos:
            return resposta_limite("esqueci_senha.html", segundos)

        # O retorno é o mesmo para contas cadastradas e endereços desconhecidos.
        with psycopg.connect() as db:
            db.execute(
                f"""INSERT INTO recuperacoes_senha (usuario_id)
                    SELECT u.id FROM usuarios u LEFT JOIN empresas e ON e.id=u.empresa_id
                    WHERE u.email=%s AND u.perfil=ANY(%s) AND {CONTA_ATIVA}
                    ON CONFLICT (usuario_id) WHERE resolvida_em IS NULL DO NOTHING""",
                (email, list(CHAVES)),
            )
        return redirect(url_for("recuperacao.solicitar", enviado=1), code=303)
    return render_template("esqueci_senha.html", enviado=request.args.get("enviado") == "1")


@recuperacao.route("/mensagens", methods=["GET", "POST"])
def mensagens():
    usuario, papel = identidade()
    if usuario is None:
        return redirect(url_for("acesso.login"), code=303)
    conferir_formulario("token_caixa_mensagens")
    if request.method == "POST":
        with psycopg.connect() as db:
            db.execute("UPDATE usuarios SET notificacoes_vistas_em=CURRENT_TIMESTAMP WHERE id=%s", (usuario,))
        return redirect(url_for("recuperacao.mensagens"), code=303)

    pedidos = []
    if papel == "administrador":
        with psycopg.connect(row_factory=dict_row) as db:
            pedidos = db.execute(
                """SELECT r.id, u.nome, u.email,
                          r.solicitado_em AT TIME ZONE 'America/Sao_Paulo' AS horario,
                          CASE WHEN r.token_hash IS NULL THEN 'Aguardando link'
                               WHEN r.expira_em <= CURRENT_TIMESTAMP THEN 'Link expirado'
                               ELSE 'Link gerado' END AS situacao
                """ + PEDIDOS_ABERTOS + """
                ORDER BY (r.token_hash IS NOT NULL AND r.expira_em > CURRENT_TIMESTAMP),
                         r.solicitado_em DESC, r.id DESC"""
            ).fetchall()
    return render_template("mensagens.html", pedidos=pedidos, notificacoes=listar_notificacoes())


def hash_token(token):
    return sha256(token.encode("utf-8")).hexdigest()


@recuperacao.post("/admin/mensagens/<int:pedido_id>/link")
def gerar_link(pedido_id):
    conferir_administrador()
    conferir_formulario("token_caixa_mensagens")
    token = token_urlsafe(32)
    with psycopg.connect(row_factory=dict_row) as db:
        pedido = db.execute(
            f"""UPDATE recuperacoes_senha r
                SET token_hash=%s, expira_em=CURRENT_TIMESTAMP + %s * interval '1 minute'
                FROM usuarios u LEFT JOIN empresas e ON e.id=u.empresa_id
                WHERE r.id=%s AND r.usuario_id=u.id AND r.resolvida_em IS NULL AND {CONTA_ATIVA}
                RETURNING u.nome, u.email""", (hash_token(token), PRAZO_LINK_MINUTOS, pedido_id),
        ).fetchone()
    if not pedido:
        abort(404)
    return render_template(
        "link_recuperacao.html", pedido=pedido, prazo=PRAZO_LINK_MINUTOS,
        link=url_for("recuperacao.redefinir", token=token, _external=True),
    )


@recuperacao.route("/redefinir-senha/<token>", methods=["GET", "POST"])
def redefinir(token):
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return render_template("redefinir_senha.html", invalido=True), 410
    conferir_formulario("token_redefinir_senha")
    erro = ""
    with psycopg.connect(row_factory=dict_row) as db:
        consulta = f"""
            SELECT r.id, u.id AS usuario_id FROM recuperacoes_senha r
            JOIN usuarios u ON u.id=r.usuario_id
            LEFT JOIN empresas e ON e.id=u.empresa_id
            WHERE r.token_hash=%s AND r.expira_em > CURRENT_TIMESTAMP
              AND r.resolvida_em IS NULL AND {CONTA_ATIVA}
        """
        digest = hash_token(token)
        pedido = db.execute(consulta, (digest,)).fetchone()
        if not pedido:
            return render_template("redefinir_senha.html", invalido=True), 410
        if request.method == "POST":
            # A conta é bloqueada primeiro, na mesma ordem usada pela edição de perfil.
            db.execute("SELECT id FROM usuarios WHERE id=%s FOR UPDATE", (pedido["usuario_id"],))
            pedido = db.execute(consulta + " FOR UPDATE OF r", (digest,)).fetchone()
            if not pedido:
                return render_template("redefinir_senha.html", invalido=True), 410
            senha = request.form.get("senha", "")
            if not senha_valida(senha):
                erro = REGRA_SENHA
            elif senha != request.form.get("confirmacao", ""):
                erro = "As senhas precisam ser iguais."
            else:
                db.execute(
                    "UPDATE usuarios SET senha_hash=%s, sessao_versao=sessao_versao+1 WHERE id=%s",
                    (generate_password_hash(senha), pedido["usuario_id"]),
                )
                db.execute(
                    """UPDATE recuperacoes_senha SET token_hash=NULL, expira_em=NULL, resolvida_em=CURRENT_TIMESTAMP
                       WHERE id=%s""", (pedido["id"],),
                )
                session.clear()
                flash("Senha atualizada. Entre com a nova senha.")
                return redirect(url_for("acesso.login"), code=303)
    return render_template("redefinir_senha.html", erro=erro)
