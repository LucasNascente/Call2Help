from datetime import datetime
from secrets import compare_digest, token_urlsafe

import psycopg
from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for
from psycopg.rows import dict_row

from perfil import identidade


campo = Blueprint("campo", __name__)


@campo.before_request
def conferir_acesso():
    usuario, papel = identidade()
    if papel not in {"gestor", "tecnico"}:
        abort(403)
    with psycopg.connect() as db:
        if not db.execute("SELECT 1 FROM usuarios WHERE id=%s AND perfil=%s", (usuario, papel)).fetchone():
            abort(403)
    g.campo_usuario = usuario
    g.campo_gestor = papel == "gestor"
    if "token_campo" not in session:
        session["token_campo"] = token_urlsafe(32)
    if request.method == "POST":
        recebido = request.form.get("token_campo", "")
        if not compare_digest(session["token_campo"].encode(), recebido.encode()):
            abort(403)


def chamado_acessivel(db, chamado_id, *, bloquear=False):
    sufixo = " FOR UPDATE OF c" if bloquear else ""
    chamado = db.execute(
        """SELECT c.id, c.titulo, c.status, c.empresa_id, c.equipamento_id,
                  c.tecnico_id, e.nome AS equipamento
           FROM chamados c LEFT JOIN equipamentos e ON e.id=c.equipamento_id
           WHERE c.id=%s AND (%s OR c.tecnico_id=%s)""" + sufixo,
        (chamado_id, g.campo_gestor, g.campo_usuario),
    ).fetchone()
    if not chamado:
        abort(404)
    return chamado


@campo.route("/equipamentos", methods=["GET", "POST"])
def equipamentos():
    if not g.campo_gestor:
        abort(403)
    erro = ""
    with psycopg.connect(row_factory=dict_row) as db:
        if request.method == "POST":
            empresa = request.form.get("empresa_id", type=int)
            patrimonio = request.form.get("patrimonio", "").strip().upper()
            nome = request.form.get("nome", "").strip()
            local = request.form.get("local", "").strip()
            if not (1 <= len(nome) <= 120 and 1 <= len(patrimonio) <= 80 and len(local) <= 200):
                erro = "Preencha o nome e o patrimônio do equipamento."
            else:
                criado = db.execute(
                    """INSERT INTO equipamentos (empresa_id, patrimonio, nome, local)
                       SELECT id, %s, %s, %s FROM empresas WHERE id=%s AND arquivada_em IS NULL
                       ON CONFLICT (empresa_id, patrimonio) DO NOTHING RETURNING id""",
                    (patrimonio, nome, local or None, empresa),
                ).fetchone()
                if criado:
                    return redirect(url_for("campo.equipamento", equipamento_id=criado["id"]), code=303)
                erro = "Selecione uma empresa ativa e um patrimônio ainda sem cadastro nela."
        empresas = db.execute("SELECT id,nome FROM empresas WHERE arquivada_em IS NULL ORDER BY nome").fetchall()
        itens = db.execute(
            """SELECT eq.id, eq.nome, eq.patrimonio, eq.local, e.nome AS empresa
               FROM equipamentos eq JOIN empresas e ON e.id=eq.empresa_id
               ORDER BY e.nome, eq.nome, eq.patrimonio"""
        ).fetchall()
    return render_template("equipamentos.html", equipamentos=itens, empresas=empresas, erro=erro)


@campo.get("/equipamentos/<int:equipamento_id>")
def equipamento(equipamento_id):
    with psycopg.connect(row_factory=dict_row) as db:
        item = db.execute(
            """SELECT eq.*, e.nome AS empresa FROM equipamentos eq JOIN empresas e ON e.id=eq.empresa_id
               WHERE eq.id=%s AND (%s OR EXISTS(
                   SELECT 1 FROM chamados c WHERE c.equipamento_id=eq.id AND c.tecnico_id=%s))""",
            (equipamento_id, g.campo_gestor, g.campo_usuario),
        ).fetchone()
        if not item:
            abort(404)
        historico = db.execute(
            """SELECT c.id, c.titulo, c.status, c.tecnico_id, r.conclusao_atendimento,
                      c.criado_em AT TIME ZONE 'America/Sao_Paulo' AS abertura,
                      (SELECT count(*) FROM visitas_chamado v WHERE v.chamado_id=c.id AND v.status='Realizada') AS visitas
               FROM chamados c LEFT JOIN LATERAL (
                   SELECT conclusao_atendimento FROM relatorios_chamado WHERE chamado_id=c.id ORDER BY id DESC LIMIT 1
               ) r ON true WHERE c.equipamento_id=%s ORDER BY c.criado_em DESC, c.id DESC""",
            (equipamento_id,),
        ).fetchall()
        instalacoes = db.execute(
            """SELECT p.pn, p.nome, r.quantidade, r.chamado_id,
                      r.finalizado_em AT TIME ZONE 'America/Sao_Paulo' AS horario
               FROM retiradas_pecas r JOIN pecas p ON p.id=r.peca_id
               WHERE r.equipamento_id=%s AND r.destino='Instalada'
               ORDER BY r.finalizado_em DESC, r.id DESC""", (equipamento_id,),
        ).fetchall()
    return render_template("equipamento.html", item=item, historico=historico, instalacoes=instalacoes)


