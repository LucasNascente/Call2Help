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


# A renomeação usa o ID estável da empresa, preservando contas, solicitações e chamados.
@administracao.route("/unidades", methods=["GET", "POST"])
def unidades_legado():
    return redirect(url_for("administracao.empresas"), code=308)


@administracao.route("/empresas", methods=["GET", "POST"])
def empresas():
    erro = ""
    nome = request.form.get("nome", "").strip()
    with psycopg.connect(row_factory=dict_row) as conexao:
        if request.method == "POST":
            if not 1 <= len(nome) <= 120:
                erro = "Informe um nome de empresa com até 120 caracteres."
            else:
                try:
                    with conexao.transaction():
                        if "empresa_id" in request.form or "unidade_id" in request.form:
                            empresa_id = request.form.get("empresa_id" if "empresa_id" in request.form else "unidade_id", type=int)
                            alterada = conexao.execute(
                                "UPDATE empresas SET nome=%s WHERE id=%s AND arquivada_em IS NULL RETURNING id", (nome, empresa_id)
                            ).fetchone()
                            if alterada is None:
                                abort(404)
                        else:
                            conexao.execute("INSERT INTO empresas (nome) VALUES (%s)", (nome,))
                except psycopg.errors.UniqueViolation:
                    erro = "Já existe uma empresa com esse nome."
                else:
                    flash("Empresa salva.")
                    return redirect(url_for("administracao.empresas"), code=303)
        lista = conexao.execute(
            """
            SELECT u.id, u.nome, count(c.id) AS contas
            FROM empresas u LEFT JOIN usuarios c ON c.empresa_id = u.id
            WHERE u.arquivada_em IS NULL
            GROUP BY u.id ORDER BY u.nome, u.id
            """
        ).fetchall()
    return render_template("admin_empresas.html", empresas=lista, erro=erro)


# Retira a empresa e os clientes da operação sem apagar os registros históricos.
@administracao.post("/empresas/<int:empresa_id>/remover")
def remover_empresa(empresa_id):
    if request.form.get("confirmar") != "sim":
        abort(400, description="Confirme a remoção da empresa e das contas vinculadas.")
    with psycopg.connect() as conexao:
        removida = conexao.execute(
            """
            UPDATE empresas SET arquivada_em=CURRENT_TIMESTAMP
            WHERE id=%s AND arquivada_em IS NULL RETURNING id
            """, (empresa_id,),
        ).fetchone()
    if removida is None:
        abort(404)
    flash("Empresa removida e acesso dos clientes bloqueado.")
    return redirect(url_for("administracao.empresas"), code=303)


@administracao.get("/usuarios")
def usuarios():
    papel = request.args.get("perfil", "")
    destino = "administracao.clientes" if papel == "cliente" else "administracao.equipe"
    return redirect(url_for(destino, **request.args.to_dict()), code=302)


@administracao.get("/equipe")
def equipe():
    return listar_contas(clientes=False)


@administracao.get("/clientes")
def clientes():
    return listar_contas(clientes=True)


def listar_contas(*, clientes):
    busca = request.args.get("q", "").strip()
    papeis = ["cliente"] if clientes else ["gestor", "tecnico", "logistica"]
    papel = request.args.get("perfil", "") if not clientes else ""
    if papel not in papeis:
        papel = ""
    with psycopg.connect(row_factory=dict_row) as conexao:
        lista = conexao.execute(
            """
            SELECT c.id, c.nome, c.email, c.perfil, u.nome AS empresa,
                   c.foto_perfil IS NOT NULL AS tem_foto
            FROM usuarios c LEFT JOIN empresas u ON u.id = c.empresa_id
            WHERE c.perfil = ANY(%(papeis)s)
              AND (c.perfil <> 'cliente' OR u.arquivada_em IS NULL)
              AND (%(perfil)s = '' OR c.perfil = %(perfil)s)
              AND (strpos(lower(c.nome), lower(%(busca)s)) > 0
                   OR strpos(lower(c.email), lower(%(busca)s)) > 0
                   OR (%(clientes)s AND strpos(lower(coalesce(u.nome, '')), lower(%(busca)s)) > 0))
            ORDER BY c.nome, c.id
            """, {"papeis": papeis, "perfil": papel, "busca": busca, "clientes": clientes},
        ).fetchall()
    return render_template(
        "admin_usuarios.html", usuarios=lista, perfis=PERFIS, papeis=papeis,
        busca=busca, papel=papel, clientes=clientes,
    )


