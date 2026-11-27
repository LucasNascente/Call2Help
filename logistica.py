from secrets import compare_digest, token_urlsafe

import psycopg
from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for
from psycopg.rows import dict_row

from perfil import identidade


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
    if papel not in perfis:
        abort(403)
    with psycopg.connect() as db:
        if not db.execute("SELECT 1 FROM usuarios WHERE id=%s AND perfil=%s", (usuario, papel)).fetchone():
            abort(403)
    g.pecas_usuario = usuario
    g.pecas_gestor = papel == "gestor"
    if papel != "gestor" and "token_pecas" not in session:
        session["token_pecas"] = token_urlsafe(32)
    if request.method == "POST":
        recebido = request.form.get("token_pecas", "")
        if not compare_digest(session["token_pecas"].encode(), recebido.encode()):
            abort(403)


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


def movimentar_reposicao(db, acao):
    if acao == "solicitar":
        peca = peca_por_pn(db)
        db.execute(
            "INSERT INTO reposicoes_pecas(peca_id,quantidade,solicitado_por) VALUES (%s,%s,%s)",
            (peca, quantidade_solicitada(), g.pecas_usuario),
        )
    else:
        recebida = db.execute(
            """UPDATE reposicoes_pecas SET recebido_por=%s, recebido_em=CURRENT_TIMESTAMP
               WHERE id=%s AND recebido_em IS NULL RETURNING peca_id, quantidade""",
            (g.pecas_usuario, request.form.get("reposicao_id", type=int)),
        ).fetchone()
        if not recebida:
            abort(409, description="Essa reposição já foi recebida ou não existe.")
        db.execute("UPDATE pecas SET estoque=estoque+%s WHERE id=%s", (recebida["quantidade"], recebida["peca_id"]))


@logistica.route("/estoque", methods=["GET", "POST"])
def estoque():
    with psycopg.connect(row_factory=dict_row) as db:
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
            elif acao in {"solicitar", "receber"}:
                movimentar_reposicao(db, acao)
            else:
                abort(400)
            flash("Estoque atualizado.")
            return redirect(url_for("logistica.estoque"), code=303)
        pecas = db.execute("SELECT pn,nome,estoque FROM pecas ORDER BY pn").fetchall()
        reposicoes = db.execute(
            """SELECT r.id, r.quantidade, r.recebido_em, p.pn, p.nome
               FROM reposicoes_pecas r JOIN pecas p ON p.id=r.peca_id
               ORDER BY r.recebido_em IS NOT NULL, r.id DESC"""
        ).fetchall()
    return render_template("estoque.html", pecas=pecas, reposicoes=reposicoes)


def retirar_peca(db, chamado):
    if chamado["status"] != "Em atendimento":
        abort(409, description="A retirada exige um chamado em atendimento.")
    peca = peca_por_pn(db)
    qtd = quantidade_solicitada()
    abatido = db.execute(
        "UPDATE pecas SET estoque=estoque-%s WHERE id=%s AND estoque >= %s RETURNING id",
        (qtd, peca, qtd),
    ).fetchone()
    if not abatido:
        abort(409, description="Estoque insuficiente para a retirada.")
    db.execute(
        "INSERT INTO retiradas_pecas(peca_id,chamado_id,quantidade,retirado_por) VALUES (%s,%s,%s,%s)",
        (peca, chamado["id"], qtd, g.pecas_usuario),
    )


def finalizar_retirada(db, chamado, instalar):
    equipamento = chamado["equipamento_id"] if instalar else None
    if instalar and (chamado["status"] != "Em atendimento" or not equipamento):
        abort(409, description="Para registrar a instalação, vincule um equipamento a um chamado em atendimento.")
    retirada = db.execute(
        """UPDATE retiradas_pecas SET destino=%s, equipamento_id=%s, finalizado_por=%s,
                  finalizado_em=CURRENT_TIMESTAMP
           WHERE id=%s AND chamado_id=%s AND destino IS NULL RETURNING peca_id, quantidade""",
        ("Instalada" if instalar else "Devolvida", equipamento, g.pecas_usuario,
         request.form.get("retirada_id", type=int), chamado["id"]),
    ).fetchone()
    if not retirada:
        abort(409, description="A retirada já foi finalizada ou não está neste chamado.")
    if not instalar:
        db.execute("UPDATE pecas SET estoque=estoque+%s WHERE id=%s", (retirada["quantidade"], retirada["peca_id"]))


@logistica.route("/chamados/<int:chamado_id>/pecas", methods=["GET", "POST"])
def chamado_pecas(chamado_id):
    with psycopg.connect(row_factory=dict_row) as db:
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
            if acao == "retirar":
                retirar_peca(db, chamado)
            elif acao in {"instalar", "devolver"}:
                finalizar_retirada(db, chamado, instalar=acao == "instalar")
            else:
                abort(400)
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
