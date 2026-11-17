import psycopg
from dotenv import load_dotenv
from flask import Flask, redirect, render_template, request, url_for

load_dotenv()
app = Flask(__name__)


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

        if not titulo or not descricao:
            erro = "Preencha o título e a descrição do chamado."
        else:
            try:
                with psycopg.connect() as conexao:
                    resultado = conexao.execute(
                        """
                        INSERT INTO chamados (titulo, descricao)
                        VALUES (%s, %s)
                        RETURNING id
                        """,
                        (titulo, descricao),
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
    return render_template("meus_chamados.html", nome_projeto="Call2Help")


@app.get("/chamados/<int:chamado_id>")
def detalhes_chamado(chamado_id):
    return render_template(
        "detalhes_chamado.html",
        nome_projeto="Call2Help",
        chamado_id=chamado_id,
    )