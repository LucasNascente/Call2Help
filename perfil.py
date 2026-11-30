import re

import psycopg
from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for
from psycopg.rows import dict_row
from werkzeug.security import check_password_hash, generate_password_hash

from arquivos import salvar
from autenticacao import CONTA_ATIVA, identidade
from fotos import preparar_foto, resposta_foto
from senhas import REGRA_SENHA, senha_valida

from banco import banco


perfil = Blueprint("perfil", __name__)
@perfil.before_app_request
def abrir_perfil_autenticado():
    # O início abre o painel; o endereço de login autenticado preserva o atalho ao perfil.
    if request.method == "GET" and identidade()[0] is not None and not request.args.get("visual"):
        if request.endpoint == "inicio":
            return redirect(url_for("painel.inicio"))
        if request.endpoint == "acesso.login":
            return redirect(url_for("perfil.conta"))


@perfil.get("/perfil/foto")
def foto():
    usuario_id, papel = identidade()
    if usuario_id is None:
        abort(403)
    with banco() as conexao:
        linha = conexao.execute(
            f"""
            SELECT u.foto_perfil, u.foto_arquivo FROM usuarios u LEFT JOIN empresas e ON e.id=u.empresa_id
            WHERE u.id=%s AND u.perfil=%s AND {CONTA_ATIVA}
            """, (usuario_id, papel)
        ).fetchone()
    return resposta_foto(linha)


def atualizar(conexao, conta, acao):
    usuario_id = conta["id"]
    if acao == "dados":
        nome = request.form.get("nome", "").strip()
        telefone = request.form.get("telefone", "").strip()
        if not 1 <= len(nome) <= 120:
            raise ValueError("Informe um nome com até 120 caracteres.")
        if telefone and (len(telefone) > 30 or not re.fullmatch(r"[+()0-9 .-]+", telefone)
                         or not 8 <= len(re.sub(r"\D", "", telefone)) <= 15):
            raise ValueError("Informe um telefone com DDD, de 8 a 15 dígitos.")
        conexao.execute("UPDATE usuarios SET nome=%s, telefone=%s WHERE id=%s", (nome, telefone or None, usuario_id))
    elif acao == "foto":
        chave = salvar(preparar_foto(request.files.get("foto")))
        conexao.execute("UPDATE usuarios SET foto_perfil=NULL, foto_arquivo=%s WHERE id=%s", (chave, usuario_id))
    elif acao in ("email", "senha"):
        if not check_password_hash(conta["senha_hash"], request.form.get("atual", "")):
            raise ValueError("A senha atual está incorreta.")
        if acao == "email":
            email = request.form.get("email", "").strip().lower()
            if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                raise ValueError("Informe um e-mail válido.")
            conexao.execute("UPDATE usuarios SET email=%s WHERE id=%s", (email, usuario_id))
        else:
            nova = request.form.get("nova", "")
            if not senha_valida(nova):
                raise ValueError(REGRA_SENHA)
            if nova != request.form.get("confirmacao"):
                raise ValueError("As senhas precisam ser iguais.")
            conexao.execute("UPDATE usuarios SET senha_hash=%s WHERE id=%s", (generate_password_hash(nova), usuario_id))
        nova_versao = conexao.execute(
            "UPDATE usuarios SET sessao_versao=sessao_versao+1 WHERE id=%s RETURNING sessao_versao", (usuario_id,),
        ).fetchone()["sessao_versao"]
        # Um link emitido antes de uma troca de credenciais perde a validade.
        conexao.execute(
            """UPDATE recuperacoes_senha SET token_hash=NULL, expira_em=NULL, resolvida_em=CURRENT_TIMESTAMP
               WHERE usuario_id=%s AND resolvida_em IS NULL""", (usuario_id,),
        )
        return nova_versao
    else:
        abort(400)


@perfil.route("/perfil", methods=["GET", "POST"])
def conta():
    usuario_id, papel = identidade()
    if usuario_id is None:
        return redirect(url_for("acesso.login"), code=303)
    consulta = f"""
        SELECT u.id, u.nome, u.email, u.telefone, u.perfil, u.sessao_versao, e.nome AS empresa,
               (u.foto_arquivo IS NOT NULL OR u.foto_perfil IS NOT NULL) AS tem_foto, u.senha_hash
        FROM usuarios u LEFT JOIN empresas e ON e.id = u.empresa_id
        WHERE u.id = %s AND u.perfil = %s
          AND {CONTA_ATIVA}
    """
    if request.method == "POST":
        consulta += " FOR UPDATE OF u"
    erro = ""
    sucesso = False
    acao = request.form.get("acao", "")
    with banco(row_factory=dict_row) as conexao:
        usuario = conexao.execute(consulta, (usuario_id, papel)).fetchone()
        if not usuario or usuario["sessao_versao"] != g.usuario["sessao_versao"]:
            session.clear()
            return redirect(url_for("acesso.login"), code=303)
        if request.method == "POST":
            try:
                with conexao.transaction():
                    nova_versao = atualizar(conexao, usuario, acao)
                    if nova_versao is not None:
                        conexao.execute("UPDATE sessoes SET versao=%s WHERE token_hash=%s", (nova_versao, g.sessao_hash))
            except ValueError as exc:
                erro = str(exc)
            except psycopg.errors.UniqueViolation:
                erro = "Este e-mail já está em uso."
            else:
                sucesso = True
    if request.method == "POST" and sucesso:
        flash("Perfil atualizado.")
        return redirect(url_for("perfil.conta"), code=303)
    return render_template("minha_conta.html", usuario=usuario, erro=erro, acao=acao)
