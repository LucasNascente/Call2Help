from secrets import token_urlsafe
import re
import psycopg
from flask import Blueprint, redirect, render_template, request, session, url_for, abort, flash, current_app
from werkzeug.security import check_password_hash, generate_password_hash
from psycopg.rows import dict_row
import click
from time import time
from fotos import preparar_foto
from limites_autenticacao import AVISO_LIMITE, conferir_credencial, limpar_tentativas_da_conta, reservar_tentativa
from senhas import REGRA_SENHA, senha_valida
from seguranca import iniciar_sessao
from itsdangerous import BadData, URLSafeTimedSerializer

acesso = Blueprint("acesso", __name__)

def resposta_limite(template, segundos, **contexto):
    return render_template(template, erro=AVISO_LIMITE, **contexto), 429, {
        "Retry-After": str(segundos),
        "Cache-Control": "no-store",
    }


@acesso.app_context_processor
def regra_de_senha():
    return {"regra_senha": REGRA_SENHA}


# Exibe o formulário e autentica a conta de administrador.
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

    # Mostra os pedidos mais antigos primeiro e carrega as opções de empresa.
    with psycopg.connect(row_factory=dict_row) as conexao:
        pedidos = conexao.execute(
            """
            SELECT s.id, s.nome, s.email, s.empresa_id, s.foto_perfil IS NOT NULL AS tem_foto
            FROM solicitacoes_acesso s JOIN empresas e ON e.id=s.empresa_id
            WHERE s.status = 'Pendente' AND e.arquivada_em IS NULL
            ORDER BY s.criado_em, s.id
            """
        ).fetchall()
        empresas = conexao.execute(
            "SELECT id, nome FROM empresas WHERE arquivada_em IS NULL ORDER BY nome"
        ).fetchall()
        aprovados = conexao.execute(
            """
            SELECT s.id, s.nome, s.email, u.nome AS empresa,
                   s.senha_temporaria_hash IS NULL AS usa_convite, s.foto_perfil IS NOT NULL AS tem_foto
            FROM solicitacoes_acesso AS s
            JOIN empresas AS u ON u.id = s.empresa_id
            WHERE s.status = 'Aprovada' AND NOT s.ativada AND u.arquivada_em IS NULL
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
        empresas=empresas,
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
        empresa_id = None
        if status == "Aprovada":
            empresa_id = request.form.get("empresa_id" if "empresa_id" in request.form else "unidade_id", type=int)
            empresa = conexao.execute(
                "SELECT id FROM empresas WHERE id = %s AND arquivada_em IS NULL FOR SHARE",
                (empresa_id,),
            ).fetchone()
            if empresa is None:
                abort(400, description="Selecione uma empresa cadastrada para aprovar.")

        pedido = conexao.execute(
            """
            UPDATE solicitacoes_acesso
            SET status = %s, empresa_id = COALESCE(%s, empresa_id)
            WHERE id = %s AND status = 'Pendente'
              AND EXISTS (SELECT 1 FROM empresas e WHERE e.id=empresa_id AND e.arquivada_em IS NULL)
            RETURNING id
            """,
            (status, empresa_id, pedido_id),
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
        for chave in ("admin_id", "cliente_id", "gestor_id", "tecnico_id", "logistica_id")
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
    empresa_id = request.form.get("empresa_id" if "empresa_id" in request.form else "unidade_id", type=int)
    temporaria = request.form.get("temporaria", "")
    erro = ""

    with psycopg.connect(row_factory=dict_row) as conexao:
        empresas = conexao.execute(
            "SELECT id, nome FROM empresas WHERE arquivada_em IS NULL ORDER BY nome"
        ).fetchall()

        if request.method == "POST":
            if not nome or len(nome) > 120:
                erro = "Informe seu nome com até 120 caracteres."
            elif len(email) > 254 or not re.fullmatch(
                r"[^@\s]+@[^@\s]+\.[^@\s]+", email
            ):
                erro = "Informe um e-mail válido."
            elif empresa_id not in {empresa["id"] for empresa in empresas}:
                erro = "Selecione uma empresa cadastrada."
            elif not senha_valida(temporaria):
                erro = REGRA_SENHA
            foto = None
            arquivo = request.files.get("foto")
            if not erro and arquivo and arquivo.filename:
                try:
                    foto = preparar_foto(arquivo)
                except ValueError as exc:
                    erro = str(exc)
            if not erro:
                conexao.execute(
                    """
                    INSERT INTO solicitacoes_acesso (nome, email, empresa_id, senha_temporaria_hash, foto_perfil)
                    SELECT %s, %s, e.id, %s, %s
                    FROM empresas e
                    WHERE e.id = %s AND e.arquivada_em IS NULL AND NOT EXISTS (
                        SELECT 1 FROM solicitacoes_acesso
                        WHERE email = %s AND NOT ativada AND status IN ('Pendente', 'Aprovada')
                    ) AND NOT EXISTS (
                        SELECT 1 FROM usuarios WHERE email = %s
                    )
                    ON CONFLICT (email) WHERE status = 'Pendente'
                    DO NOTHING
                    """,
                    (nome, email, generate_password_hash(temporaria), foto, empresa_id, email, email),
                )

                return redirect(url_for("acesso.solicitar_acesso", enviado=1), code=303)

    return render_template(
        "solicitar_acesso.html",
        nome_projeto="Call2Help",
        empresas=empresas,
        nome=nome,
        email=email,
        empresa_id=empresa_id,
        erro=erro,
        enviado=request.method == "GET" and request.args.get("enviado") == "1",
    )

# Cria uma conta de administrador pelo terminal do Flask.
@acesso.cli.command("criar-admin")
def criar_admin():
    cadastrar_conta_interna("administrador")


# Cria uma conta de gestor ou técnico pelo terminal do Flask.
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
        "acesso.ativar_conta", "acesso.primeiro_acesso", "acesso.convite_cliente",
        "acesso.identificar_pedido", "acesso.definir_senha",
    }:
        resposta.cache_control.no_store = True
        resposta.headers["Referrer-Policy"] = "no-referrer"
    return resposta


def buscar_pedido_para_convite(pedido_id):
    with psycopg.connect(row_factory=dict_row) as conexao:
        return conexao.execute(
            """
            SELECT s.email
            FROM solicitacoes_acesso AS s JOIN empresas e ON e.id=s.empresa_id
            WHERE s.id = %s AND e.arquivada_em IS NULL AND s.status = 'Aprovada' AND NOT s.ativada AND s.senha_temporaria_hash IS NULL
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


# A senha temporária identifica o pedido. A autorização para definir a senha dura dez minutos.
@acesso.route("/primeiro-acesso", methods=["GET", "POST"])
def identificar_pedido():
    erro = ""
    if request.method == "POST":
        session.pop("ativacao", None)
        email = request.form.get("email", "").strip().lower()
        temporaria = request.form.get("temporaria", "")
        segundos = reservar_tentativa(email)
        if segundos:
            return resposta_limite("identificar_pedido.html", segundos)

        with psycopg.connect(row_factory=dict_row) as conexao:
            pedido = conexao.execute(
                """
                SELECT s.id, s.status, s.senha_temporaria_hash
                FROM solicitacoes_acesso s JOIN empresas e ON e.id=s.empresa_id
                WHERE s.email = %s AND e.arquivada_em IS NULL AND NOT s.ativada AND s.senha_temporaria_hash IS NOT NULL
                ORDER BY s.id DESC LIMIT 1
                """, (email,),
            ).fetchone()
        hash_salvo = pedido["senha_temporaria_hash"] if pedido else None
        if len(temporaria) > 128 or not conferir_credencial(hash_salvo, temporaria):
            erro = "E-mail ou senha temporária inválidos."
        else:
            limpar_tentativas_da_conta(email)
            if pedido["status"] == "Aprovada":
                session["ativacao"] = [pedido["id"], int(time()), token_urlsafe(32)]
                return redirect(url_for("acesso.definir_senha"), code=303)
            erro = "Aguardando aprovação." if pedido["status"] == "Pendente" else "Solicitação recusada."
    return render_template("identificar_pedido.html", erro=erro)


@acesso.route("/primeiro-acesso/definir-senha", methods=["GET", "POST"])
def definir_senha():
    etapa = session.get("ativacao")
    if not etapa or time() - etapa[1] > 600:
        session.pop("ativacao", None)
        return redirect(url_for("acesso.identificar_pedido"), code=303)
    if request.method == "POST" and request.form.get("token") != etapa[2]:
        abort(403)
    return concluir_ativacao(etapa[0], via_temporaria=True)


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
def concluir_ativacao(pedido_id, *, acompanhamento=False, via_temporaria=False):
    erro = ""
    with psycopg.connect(row_factory=dict_row) as conexao:
        pedido = conexao.execute(
            """
            SELECT s.email, s.status, s.ativada, s.senha_temporaria_hash,
                   EXISTS (SELECT 1 FROM usuarios AS u WHERE u.email = s.email) AS conta_ativa
            FROM solicitacoes_acesso AS s JOIN empresas e ON e.id=s.empresa_id
            WHERE s.id = %s AND e.arquivada_em IS NULL
            FOR UPDATE OF s FOR SHARE OF e
            """,
            (pedido_id,),
        ).fetchone()

        if pedido is None:
            abort(404, description="Solicitação não encontrada.")

        if pedido["ativada"] or (pedido["senha_temporaria_hash"] is not None) != via_temporaria:
            abort(409, description="Este primeiro acesso não está disponível.")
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

            if not senha_valida(senha):
                erro = REGRA_SENHA
            elif via_temporaria and check_password_hash(pedido["senha_temporaria_hash"], senha):
                erro = "Escolha uma senha diferente da temporária."
            elif senha != confirmacao:
                erro = "As senhas precisam ser iguais."
            else:
                # Copia os dados do pedido aprovado e impede uma segunda conta.
                usuario = conexao.execute(
                    """
                    INSERT INTO usuarios (nome, email, senha_hash, perfil, empresa_id, foto_perfil)
                    SELECT nome, email, %s, 'cliente', empresa_id, foto_perfil
                    FROM solicitacoes_acesso
                    WHERE id = %s AND status = 'Aprovada' AND NOT ativada
                    ON CONFLICT (email) DO NOTHING
                    RETURNING id
                    """,
                    (generate_password_hash(senha), pedido_id),
                ).fetchone()

                if usuario is None:
                    abort(409, description="Este convite não está mais disponível.")

                conexao.execute(
                    """UPDATE solicitacoes_acesso SET ativada = true, senha_temporaria_hash = NULL, foto_perfil = NULL
                       WHERE email = %s AND status = 'Aprovada'""", (pedido["email"],),
                )
                session.clear()
                flash("Conta ativada. Entre com seu e-mail e sua senha.")
                return redirect(url_for("acesso.login"), code=303)

    return render_template(
        "ativar_conta.html",
        nome_projeto="Call2Help",
        email=pedido["email"],
        erro=erro,
    )