import re
from secrets import token_urlsafe

import click
import psycopg
from flask import Blueprint, abort, redirect, render_template, request, session, url_for
from psycopg.rows import dict_row
from werkzeug.security import generate_password_hash

from limites_autenticacao import conferir_credencial, limpar_tentativas_da_conta, reservar_tentativa, resposta_limite
from seguranca import iniciar_sessao
from senhas import REGRA_SENHA, senha_valida


acesso = Blueprint("acesso", __name__)



@acesso.app_context_processor
def regra_de_senha():
    return {"regra_senha": REGRA_SENHA}


# Exibe o formulário e autentica contas do portal.
@acesso.route("/login", methods=["GET", "POST"])
def login():
    erro = ""

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        senha = request.form.get("senha", "")
        segundos = reservar_tentativa(email)
        if segundos:
            return resposta_limite("login.html", segundos, nome_projeto="Call2Help")

        # Busca a conta pelo e-mail e identifica o perfil para abrir a tela certa.
        with psycopg.connect(row_factory=dict_row) as conexao:
            usuario = conexao.execute(
                """
                SELECT u.id, u.senha_hash, u.perfil, u.sessao_versao
                FROM usuarios u LEFT JOIN empresas e ON e.id=u.empresa_id
                WHERE u.email = %s AND u.perfil IN ('administrador', 'cliente', 'gestor', 'tecnico', 'logistica')
                  AND (u.perfil <> 'cliente' OR e.arquivada_em IS NULL)
                """,
                (email,),
            ).fetchone()

        # Abre uma sessão nova depois de conferir a credencial.
        if conferir_credencial(usuario["senha_hash"] if usuario else None, senha):
            limpar_tentativas_da_conta(email)
            session.clear()
            iniciar_sessao()
            session["token_sair"] = token_urlsafe(32)
            session["sessao_versao"] = usuario["sessao_versao"]

            chave_por_perfil = {
                "administrador": "admin_id",
                "cliente": "cliente_id",
                "gestor": "gestor_id",
                "tecnico": "tecnico_id",
                "logistica": "logistica_id",
            }
            perfil = usuario["perfil"]
            session[chave_por_perfil[perfil]] = usuario["id"]

            return redirect(url_for("painel.inicio"), code=303)

        # Usa a mesma mensagem para e-mail desconhecido e senha incorreta.
        erro = "E-mail ou senha inválidos."

    return render_template("login.html", nome_projeto="Call2Help", erro=erro)


# Encerra a sessão quando o usuário envia o formulário Sair.
@acesso.post("/sair")
def sair():
    if not any(
        chave in session
        for chave in ("admin_id", "cliente_id", "gestor_id", "tecnico_id", "logistica_id")
    ):
        return redirect(url_for("acesso.login"), code=303)

    token = session.get("token_sair")
    if not token or request.form.get("token_sair") != token:
        abort(403)

    session.clear()
    return redirect(url_for("acesso.login"), code=303)


# Cria uma conta de administrador pelo terminal do Flask.
@acesso.cli.command("criar-admin")
def criar_admin():
    cadastrar_conta_interna("administrador")


# Cria uma conta de gestor, técnico ou logística pelo terminal do Flask.
@acesso.cli.command("criar-equipe")
@click.argument("perfil", type=click.Choice(["gestor", "tecnico", "logistica"]))
def criar_equipe(perfil):
    cadastrar_conta_interna(perfil)


# Valida os dados e salva o hash da senha para os dois comandos.
def cadastrar_conta_interna(perfil):
    nome = click.prompt("Nome").strip()
    email = click.prompt("E-mail").strip().lower()

    senha = click.prompt(REGRA_SENHA, hide_input=True, confirmation_prompt=True)
    try:
        usuario_id = criar_conta_interna(nome, email, senha, perfil)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Conta de {perfil} criada com ID {usuario_id}.")


def criar_conta_interna(nome, email, senha, perfil):
    if perfil not in {"administrador", "tecnico", "gestor", "logistica"}:
        raise ValueError("Selecione um perfil válido.")
    if not 1 <= len(nome) <= 120:
        raise ValueError("Informe um nome com até 120 caracteres.")
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("Informe um e-mail válido.")
    if not senha_valida(senha):
        raise ValueError(REGRA_SENHA)
    senha_hash = generate_password_hash(senha)
    with psycopg.connect() as conexao:
        usuario = conexao.execute(
            """
            INSERT INTO usuarios (nome, email, senha_hash, perfil)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (email) DO NOTHING
            RETURNING id
            """,
            (nome, email, senha_hash, perfil),
        ).fetchone()

    if usuario is None:
        raise ValueError("Já existe uma conta com esse e-mail.")

    return usuario[0]
