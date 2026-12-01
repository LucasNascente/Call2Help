from datetime import timedelta
from hashlib import sha256
import re
from secrets import token_urlsafe

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from psycopg.rows import dict_row
from werkzeug.security import generate_password_hash

from email_fila import email_ativo, enfileirar, link_publico
from limites_autenticacao import reservar_tentativa, resposta_limite
from notificacoes import abrir_notificacao, listar_notificacoes
from autenticacao import CONTA_ATIVA, PERFIS, exige_perfil, identidade
from senhas import REGRA_SENHA, senha_valida

from banco import banco


recuperacao = Blueprint("recuperacao", __name__)
PRAZO_LINK_MINUTOS = 30
PEDIDOS_ABERTOS = f"""
    FROM recuperacoes_senha r
    JOIN usuarios u ON u.id=r.usuario_id
    LEFT JOIN empresas e ON e.id=u.empresa_id
    WHERE r.resolvida_em IS NULL AND {CONTA_ATIVA}
"""


@recuperacao.after_request
def proteger_dados_da_recuperacao(resposta):
    resposta.cache_control.no_store = True
    resposta.headers["Referrer-Policy"] = "no-referrer"
    return resposta


@recuperacao.app_template_global()
def total_notificacoes_novas():
    return sum(item["nova"] for item in listar_notificacoes())


@recuperacao.route("/esqueci-senha", methods=["GET", "POST"])
def solicitar():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            return render_template("esqueci_senha.html", erro="Informe um e-mail válido."), 400
        segundos = reservar_tentativa(email)
        if segundos:
            return resposta_limite("esqueci_senha.html", segundos)

        # O retorno é o mesmo para contas cadastradas e endereços desconhecidos.
        token = token_urlsafe(32) if email_ativo() else None
        with banco() as db:
            pedido = db.execute(
                f"""INSERT INTO recuperacoes_senha (usuario_id, token_hash, expira_em)
                    SELECT u.id, %s, CURRENT_TIMESTAMP + %s::interval
                    FROM usuarios u LEFT JOIN empresas e ON e.id=u.empresa_id
                    WHERE u.email=%s AND u.perfil=ANY(%s) AND {CONTA_ATIVA}
                    ON CONFLICT (usuario_id) WHERE resolvida_em IS NULL DO UPDATE
                    SET token_hash=excluded.token_hash, expira_em=excluded.expira_em,
                        solicitado_em=CURRENT_TIMESTAMP
                    WHERE excluded.token_hash IS NOT NULL AND
                          (recuperacoes_senha.expira_em IS NULL OR recuperacoes_senha.expira_em<=CURRENT_TIMESTAMP)
                    RETURNING id""",
                (hash_token(token) if token else None, timedelta(minutes=PRAZO_LINK_MINUTOS) if token else None,
                 email, list(PERFIS)),
            ).fetchone()
            if pedido and token:
                link = link_publico("recuperacao.redefinir", token=token)
                enfileirar(db, email, "Call2Help · recuperação de senha",
                           f"Abra este link para redefinir sua senha em até {PRAZO_LINK_MINUTOS} minutos:\n{link}",
                           validade_minutos=PRAZO_LINK_MINUTOS)
        return redirect(url_for("recuperacao.solicitar", enviado=1), code=303)
    return render_template("esqueci_senha.html", enviado=request.args.get("enviado") == "1")


@recuperacao.route("/mensagens", methods=["GET", "POST"])
def mensagens():
    usuario, papel = identidade()
    if usuario is None:
        return redirect(url_for("acesso.login"), code=303)
    if request.method == "POST":
        chave = request.form.get("notificacao")
        if chave is not None:
            return redirect(abrir_notificacao(usuario, chave), code=303)
        with banco() as db:
            db.execute(
                """UPDATE usuarios SET notificacoes_vistas_em=greatest(notificacoes_vistas_em, CURRENT_TIMESTAMP)
                   WHERE id=%s""", (usuario,),
            )
            db.execute(
                """DELETE FROM notificacoes_lidas l USING usuarios u
                   WHERE u.id=%s AND l.usuario_id=u.id AND l.ocorrida_em<=u.notificacoes_vistas_em""", (usuario,),
            )
        return redirect(url_for("recuperacao.mensagens"), code=303)

    pedidos = []
    if papel == "administrador":
        with banco(row_factory=dict_row) as db:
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
@exige_perfil("administrador")
def gerar_link(pedido_id):
    token = token_urlsafe(32)
    with banco(row_factory=dict_row) as db:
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
    erro = ""
    with banco(row_factory=dict_row) as db:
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
