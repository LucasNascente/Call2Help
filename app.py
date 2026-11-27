import os

from dotenv import load_dotenv
from flask import Flask, render_template

from acesso import acesso
from administracao import administracao
from campo import campo
from chamados import chamados
from logistica import logistica
from painel import painel
from perfil import perfil as perfil_conta
from recuperacao import recuperacao
from seguranca import configurar_seguranca
from solicitacoes import gerar_convite, solicitacoes


load_dotenv()
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ["SECRET_KEY"]
configurar_seguranca(app)
app.register_blueprint(recuperacao)
acesso.cli.add_command(gerar_convite)
app.register_blueprint(acesso)
app.register_blueprint(solicitacoes)
app.register_blueprint(administracao)
app.register_blueprint(perfil_conta)
app.register_blueprint(campo)
app.register_blueprint(logistica)
app.register_blueprint(painel)
app.register_blueprint(chamados)


# Página inicial do Call2Help.
@app.get("/")
def inicio():
    return render_template("Inicio.html", nome_projeto="Call2Help")