@administracao.route("/equipe/nova", methods=["GET", "POST"])
def nova_conta():
    erro = ""
    if request.method == "POST":
        try:
            if request.form.get("perfil") not in {"tecnico", "gestor", "logistica"}:
                raise ValueError("Selecione Técnico, Gestor ou Logística.")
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
            return redirect(url_for("administracao.equipe"), code=303)
    return render_template("admin_nova_conta.html", erro=erro)


# Mudar a empresa altera o acesso futuro do cliente e mantém o histórico dos chamados na empresa de origem.
@administracao.route("/usuarios/<int:usuario_id>", methods=["GET", "POST"])
def editar_usuario(usuario_id):
    erro = ""
    with psycopg.connect(row_factory=dict_row) as conexao:
        consulta = """
            SELECT u.id, u.nome, u.email, u.perfil, u.empresa_id, u.nivel_tecnico, u.especialidades
            FROM usuarios AS u LEFT JOIN empresas AS e ON e.id=u.empresa_id
            WHERE u.id=%s AND (u.perfil <> 'cliente' OR e.arquivada_em IS NULL)
        """
        if request.method == "POST":
            consulta += " FOR UPDATE OF u"
        usuario = conexao.execute(consulta, (usuario_id,)).fetchone()
        if usuario is None:
            abort(404)
        destino = "administracao.clientes" if usuario["perfil"] == "cliente" else "administracao.equipe"
        if request.method == "POST":
            nome = request.form.get("nome", "").strip()
            empresa_id = usuario["empresa_id"]
            if not 1 <= len(nome) <= 120:
                erro = "Informe um nome com até 120 caracteres."
            elif usuario["perfil"] == "cliente":
                empresa_id = request.form.get("empresa_id" if "empresa_id" in request.form else "unidade_id", type=int)
                if not conexao.execute("SELECT id FROM empresas WHERE id=%s AND arquivada_em IS NULL FOR SHARE", (empresa_id,)).fetchone():
                    erro = "Selecione uma empresa cadastrada."
            nivel, especialidades = usuario["nivel_tecnico"], usuario["especialidades"]
            if usuario["perfil"] == "tecnico":
                nivel = request.form.get("nivel_tecnico", nivel, type=int)
                especialidades = request.form.get("especialidades", especialidades).strip()
                if nivel not in (1, 2, 3) or len(especialidades) > 160:
                    erro = "Informe um nível de N1 a N3 e até 160 caracteres nas especialidades."
            if not erro:
                conexao.execute(
                    """UPDATE usuarios SET nome=%s, empresa_id=%s, nivel_tecnico=%s, especialidades=%s
                       WHERE id=%s""", (nome, empresa_id, nivel, especialidades, usuario_id),
                )
                flash("Dados da conta atualizados.")
                return redirect(url_for(destino), code=303)
        empresas = conexao.execute("SELECT id, nome FROM empresas WHERE arquivada_em IS NULL ORDER BY nome").fetchall() if usuario["perfil"] == "cliente" else []
    return render_template("admin_editar_usuario.html", usuario=usuario, empresas=empresas, perfis=PERFIS, erro=erro, destino=destino)

# O painel consulta miniaturas pelo ID de cada cadastro ou solicitação.
@administracao.get("/usuarios/<int:usuario_id>/foto")
def foto_usuario(usuario_id):
    with psycopg.connect() as conexao:
        linha = conexao.execute("""
            SELECT u.foto_perfil FROM usuarios u LEFT JOIN empresas e ON e.id=u.empresa_id
            WHERE u.id=%s AND (u.perfil <> 'cliente' OR e.arquivada_em IS NULL)
            """, (usuario_id,)).fetchone()
    return resposta_foto(linha)


@administracao.get("/solicitacoes/<int:pedido_id>/foto")
def foto_solicitacao(pedido_id):
    with psycopg.connect() as conexao:
        linha = conexao.execute(
            """SELECT s.foto_perfil FROM solicitacoes_acesso s JOIN empresas e ON e.id=s.empresa_id
               WHERE s.id=%s AND NOT s.ativada AND e.arquivada_em IS NULL AND s.status IN ('Pendente', 'Aprovada')""", (pedido_id,),
        ).fetchone()
    return resposta_foto(linha)
