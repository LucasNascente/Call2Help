from secrets import compare_digest, token_urlsafe

import psycopg
from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from psycopg.rows import dict_row


administracao = Blueprint("administracao", __name__, url_prefix="/admin")


@administracao.before_request
def exigir_administrador():
    admin_id = session.get("admin_id")
    if admin_id is None:
        return redirect(url_for("acesso.login"), code=303)
    with psycopg.connect() as conexao:
        if not conexao.execute(
            "SELECT 1 FROM usuarios WHERE id = %s AND perfil = 'administrador'", (admin_id,)
        ).fetchone():
            abort(403)
    if "token_admin" not in session:
        session["token_admin"] = token_urlsafe(32)
    if request.method == "POST":
        enviado = request.form.get("token_admin", "")
        if not compare_digest(session["token_admin"].encode(), enviado.encode()):
            abort(403)


# A renomeação usa o ID estável da unidade, preservando contas, solicitações e chamados.
@administracao.route("/unidades", methods=["GET", "POST"])
def unidades():
    erro = ""
    nome = request.form.get("nome", "").strip()
    with psycopg.connect(row_factory=dict_row) as conexao:
        if request.method == "POST":
            if not 1 <= len(nome) <= 120:
                erro = "Informe um nome de unidade com até 120 caracteres."
            else:
                try:
                    with conexao.transaction():
                        if "unidade_id" in request.form:
                            unidade_id = request.form.get("unidade_id", type=int)
                            alterada = conexao.execute(
                                "UPDATE unidades SET nome=%s WHERE id=%s RETURNING id", (nome, unidade_id)
                            ).fetchone()
                            if alterada is None:
                                abort(404)
                        else:
                            conexao.execute("INSERT INTO unidades (nome) VALUES (%s)", (nome,))
                except psycopg.errors.UniqueViolation:
                    erro = "Já existe uma unidade com esse nome."
                else:
                    flash("Unidade salva.")
                    return redirect(url_for("administracao.unidades"), code=303)
        lista = conexao.execute(
            """
            SELECT u.id, u.nome, count(c.id) AS contas
            FROM unidades u LEFT JOIN usuarios c ON c.unidade_id = u.id
            GROUP BY u.id ORDER BY u.nome, u.id
            """
        ).fetchall()
    return render_template("admin_unidades.html", unidades=lista, erro=erro)
