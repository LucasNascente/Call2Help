import os

import psycopg
from dotenv import load_dotenv
from flask import Flask, abort, g, redirect, render_template, request, session, url_for
from psycopg.rows import dict_row

from acesso import acesso


load_dotenv()
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ["SECRET_KEY"]
app.register_blueprint(acesso)


# Confere a conta e carrega a unidade antes de acessar as rotas do cliente.
@app.before_request
def carregar_cliente_dos_chamados():
    if request.endpoint not in {
        "abrir_chamado", "meus_chamados", "detalhes_chamado"
    }:
        return

    cliente_id = session.get("cliente_id")
    if cliente_id is None:
        return redirect(url_for("acesso.login"), code=303)

    with psycopg.connect(row_factory=dict_row) as conexao:
        g.cliente = conexao.execute(
            """
            SELECT id, unidade_id
            FROM usuarios
            WHERE id = %s AND perfil = 'cliente'
            """,
            (cliente_id,),
        ).fetchone()

    if g.cliente is None:
        session.clear()
        return redirect(url_for("acesso.login"), code=303)


# Calcula a prioridade a partir do impacto e da continuidade da atividade.
def sugerir_prioridade(impacto, atividade_continua):
    if impacto is None or atividade_continua is None:
        return None

    if impacto == "unidade" and not atividade_continua:
        return "Extrema"

    if impacto == "unidade" or not atividade_continua:
        return "Alta"

    return "Baixa"


# Página inicial do Call2Help.
@app.get("/")
def inicio():
    return render_template("Inicio.html", nome_projeto="Call2Help")


# Exibe o formulário no GET e grava o chamado da unidade do cliente no POST.
@app.route("/chamados/novo", methods=["GET", "POST"])
def abrir_chamado():
    titulo = ""
    descricao = ""
    erro = ""

    if request.method == "POST":
        titulo = request.form.get("titulo", "").strip()
        descricao = request.form.get("descricao", "").strip()
        impacto = request.form.get("impacto", "")
        resposta_atividade = request.form.get("atividade_continua", "")

        if not titulo or not descricao:
            erro = "Preencha o título e a descrição do chamado."
        elif impacto not in ("pessoa", "equipe", "unidade"):
            erro = "Selecione quem foi afetado."
        elif resposta_atividade not in ("sim", "nao"):
            erro = "Informe se a atividade consegue continuar."
        else:
            atividade_continua = resposta_atividade == "sim"

            try:
                with psycopg.connect() as conexao:
                    resultado = conexao.execute(
                        """
                        INSERT INTO chamados (
                            titulo, descricao, impacto, atividade_continua,
                            autor_id, unidade_id
                        )
                        VALUES (%s, %s, %s, %s, %s, %s)
                        RETURNING id
                        """,
                        (
                            titulo,
                            descricao,
                            impacto,
                            atividade_continua,
                            g.cliente["id"],
                            g.cliente["unidade_id"],
                        ),
                    )
                    chamado_id = resultado.fetchone()[0]
            except psycopg.Error:
                app.logger.exception("Falha ao gravar chamado")
                erro = "Não foi possível gravar o chamado. Tente novamente."
            else:
                return redirect(
                    url_for("detalhes_chamado", chamado_id=chamado_id),
                    code=303,
                )

    return render_template(
        "abrir_chamado.html",
        nome_projeto="Call2Help",
        titulo=titulo,
        descricao=descricao,
        erro=erro,
    )


# Lista os chamados da unidade do cliente, do mais novo ao mais antigo.
@app.get("/chamados")
def meus_chamados():
    with psycopg.connect(row_factory=dict_row) as conexao:
        chamados = conexao.execute(
            """
            SELECT id, titulo
            FROM chamados
            WHERE unidade_id = %s
            ORDER BY id DESC
            """,
            (g.cliente["unidade_id"],),
        ).fetchall()

    return render_template(
        "meus_chamados.html",
        nome_projeto="Call2Help",
        chamados=chamados,
    )


# Exibe o detalhe e a prioridade de um chamado da unidade do cliente.
@app.get("/chamados/<int:chamado_id>")
def detalhes_chamado(chamado_id):
    with psycopg.connect(row_factory=dict_row) as conexao:
        chamado = conexao.execute(
            """
            SELECT id, titulo, descricao, status, impacto, atividade_continua
            FROM chamados
            WHERE id = %s AND unidade_id = %s
            """,
            (chamado_id, g.cliente["unidade_id"]),
        ).fetchone()

    if chamado is None:
        abort(404)

    prioridade = sugerir_prioridade(
        chamado["impacto"],
        chamado["atividade_continua"],
    )

    return render_template(
        "detalhes_chamado.html",
        nome_projeto="Call2Help",
        chamado=chamado,
        prioridade=prioridade,
    )


# Exibe a fila interna por prioridade e tempo de espera.
@app.get("/fila")
def fila_chamados():
    admin_id = session.get("admin_id")
    if admin_id is None:
        abort(403)

    with psycopg.connect(row_factory=dict_row) as conexao:
        # Confere o perfil atual antes de carregar a fila interna.
        administrador = conexao.execute(
            "SELECT id FROM usuarios WHERE id = %s AND perfil = 'administrador'",
            (admin_id,),
        ).fetchone()
        if administrador is None:
            abort(403)

        chamados = conexao.execute(
            """
            SELECT id, titulo, status, impacto, atividade_continua,
                   FLOOR(EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - criado_em)) / 60)
                       ::integer AS espera_minutos
            FROM chamados
            WHERE status = %s
            ORDER BY criado_em ASC, id ASC
            """,
            ("Aberto",),
        ).fetchall()

    ordem_prioridade = {"Extrema": 0, "Alta": 1, "Baixa": 2, None: 3}

    for chamado in chamados:
        chamado["prioridade"] = sugerir_prioridade(
            chamado["impacto"],
            chamado["atividade_continua"],
        )

    # Entre chamados da mesma prioridade, mantém os mais antigos primeiro.
    chamados.sort(key=lambda chamado: ordem_prioridade[chamado["prioridade"]])

    return render_template(
        "fila_chamados.html",
        nome_projeto="Call2Help",
        chamados=chamados,
    )