from flask import Flask, render_template

app = Flask(__name__)


@app.get("/")
def inicio():
    return render_template("inicio.html", nome_projeto="Call2Help")

@app.get("/chamados/novo")
def abrir_chamado():
    return render_template("abrir_chamado.html", nome_projeto="Call2Help")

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