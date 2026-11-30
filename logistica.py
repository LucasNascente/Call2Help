from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from psycopg.rows import dict_row

from autenticacao import identidade, verificar_perfil

from banco import banco
from estoque import ConflitoEstoque, finalizar_retirada, receber_reposicao, retirar_peca, solicitar_reposicao
from paginacao import intervalo, pagina_atual, paginar


logistica = Blueprint("logistica", __name__)


@logistica.before_request
def conferir_acesso():
    usuario, papel = identidade()
    if request.endpoint == "logistica.estoque":
        perfis = {"logistica"}
    elif request.method == "POST":
        perfis = {"tecnico"}
    else:
        perfis = {"gestor", "tecnico"}
    resposta = verificar_perfil(*perfis)
    if resposta is not None:
        return resposta
    g.pecas_usuario = usuario
    g.pecas_gestor = papel == "gestor"


def quantidade_solicitada():
    qtd = request.form.get("quantidade", type=int)
    if qtd is None or not 1 <= qtd <= 100000:
        abort(400, description="Informe uma quantidade de 1 a 100.000.")
    return qtd


def peca_por_pn(db):
    pn = request.form.get("pn", "").strip().upper()
    peca = db.execute("SELECT id FROM pecas WHERE pn=%s", (pn,)).fetchone()
    if not peca:
        abort(400, description="Informe um PN cadastrado.")
    return peca["id"]


@logistica.route("/estoque", methods=["GET", "POST"])
def estoque():
    pagina = pagina_atual()
    pagina_reposicoes = pagina_atual("pagina_reposicoes")
    with banco(row_factory=dict_row) as db:
        if request.method == "POST":
            acao = request.form.get("acao")
            if acao == "cadastrar":
                pn = request.form.get("pn", "").strip().upper()
                nome = request.form.get("nome", "").strip()
                if not (1 <= len(pn) <= 80 and 1 <= len(nome) <= 120):
                    abort(400, description="Preencha o PN e o nome da peça.")
                nova = db.execute(
                    "INSERT INTO pecas(pn,nome) VALUES (%s,%s) ON CONFLICT (pn) DO NOTHING RETURNING id",
                    (pn, nome),
                ).fetchone()
                if not nova:
                    abort(409, description="Esse PN já está cadastrado.")
            elif acao == "solicitar":
                solicitar_reposicao(db, peca_por_pn(db), quantidade_solicitada(), g.pecas_usuario)
            elif acao == "receber":
                try:
                    receber_reposicao(db, request.form.get("reposicao_id", type=int), g.pecas_usuario)
                except ConflitoEstoque as erro:
                    abort(409, description=str(erro))
            else:
                abort(400)
            flash("Estoque atualizado.")
            return redirect(url_for("logistica.estoque"), code=303)
        pecas = db.execute("SELECT pn,nome,estoque FROM pecas ORDER BY pn LIMIT %s OFFSET %s", intervalo(pagina)).fetchall()
        reposicoes = db.execute(
            """SELECT r.id, r.quantidade, r.recebido_em, p.pn, p.nome
               FROM reposicoes_pecas r JOIN pecas p ON p.id=r.peca_id
               ORDER BY r.recebido_em IS NOT NULL, r.id DESC LIMIT %s OFFSET %s""", intervalo(pagina_reposicoes)
        ).fetchall()
    pecas, navegacao = paginar(pecas, pagina)
    reposicoes, navegacao_reposicoes = paginar(reposicoes, pagina_reposicoes, "pagina_reposicoes")
    return render_template(
        "estoque.html", pecas=pecas, reposicoes=reposicoes,
        navegacao=navegacao, navegacao_reposicoes=navegacao_reposicoes,
    )


@logistica.route("/chamados/<int:chamado_id>/pecas", methods=["GET", "POST"])
def chamado_pecas(chamado_id):
    with banco(row_factory=dict_row) as db:
        consulta = """SELECT c.id, c.titulo, c.status, c.equipamento_id, e.nome AS equipamento
                      FROM chamados c LEFT JOIN equipamentos e ON e.id=c.equipamento_id
                      WHERE c.id=%s AND (%s OR c.tecnico_id=%s)"""
        if request.method == "POST":
            consulta += " FOR UPDATE OF c"
        chamado = db.execute(consulta, (chamado_id, g.pecas_gestor, g.pecas_usuario)).fetchone()
        if not chamado:
            abort(404)
        if request.method == "POST":
            acao = request.form.get("acao")
            try:
                if acao == "retirar":
                    retirar_peca(db, chamado, peca_por_pn(db), quantidade_solicitada(), g.pecas_usuario)
                elif acao in {"instalar", "devolver"}:
                    finalizar_retirada(
                        db, chamado, request.form.get("retirada_id", type=int), g.pecas_usuario,
                        instalar=acao == "instalar",
                    )
                else:
                    abort(400)
            except ConflitoEstoque as erro:
                abort(409, description=str(erro))
            flash("Movimentação de peça registrada.")
            return redirect(url_for("logistica.chamado_pecas", chamado_id=chamado_id), code=303)

        pecas = []
        if not g.pecas_gestor:
            pecas = db.execute("SELECT pn,nome,estoque FROM pecas WHERE estoque>0 ORDER BY pn").fetchall()
        retiradas = db.execute(
            """SELECT r.id, r.quantidade, r.destino, p.pn, p.nome,
                      u.nome AS responsavel, e.nome AS equipamento
               FROM retiradas_pecas r JOIN pecas p ON p.id=r.peca_id
               JOIN usuarios u ON u.id=r.retirado_por
               LEFT JOIN equipamentos e ON e.id=r.equipamento_id
               WHERE r.chamado_id=%s ORDER BY r.id DESC""", (chamado_id,),
        ).fetchall()
    return render_template("chamado_pecas.html", chamado=chamado, pecas=pecas, retiradas=retiradas)
