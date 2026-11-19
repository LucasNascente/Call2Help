from secrets import token_urlsafe
import re
import psycopg
from flask import Blueprint, redirect, render_template, request, session, url_for, abort, flash 
from werkzeug.security import check_password_hash, generate_password_hash
from psycopg.rows import dict_row
import click
from werkzeug.security import generate_password_hash

acesso = Blueprint("acesso", __name__)

# Exibe o formulário e autentica a conta de administrador.
@acesso.route("/login", methods=["GET", "POST"])
def login():
    erro = ""

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        senha = request.form.get("senha", "")

        # Busca a conta pelo e-mail e limita o login ao perfil de administrador.
        with psycopg.connect(row_factory=dict_row) as conexao:
            usuario = conexao.execute(
                """
                SELECT id, senha_hash
                FROM usuarios
                WHERE email = %s AND perfil = 'administrador'
                """,
                (email,),
            ).fetchone()

        # Confere a senha com o hash salvo e inicia a sessão com o ID da conta.
        if usuario and check_password_hash(usuario["senha_hash"], senha):
            session.clear()
            session["admin_id"] = usuario["id"]
            return redirect(url_for("acesso.pedidos_pendentes"), code=303)

        # Usa a mesma mensagem para e-mail desconhecido e senha incorreta.
        erro = "E-mail ou senha inválidos."

    return render_template("login.html", nome_projeto="Call2Help", erro=erro)

# Exibe os pedidos pendentes para o administrador autenticado.
@acesso.get("/admin/solicitacoes")
def pedidos_pendentes():
    if "admin_id" not in session:
        return redirect(url_for("acesso.login"))

    # Cria um token para confirmar que a saída veio do formulário desta sessão.
    if "token_sair" not in session:
        session["token_sair"] = token_urlsafe(32)

        # Cria o token que protege o formulário de decisão.
    if "token_decisao" not in session:
        session["token_decisao"] = token_urlsafe(32)

    # Mostra os pedidos mais antigos primeiro, com o nome da unidade.
    with psycopg.connect(row_factory=dict_row) as conexao:
        pedidos = conexao.execute(
            """
            SELECT s.id, s.nome, s.email, u.nome AS unidade
            FROM solicitacoes_acesso AS s
            JOIN unidades AS u ON u.id = s.unidade_id
            WHERE s.status = 'Pendente'
            ORDER BY s.criado_em, s.id
            """
        ).fetchall()

    return render_template(
        "pedidos_pendentes.html",
        nome_projeto="Call2Help",
        pedidos=pedidos,
    )

# Registra a decisão do administrador sobre um pedido pendente.
@acesso.post("/admin/solicitacoes/<int:pedido_id>/decidir")
def decidir_solicitacao(pedido_id):
    if "admin_id" not in session:
        return redirect(url_for("acesso.login"), code=303)

    # Confere se o formulário pertence à sessão atual.
    token = session.get("token_decisao")
    if not token or request.form.get("token_decisao") != token:
        abort(403)

    status_por_acao = {
        "aprovar": "Aprovada",
        "recusar": "Recusada",
    }
    status = status_por_acao.get(request.form.get("acao"))
    if status is None:
        abort(400)

    # Só altera pedidos pendentes, inclusive se duas abas enviarem a decisão.
    with psycopg.connect() as conexao:
        pedido = conexao.execute(
            """
            UPDATE solicitacoes_acesso
            SET status = %s
            WHERE id = %s AND status = 'Pendente'
            RETURNING id
            """,
            (status, pedido_id),
        ).fetchone()

    if pedido is None:
        flash("A solicitação já foi decidida ou não foi encontrada.")
    else:
        flash(f"Solicitação {status.lower()}.")

    return redirect(url_for("acesso.pedidos_pendentes"), code=303)

# Encerra a sessão quando o administrador envia o formulário Sair.
@acesso.post("/sair")
def sair():
    if "admin_id" not in session:
        return redirect(url_for("acesso.login"), code=303)

    token = session.get("token_sair")
    if not token or request.form.get("token_sair") != token:
        abort(403)

    session.clear()
    return redirect(url_for("acesso.login"), code=303)

# Exibe o formulário e registra novos pedidos de acesso como pendentes.
@acesso.route("/solicitar-acesso", methods=["GET", "POST"])
def solicitar_acesso():
    nome = request.form.get("nome", "").strip()
    email = request.form.get("email", "").strip().lower()
    unidade_id = request.form.get("unidade_id", type=int)
    erro = ""

    with psycopg.connect(row_factory=dict_row) as conexao:
        unidades = conexao.execute(
            "SELECT id, nome FROM unidades ORDER BY nome"
        ).fetchall()

        if request.method == "POST":
            if not nome or len(nome) > 120:
                erro = "Informe seu nome com até 120 caracteres."
            elif len(email) > 254 or not re.fullmatch(
                r"[^@\s]+@[^@\s]+\.[^@\s]+", email
            ):
                erro = "Informe um e-mail válido."
            elif unidade_id not in {unidade["id"] for unidade in unidades}:
                erro = "Selecione uma unidade cadastrada."
            else:
                conexao.execute(
                    """
                    INSERT INTO solicitacoes_acesso (nome, email, unidade_id)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (email) WHERE status = 'Pendente'
                    DO NOTHING
                    """,
                    (nome, email, unidade_id),
                )
                return redirect(url_for("acesso.solicitar_acesso", enviado=1), code=303)

    return render_template(
        "solicitar_acesso.html",
        nome_projeto="Call2Help",
        unidades=unidades,
        nome=nome,
        email=email,
        unidade_id=unidade_id,
        erro=erro,
        enviado=request.method == "GET" and request.args.get("enviado") == "1",
    )

# Cria uma conta de administrador pelo terminal do Flask.
@acesso.cli.command("criar-admin")
def criar_admin():
    nome = click.prompt("Nome").strip()
    email = click.prompt("E-mail").strip().lower()

    if not nome or len(nome) > 120:
        raise click.ClickException("Informe um nome com até 120 caracteres.")

    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise click.ClickException("Informe um e-mail válido.")

    senha = click.prompt(
        "Senha (pelo menos 12 caracteres)",
        hide_input=True,
        confirmation_prompt=True,
    )

    if len(senha) < 12:
        raise click.ClickException("A senha precisa ter pelo menos 12 caracteres.")

    senha_hash = generate_password_hash(senha)

    with psycopg.connect() as conexao:
        usuario = conexao.execute(
            """
            INSERT INTO usuarios (nome, email, senha_hash, perfil)
            VALUES (%s, %s, %s, 'administrador')
            ON CONFLICT (email) DO NOTHING
            RETURNING id
            """,
            (nome, email, senha_hash),
        ).fetchone()

    if usuario is None:
        raise click.ClickException("Já existe uma conta com esse e-mail.")

    click.echo(f"Administrador criado com ID {usuario[0]}.")