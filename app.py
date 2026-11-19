import psycopg
from dotenv import load_dotenv
from flask import Flask, abort, redirect, render_template, request, url_for
from psycopg.rows import dict_row
from acesso import acesso
import os

load_dotenv()
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ["SECRET_KEY"]
app.register_blueprint(acesso)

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


# Exibe o formulário no GET e valida e grava o chamado no POST.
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
                            titulo, descricao, impacto, atividade_continua
                        )
                        VALUES (%s, %s, %s, %s)
                        RETURNING id
                        """,
                        (titulo, descricao, impacto, atividade_continua),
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


# Exibe a lista de chamados cadastrados, com os mais recentes primeiro.
@app.get("/chamados")
def meus_chamados():
    with psycopg.connect(row_factory=dict_row) as conexao:
        chamados = conexao.execute(
            "SELECT id, titulo FROM chamados ORDER BY id DESC"
        ).fetchall()

    return render_template(
        "meus_chamados.html",
        nome_projeto="Call2Help",
        chamados=chamados,
    )


# Busca um chamado pelo ID e exibe seus detalhes e a prioridade sugerida.
@app.get("/chamados/<int:chamado_id>")
def detalhes_chamado(chamado_id):
    with psycopg.connect(row_factory=dict_row) as conexao:
        chamado = conexao.execute(
            """
            SELECT id, titulo, descricao, status, impacto, atividade_continua
            FROM chamados
            WHERE id = %s
            """,
            (chamado_id,),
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


# Exibe a fila de chamados abertos com prioridade e tempo de espera.
@app.get("/fila")
def fila_chamados():
    with psycopg.connect(row_factory=dict_row) as conexao:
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