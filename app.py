from flask import Flask, render_template

app = Flask(__name__)


@app.get("/")
def inicio():
    return render_template("inicio.html", nome_projeto="Call2Help")