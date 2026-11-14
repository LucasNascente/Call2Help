from flask import Flask, render_template, request

app = Flask(__name__)


@app.get("/")
def inicio():
    return render_template("inicio.html", nome_projeto="Call2Help")

@app.route("/chamados/novo", methods=["GET", "POST"])
def abrir_chamado():
    titulo = ""
    descricao = ""
    erro = ""
    titulo_validado = ""

    if request.method == "POST":
        titulo = request.form.get("titulo", "").strip()
        descricao = request.form.get("descricao", "").strip()

        if not titulo or not descricao:
            erro = "Preencha o título e a descrição do chamado."
        else:
            titulo_validado = titulo
            titulo = ""
            descricao = ""

    return render_template(
        "abrir_chamado.html",
        nome_projeto="Call2Help",
        titulo=titulo,
        descricao=descricao,
        erro=erro,
        titulo_validado=titulo_validado,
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