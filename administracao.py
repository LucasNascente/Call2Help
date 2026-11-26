from secrets import compare_digest, token_urlsafe

import psycopg
from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from psycopg.rows import dict_row

from acesso import criar_conta_interna
from fotos import resposta_foto


PERFIS = {"administrador": "Administrador", "gestor": "Gestor", "tecnico": "Técnico", "cliente": "Cliente", "logistica": "Logística"}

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


@administracao.get("/usuarios")
def usuarios():
    busca = request.args.get("q", "").strip()
    papel = request.args.get("perfil", "")
    with psycopg.connect(row_factory=dict_row) as conexao:
        lista = conexao.execute(
            """
            SELECT c.id, c.nome, c.email, c.perfil, c.unidade_id, u.nome AS unidade,
                   c.foto_perfil IS NOT NULL AS tem_foto
            FROM usuarios c LEFT JOIN unidades u ON u.id = c.unidade_id
            WHERE (%(perfil)s = '' OR c.perfil = %(perfil)s)
              AND (strpos(lower(c.nome), lower(%(busca)s)) > 0
                   OR strpos(lower(c.email), lower(%(busca)s)) > 0
                   OR strpos(lower(coalesce(u.nome, '')), lower(%(busca)s)) > 0)
            ORDER BY c.nome, c.id
            """, {"perfil": papel, "busca": busca},
        ).fetchall()
    return render_template("admin_usuarios.html", usuarios=lista, perfis=PERFIS, busca=busca, papel=papel)


@administracao.route("/equipe/nova", methods=["GET", "POST"])
def nova_conta():
    erro = ""
    if request.method == "POST":
        try:
            if request.form.get("perfil") not in {"tecnico", "gestor"}:
                raise ValueError("Selecione Técnico ou Gestor.")
            criar_conta_interna(
                request.form.get("nome", "").strip(),
                request.form.get("email", "").strip().lower(),
                request.form.get("senha", ""),
                request.form.get("perfil", ""),
            )
        except ValueError as exc:
            erro = str(exc)
        else:
            flash("Conta da equipe cadastrada.")
            return redirect(url_for("administracao.usuarios"), code=303)
    return render_template("admin_nova_conta.html", erro=erro)


# Mudar a unidade altera o acesso futuro do cliente e mantém o histórico dos chamados na unidade de origem.
@administracao.route("/usuarios/<int:usuario_id>", methods=["GET", "POST"])
def editar_usuario(usuario_id):
    erro = ""
    with psycopg.connect(row_factory=dict_row) as conexao:
        consulta = "SELECT id, nome, email, perfil, unidade_id FROM usuarios WHERE id=%s"
        if request.method == "POST":
            consulta += " FOR UPDATE"
        usuario = conexao.execute(consulta, (usuario_id,)).fetchone()
        if usuario is None:
            abort(404)
        if request.method == "POST":
            nome = request.form.get("nome", "").strip()
            unidade_id = usuario["unidade_id"]
            if not 1 <= len(nome) <= 120:
                erro = "Informe um nome com até 120 caracteres."
            elif usuario["perfil"] == "cliente":
                unidade_id = request.form.get("unidade_id", type=int)
                if not conexao.execute("SELECT id FROM unidades WHERE id=%s FOR KEY SHARE", (unidade_id,)).fetchone():
                    erro = "Selecione uma unidade cadastrada."
            if not erro:
                conexao.execute("UPDATE usuarios SET nome=%s, unidade_id=%s WHERE id=%s", (nome, unidade_id, usuario_id))
                flash("Dados da conta atualizados.")
                return redirect(url_for("administracao.usuarios"), code=303)
        unidades = conexao.execute("SELECT id, nome FROM unidades ORDER BY nome").fetchall() if usuario["perfil"] == "cliente" else []
    return render_template("admin_editar_usuario.html", usuario=usuario, unidades=unidades, perfis=PERFIS, erro=erro)

# O painel consulta miniaturas pelo ID de cada cadastro ou solicitação.
@administracao.get("/usuarios/<int:usuario_id>/foto")
def foto_usuario(usuario_id):
    with psycopg.connect() as conexao:
        linha = conexao.execute("SELECT foto_perfil FROM usuarios WHERE id=%s", (usuario_id,)).fetchone()
    return resposta_foto(linha)


@administracao.get("/solicitacoes/<int:pedido_id>/foto")
def foto_solicitacao(pedido_id):
    with psycopg.connect() as conexao:
        linha = conexao.execute(
            """SELECT foto_perfil FROM solicitacoes_acesso
               WHERE id=%s AND NOT ativada AND status IN ('Pendente', 'Aprovada')""", (pedido_id,),
        ).fetchone()
    return resposta_foto(linha)
