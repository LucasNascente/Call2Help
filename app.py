import os

from dotenv import load_dotenv
from flask import Flask, g, render_template
from werkzeug.middleware.proxy_fix import ProxyFix

from acesso import acesso
from administracao import administracao
from arquivos import migrar_arquivos
from banco import configurar_banco
from campo import campo
from categorias import CATEGORIAS
from configuracao import chave_local
from chamados import chamados
from email_fila import configurar_email, email_ativo, validar_email
from logistica import logistica
from metricas import metricas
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
        SECRET_KEY=(os.getenv("SECRET_KEY") or "").strip(),
        ARQUIVO_CHAVE=os.getenv("CALL2HELP_ARQUIVO_CHAVE"),
        PROXY_HTTPS=os.getenv("CALL2HELP_PROXY_HTTPS") == "1",
        TRUSTED_HOSTS=[host.strip() for host in os.getenv("CALL2HELP_HOSTS", "").split(",") if host.strip()] or None,
        DATABASE_DSN=os.getenv("DATABASE_URL", ""),
        ARQUIVOS_DIR=os.getenv("CALL2HELP_ARQUIVOS"),
        PRODUCAO=os.getenv("CALL2HELP_PRODUCAO") == "1",
    )
    configurar_email(app)
    app.config.update(config or {})
    validar_email(app)
    if not app.secret_key:
        if app.config["PRODUCAO"]:
            raise RuntimeError("Defina SECRET_KEY no ambiente antes de iniciar o Call2Help em produção.")
        app.secret_key = chave_local(app.config["ARQUIVO_CHAVE"])
    if app.config["PROXY_HTTPS"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1)

    configurar_banco(app)
    app.cli.add_command(migrar_arquivos)
    configurar_seguranca(app)
    for blueprint in (recuperacao, acesso, solicitacoes, administracao, perfil_conta, campo, logistica, painel, chamados, metricas):
        app.register_blueprint(blueprint)
    app.add_url_rule("/", endpoint="inicio", view_func=inicio)
    app.add_template_global(lambda: g.get("usuario"), "usuario_atual")
    app.add_template_global(CATEGORIAS, "categorias_chamado")
    app.add_template_global(email_ativo)
    return app


def inicio():
    return render_template("Inicio.html", nome_projeto="Call2Help")


app = criar_app()
