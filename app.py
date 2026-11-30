import os
from secrets import token_hex

from dotenv import load_dotenv
from flask import Flask, g, render_template

from acesso import acesso
from administracao import administracao
from arquivos import migrar_arquivos
from banco import configurar_banco
from campo import campo
from chamados import chamados
from logistica import logistica
from painel import painel
from perfil import perfil as perfil_conta
from recuperacao import recuperacao
from seguranca import configurar_seguranca
from solicitacoes import gerar_convite, solicitacoes

load_dotenv()
acesso.cli.add_command(gerar_convite)


def criar_app(config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.getenv("SECRET_KEY"),
        DATABASE_DSN=os.getenv("DATABASE_URL", ""),
        ARQUIVOS_DIR=os.getenv("CALL2HELP_ARQUIVOS"),
        PRODUCAO=os.getenv("CALL2HELP_PRODUCAO") == "1",
    )
    app.config.update(config or {})
    if not app.secret_key:
        if app.config["PRODUCAO"]:
            raise RuntimeError("Defina SECRET_KEY no ambiente antes de iniciar o Call2Help em produção.")
        app.secret_key = token_hex(32)

    configurar_banco(app)
    app.cli.add_command(migrar_arquivos)
    configurar_seguranca(app)
    for blueprint in (recuperacao, acesso, solicitacoes, administracao, perfil_conta, campo, logistica, painel, chamados):
        app.register_blueprint(blueprint)
    app.add_url_rule("/", endpoint="inicio", view_func=inicio)
    app.add_template_global(lambda: g.get("usuario"), "usuario_atual")
    return app


def inicio():
    return render_template("Inicio.html", nome_projeto="Call2Help")


app = criar_app()
