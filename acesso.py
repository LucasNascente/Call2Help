import re

import psycopg
from flask import Blueprint, redirect, render_template, request, url_for
from psycopg.rows import dict_row

acesso = Blueprint("acesso", __name__)


# Exibe o formulário e registra novos pedidos de acesso como pendentes.
@acesso.route("/solicitar-acesso", methods=["GET", "POST"])
def solicitar_acesso():
    nome = request.form.get("nome", "").strip()
    email = request.form.get("email", "").strip().lower()
    unidade_id = request.form.get("unidade_id", type=int)
    erro = ""

    with psycopg.connect(row_factory=dict_row) as conexao:
        unidades = conexao.execute(
            "SELECT id, nome FROM unidades ORDER BY nome"
        ).fetchall()

        if request.method == "POST":
            if not nome or len(nome) > 120:
                erro = "Informe seu nome com até 120 caracteres."
            elif len(email) > 254 or not re.fullmatch(
                r"[^@\s]+@[^@\s]+\.[^@\s]+", email
            ):
                erro = "Informe um e-mail válido."
            elif unidade_id not in {unidade["id"] for unidade in unidades}:
                erro = "Selecione uma unidade cadastrada."
            else:
                conexao.execute(
                    """
                    INSERT INTO solicitacoes_acesso (nome, email, unidade_id)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (email) WHERE status = 'Pendente'
                    DO NOTHING
                    """,
                    (nome, email, unidade_id),
                )
                return redirect(url_for("acesso.solicitar_acesso", enviado=1), code=303)

    return render_template(
        "solicitar_acesso.html",
        nome_projeto="Call2Help",
        unidades=unidades,
        nome=nome,
        email=email,
        unidade_id=unidade_id,
        erro=erro,
        enviado=request.method == "GET" and request.args.get("enviado") == "1",
    )