def vincular_equipamento(db, chamado):
    if not g.campo_gestor:
        abort(403)
    equipamento_id = request.form.get("equipamento_id", type=int)
    item = db.execute("SELECT id FROM equipamentos WHERE id=%s AND empresa_id=%s",
                      (equipamento_id, chamado["empresa_id"])).fetchone()
    if not item:
        abort(400, description="Selecione um equipamento da empresa do chamado.")
    db.execute("UPDATE chamados SET equipamento_id=%s WHERE id=%s", (equipamento_id, chamado["id"]))


def agendar_visita(db, chamado):
    if not chamado["tecnico_id"]:
        abort(409, description="Atribua um técnico antes de agendar uma visita.")
    try:
        horario = datetime.fromisoformat(request.form.get("horario", ""))
        if horario.tzinfo is not None:
            raise ValueError
    except ValueError:
        abort(400, description="Informe a data e a hora local da visita.")
    db.execute(
        """INSERT INTO visitas_chamado (chamado_id, tecnico_id, agendada_em)
           VALUES (%s,%s,%s::timestamp AT TIME ZONE 'America/Sao_Paulo')""",
        (chamado["id"], chamado["tecnico_id"], horario),
    )


def encerrar_visita(db, chamado, acao):
    visita_id = request.form.get("visita_id", type=int)
    observacao = request.form.get("observacao", "").strip()
    if len(observacao) > 1000 or (acao == "realizar" and not observacao):
        abort(400, description="Informe o resultado da visita em até 1.000 caracteres.")
    atualizada = db.execute(
        """UPDATE visitas_chamado SET status=%s, observacao=%s, encerrada_em=CURRENT_TIMESTAMP
           WHERE id=%s AND chamado_id=%s AND status='Agendada' RETURNING id""",
        ("Realizada" if acao == "realizar" else "Cancelada", observacao or None, visita_id, chamado["id"]),
    ).fetchone()
    if not atualizada:
        abort(409, description="A visita deve estar agendada para ser atualizada.")


@campo.route("/chamados/<int:chamado_id>/campo", methods=["GET", "POST"])
def chamado(chamado_id):
    with psycopg.connect(row_factory=dict_row) as db:
        item = chamado_acessivel(db, chamado_id, bloquear=request.method == "POST")
        editavel = item["status"] in {"Aberto", "Em atendimento"}
        if request.method == "POST":
            acao = request.form.get("acao")
            if acao in {"vincular", "agendar"} and not editavel:
                abort(409, description="O chamado precisa estar em atendimento ou aberto.")
            if acao == "vincular":
                vincular_equipamento(db, item)
            elif acao == "agendar":
                agendar_visita(db, item)
            elif acao in {"realizar", "cancelar"}:
                encerrar_visita(db, item, acao)
            else:
                abort(400)
            flash("Atendimento de campo atualizado.")
            return redirect(url_for("campo.chamado", chamado_id=chamado_id), code=303)

        equipamentos = db.execute(
            "SELECT id,nome,patrimonio FROM equipamentos WHERE empresa_id=%s ORDER BY nome, patrimonio",
            (item["empresa_id"],),
        ).fetchall() if g.campo_gestor and editavel else []
        visitas = db.execute(
            """SELECT v.*, u.nome AS tecnico, v.agendada_em AT TIME ZONE 'America/Sao_Paulo' AS horario
               FROM visitas_chamado v JOIN usuarios u ON u.id=v.tecnico_id
               WHERE chamado_id=%s ORDER BY agendada_em, v.id""", (chamado_id,),
        ).fetchall()
    return render_template("chamado_campo.html", item=item, editavel=editavel, equipamentos=equipamentos, visitas=visitas)
