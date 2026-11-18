import psycopg
from dotenv import load_dotenv
from flask import Flask, abort, redirect, render_template, request, url_for
from psycopg.rows import dict_row

load_dotenv()
app = Flask(__name__)

def sugerir_prioridade(impacto, atividade_continua):
    if impacto == "unidade" and not atividade_continua:
        return "Extrema"

    if impacto == "unidade" or not atividade_continua:
        return "Alta"

    return "Baixa"


@app.get("/")
def inicio():
    return render_template("inicio.html", nome_projeto="Call2Help")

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

    prioridade = None
    if chamado["impacto"] is not None and chamado["atividade_continua"] is not None:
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