from secrets import token_urlsafe
import re
import psycopg
from flask import Blueprint, redirect, render_template, request, session, url_for, abort, flash, current_app
from werkzeug.security import check_password_hash, generate_password_hash
from psycopg.rows import dict_row
import click
from werkzeug.security import generate_password_hash
from itsdangerous import BadData, URLSafeTimedSerializer

acesso = Blueprint("acesso", __name__)

# Exibe o formulário e autentica a conta de administrador.
@acesso.route("/login", methods=["GET", "POST"])
def login():
    erro = ""

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        senha = request.form.get("senha", "")

                # Busca a conta pelo e-mail e identifica o perfil para abrir a tela certa.
        with psycopg.connect(row_factory=dict_row) as conexao:
            usuario = conexao.execute(
                """
                SELECT id, senha_hash, perfil
                FROM usuarios
                WHERE email = %s AND perfil IN ('administrador', 'cliente', 'gestor', 'tecnico')
                """,
                (email,),
            ).fetchone()

        # Inicia uma nova sessão depois de conferir a senha.
                # Abre uma sessão nova e guarda a chave do perfil autenticado.
        if usuario and check_password_hash(usuario["senha_hash"], senha):
            session.clear()
            session["token_sair"] = token_urlsafe(32)

            chave_por_perfil = {
                "administrador": "admin_id",
                "cliente": "cliente_id",
                "gestor": "gestor_id",
                "tecnico": "tecnico_id",
            }
            perfil = usuario["perfil"]
            session[chave_por_perfil[perfil]] = usuario["id"]

            destino = (
                "acesso.pedidos_pendentes"
                if perfil == "administrador"
                else "acesso.login"
            )
            return redirect(url_for(destino), code=303)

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

    # Mostra os pedidos mais antigos primeiro e carrega as opções de unidade.
    with psycopg.connect(row_factory=dict_row) as conexao:
        pedidos = conexao.execute(
            """
            SELECT id, nome, email, unidade_id
            FROM solicitacoes_acesso
            WHERE status = 'Pendente'
            ORDER BY criado_em, id
            """
        ).fetchall()
        unidades = conexao.execute(
            "SELECT id, nome FROM unidades ORDER BY nome"
        ).fetchall()
        aprovados = conexao.execute(
            """
            SELECT s.id, s.nome, s.email, u.nome AS unidade
            FROM solicitacoes_acesso AS s
            JOIN unidades AS u ON u.id = s.unidade_id
            WHERE s.status = 'Aprovada'
              AND NOT EXISTS (
                  SELECT 1 FROM usuarios AS conta WHERE conta.email = s.email
              )
            ORDER BY s.criado_em, s.id
            """
        ).fetchall()

    return render_template(
        "pedidos_pendentes.html",
        nome_projeto="Call2Help",
        pedidos=pedidos,
        unidades=unidades,
        aprovados=aprovados,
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
        unidade_id = None
        if status == "Aprovada":
            unidade_id = request.form.get("unidade_id", type=int)
            unidade = conexao.execute(
                "SELECT id FROM unidades WHERE id = %s FOR KEY SHARE",
                (unidade_id,),
            ).fetchone()
            if unidade is None:
                abort(400, description="Selecione uma unidade cadastrada para aprovar.")

        pedido = conexao.execute(
            """
            UPDATE solicitacoes_acesso
            SET status = %s, unidade_id = COALESCE(%s, unidade_id)
            WHERE id = %s AND status = 'Pendente'
            RETURNING id
            """,
            (status, unidade_id, pedido_id),
        ).fetchone()

    if pedido is None:
        flash("A solicitação já foi decidida ou não foi encontrada.")
    else:
        flash(f"Solicitação {status.lower()}.")

    return redirect(url_for("acesso.pedidos_pendentes"), code=303)

# Encerra a sessão quando o administrador envia o formulário Sair.
@acesso.post("/sair")
def sair():
    if not any(
        chave in session
        for chave in ("admin_id", "cliente_id", "gestor_id", "tecnico_id")
    ):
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
                pedido = conexao.execute(
                    """
                    INSERT INTO solicitacoes_acesso (nome, email, unidade_id)
                    SELECT %s, %s, %s
                    WHERE NOT EXISTS (
                        SELECT 1 FROM solicitacoes_acesso
                        WHERE email = %s AND status IN ('Pendente', 'Aprovada')
                    ) AND NOT EXISTS (
                        SELECT 1 FROM usuarios WHERE email = %s
                    )
                    ON CONFLICT (email) WHERE status = 'Pendente'
                    DO NOTHING
                    RETURNING id
                    """,
                    (nome, email, unidade_id, email, email),
                ).fetchone()
                if pedido:
                    token = assinador_primeiro_acesso().dumps(pedido["id"])
                    session["primeiro_acesso"] = token
                    return redirect(url_for("acesso.primeiro_acesso", token=token), code=303)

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
    cadastrar_conta_interna("administrador")


# Cria uma conta de gestor ou técnico pelo terminal do Flask.
@acesso.cli.command("criar-equipe")
@click.argument("perfil", type=click.Choice(["gestor", "tecnico"]))
def criar_equipe(perfil):
    cadastrar_conta_interna(perfil)


# Valida os dados e salva o hash da senha para os dois comandos.
def cadastrar_conta_interna(perfil):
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
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (email) DO NOTHING
            RETURNING id
            """,
            (nome, email, senha_hash, perfil),
        ).fetchone()

    if usuario is None:
        raise click.ClickException("Já existe uma conta com esse e-mail.")

    click.echo(f"Conta de {perfil} criada com ID {usuario[0]}.")

# Assina convites de ativação com a chave do Flask.
def assinador_convite():
    return URLSafeTimedSerializer(
        current_app.secret_key,
        salt="call2help-ativacao-cliente",
    )


# Separa links de acompanhamento dos convites emitidos pela administração.
def assinador_primeiro_acesso():
    return URLSafeTimedSerializer(
        current_app.secret_key,
        salt="call2help-primeiro-acesso",
    )


# Os links de ativação ficam fora do cache e do cabeçalho Referer.
@acesso.after_request
def proteger_links_de_ativacao(resposta):
    if request.endpoint in {
        "acesso.ativar_conta", "acesso.primeiro_acesso", "acesso.convite_cliente"
    }:
        resposta.cache_control.no_store = True
        resposta.headers["Referrer-Policy"] = "no-referrer"
    return resposta


def buscar_pedido_para_convite(pedido_id):
    with psycopg.connect(row_factory=dict_row) as conexao:
        return conexao.execute(
            """
            SELECT s.email
            FROM solicitacoes_acesso AS s
            WHERE s.id = %s AND s.status = 'Aprovada'
              AND NOT EXISTS (
                  SELECT 1 FROM usuarios AS u WHERE u.email = s.email
              )
            """,
            (pedido_id,),
        ).fetchone()


# Gera um convite local para um pedido aprovado que ainda não tem conta.
@acesso.cli.command("gerar-convite")
@click.argument("pedido_id", type=int)
def gerar_convite(pedido_id):
    if buscar_pedido_para_convite(pedido_id) is None:
        raise click.ClickException(
            "O pedido precisa estar aprovado e o e-mail precisa estar sem conta."
        )

    token = assinador_convite().dumps(pedido_id)
    click.echo(f"http://127.0.0.1:5000/ativar-conta/{token}")


# Permite à administração emitir um convite pela tela para um pedido já aprovado.
@acesso.post("/admin/solicitacoes/<int:pedido_id>/convite")
def convite_cliente(pedido_id):
    if "admin_id" not in session:
        return redirect(url_for("acesso.login"), code=303)
    token = session.get("token_decisao")
    if not token or request.form.get("token_decisao") != token:
        abort(403)

    pedido = buscar_pedido_para_convite(pedido_id)
    if pedido is None:
        abort(404, description="Não há um pedido aprovado e aguardando ativação.")

    token = assinador_convite().dumps(pedido_id)
    return render_template(
        "convite_cliente.html",
        nome_projeto="Call2Help",
        email=pedido["email"],
        link=url_for("acesso.ativar_conta", token=token, _external=True),
    )


# O solicitante pode voltar ao mesmo link até criar a senha.
@acesso.route("/primeiro-acesso/<token>", methods=["GET", "POST"])
def primeiro_acesso(token):
    try:
        pedido_id = assinador_primeiro_acesso().loads(token, max_age=30 * 24 * 60 * 60)
    except BadData:
        abort(400, description="Link de primeiro acesso inválido ou expirado.")

    return concluir_ativacao(pedido_id, acompanhamento=True)


# Mantém os convites da administração e do terminal válidos por 24 horas.
@acesso.route("/ativar-conta/<token>", methods=["GET", "POST"])
def ativar_conta(token):
    try:
        pedido_id = assinador_convite().loads(token, max_age=24 * 60 * 60)
    except BadData:
        abort(400, description="Convite inválido ou expirado.")

    return concluir_ativacao(pedido_id)


# A criação da senha depende de uma aprovação válida em ambos os fluxos.
def concluir_ativacao(pedido_id, *, acompanhamento=False):
    erro = ""
    with psycopg.connect(row_factory=dict_row) as conexao:
        pedido = conexao.execute(
            """
            SELECT s.email, s.status,
                   EXISTS (SELECT 1 FROM usuarios AS u WHERE u.email = s.email) AS conta_ativa
            FROM solicitacoes_acesso AS s
            WHERE s.id = %s
            """,
            (pedido_id,),
        ).fetchone()

        if pedido is None:
            abort(404, description="Solicitação não encontrada.")

        if pedido["status"] != "Aprovada" or pedido["conta_ativa"]:
            if acompanhamento and request.method == "GET":
                return render_template(
                    "primeiro_acesso.html",
                    nome_projeto="Call2Help",
                    status=pedido["status"],
                    conta_ativa=pedido["conta_ativa"],
                )
            abort(409, description="A solicitação não está disponível para ativação.")

        if request.method == "POST":
            senha = request.form.get("senha", "")
            confirmacao = request.form.get("confirmacao", "")

            if not 12 <= len(senha) <= 128:
                erro = "Use uma senha de 12 a 128 caracteres."
            elif senha != confirmacao:
                erro = "As senhas precisam ser iguais."
            else:
                # Copia os dados do pedido aprovado e impede uma segunda conta.
                usuario = conexao.execute(
                    """
                    INSERT INTO usuarios (nome, email, senha_hash, perfil, unidade_id)
                    SELECT nome, email, %s, 'cliente', unidade_id
                    FROM solicitacoes_acesso
                    WHERE id = %s AND status = 'Aprovada'
                    ON CONFLICT (email) DO NOTHING
                    RETURNING id
                    """,
                    (generate_password_hash(senha), pedido_id),
                ).fetchone()

                if usuario is None:
                    abort(409, description="Este convite não está mais disponível.")

                session.clear()
                flash("Conta ativada. Entre com seu e-mail e sua senha.")
                return redirect(url_for("acesso.login"), code=303)

    return render_template(
        "ativar_conta.html",
        nome_projeto="Call2Help",
        email=pedido["email"],
        erro=erro,
    )