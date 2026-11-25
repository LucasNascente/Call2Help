import os
from secrets import compare_digest, token_urlsafe

import psycopg
from dotenv import load_dotenv
from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from psycopg.rows import dict_row

from acesso import acesso


load_dotenv()
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ["SECRET_KEY"]
app.register_blueprint(acesso)


# As rotas de chamados consultam o perfil atual da conta antes de acessar dados.
PERFIS_POR_ROTA = {
    "abrir_chamado": {"cliente"},
    "meus_chamados": {"cliente"},
    "detalhes_chamado": {"cliente", "gestor", "tecnico"},
    "fila_chamados": {"gestor"},
    "atribuir_chamado": {"gestor"},
    "meus_atendimentos": {"tecnico"},
    "resolver_chamado": {"tecnico"},
}
CHAVE_SESSAO = {
    "cliente": "cliente_id",
    "gestor": "gestor_id",
    "tecnico": "tecnico_id",
}


@app.before_request
def carregar_usuario_dos_chamados():
    perfis = PERFIS_POR_ROTA.get(request.endpoint)
    if perfis is None:
        return

    # O administrador usa as rotas de administração. Quem ainda não entrou vai ao login.
    for perfil, chave in CHAVE_SESSAO.items():
        usuario_id = session.get(chave)
        if usuario_id is not None:
            break
    else:
        if session.get("admin_id") is not None:
            abort(403)
        return redirect(url_for("acesso.login"), code=303)

    if perfil not in perfis:
        abort(403)

    with psycopg.connect(row_factory=dict_row) as conexao:
        g.usuario = conexao.execute(
            """
            SELECT id, perfil, unidade_id
            FROM usuarios
            WHERE id = %s AND perfil = %s
            """,
            (usuario_id, perfil),
        ).fetchone()

    if g.usuario is None:
        session.clear()
        return redirect(url_for("acesso.login"), code=303)


# Calcula a prioridade a partir do impacto e da continuidade da atividade.
def sugerir_prioridade(impacto, atividade_continua):
    if impacto is None or atividade_continua is None:
        return None

    if impacto == "unidade" and not atividade_continua:
        return "Extrema"

    if impacto == "unidade" or not atividade_continua:
        return "Alta"

    return "Baixa"


# Página inicial do Call2Help.
@app.get("/")
def inicio():
    return render_template("Inicio.html", nome_projeto="Call2Help")


# Exibe o formulário no GET e grava o chamado da unidade do cliente no POST.
@app.route("/chamados/novo", methods=["GET", "POST"])
def abrir_chamado():
    titulo = ""
    descricao = ""
    erro = ""

    if request.method == "POST":
        titulo = request.form.get("titulo", "").strip()
        descricao = request.form.get("descricao", "").strip()
        impacto = request.form.get("impacto", "")
        resposta_atividade = request.form.get("atividade_continua", "")

        if not titulo or not descricao:
            erro = "Preencha o título e a descrição do chamado."
        elif impacto not in ("pessoa", "equipe", "unidade"):
            erro = "Selecione quem foi afetado."
        elif resposta_atividade not in ("sim", "nao"):
            erro = "Informe se a atividade consegue continuar."
        else:
            atividade_continua = resposta_atividade == "sim"

            try:
                with psycopg.connect() as conexao:
                    resultado = conexao.execute(
                        """
                        INSERT INTO chamados (
                            titulo, descricao, impacto, atividade_continua,
                            autor_id, unidade_id
                        )
                        VALUES (%s, %s, %s, %s, %s, %s)
                        RETURNING id
                        """,
                        (
                            titulo,
                            descricao,
                            impacto,
                            atividade_continua,
                            g.usuario["id"],
                            g.usuario["unidade_id"],
                        ),
                    )
                    chamado_id = resultado.fetchone()[0]
            except psycopg.Error:
                app.logger.exception("Falha ao gravar chamado")
                erro = "Não foi possível gravar o chamado. Tente novamente."
            else:
                return redirect(
                    url_for("detalhes_chamado", chamado_id=chamado_id),
                    code=303,
                )

    return render_template(
        "abrir_chamado.html",
        nome_projeto="Call2Help",
        titulo=titulo,
        descricao=descricao,
        erro=erro,
    )


# Lista os chamados da unidade do cliente, do mais novo ao mais antigo.
@app.get("/chamados")
def meus_chamados():
    with psycopg.connect(row_factory=dict_row) as conexao:
        chamados = conexao.execute(
            """
            SELECT id, titulo
            FROM chamados
            WHERE unidade_id = %s
            ORDER BY id DESC
            """,
            (g.usuario["unidade_id"],),
        ).fetchall()

    return render_template(
        "meus_chamados.html",
        nome_projeto="Call2Help",
        chamados=chamados,
    )


# Clientes consultam a unidade, técnicos consultam suas atribuições e gestores consultam a fila.
@app.get("/chamados/<int:chamado_id>")
def detalhes_chamado(chamado_id):
    perfil = g.usuario["perfil"]
    with psycopg.connect(row_factory=dict_row) as conexao:
        chamado = conexao.execute(
            """
            SELECT c.id, c.titulo, c.descricao, c.status, c.impacto,
                   c.atividade_continua, c.tecnico_id, c.autor_id, u.nome AS responsavel
            FROM chamados AS c
            LEFT JOIN usuarios AS u ON u.id = c.tecnico_id
            WHERE c.id = %s
              AND (%s = 'gestor'
                   OR (%s = 'cliente' AND c.unidade_id = %s)
                   OR (%s = 'tecnico' AND c.tecnico_id = %s))
            """,
            (chamado_id, perfil, perfil, g.usuario["unidade_id"], perfil, g.usuario["id"]),
        ).fetchone()
        if chamado is None:
            abort(404)

        relatorio = None
        if perfil != "cliente" or chamado["autor_id"] == g.usuario["id"]:
            relatorio = conexao.execute(
                """
                SELECT diagnostico, servico_realizado, resultado_teste
                FROM relatorios_chamado
                WHERE chamado_id = %s
                ORDER BY id DESC
                LIMIT 1
                """,
                (chamado_id,),
            ).fetchone()

        token_resolucao = None
        if perfil == "tecnico" and chamado["status"] == "Em atendimento":
            if "token_resolucao" not in session:
                session["token_resolucao"] = token_urlsafe(32)
            token_resolucao = session["token_resolucao"]

        tecnicos = []
        token_atribuicao = None
        if perfil == "gestor" and chamado["status"] in ("Aberto", "Em atendimento"):
            tecnicos = conexao.execute(
                """
                SELECT u.id, u.nome, count(c.id) AS ativos
                FROM usuarios AS u
                LEFT JOIN chamados AS c
                    ON c.tecnico_id = u.id AND c.status = 'Em atendimento'
                WHERE u.perfil = 'tecnico'
                GROUP BY u.id
                ORDER BY ativos, u.nome, u.id
                """
            ).fetchall()
            if tecnicos:
                if "token_atribuicao" not in session:
                    session["token_atribuicao"] = token_urlsafe(32)
                token_atribuicao = session["token_atribuicao"]

    voltar_por_perfil = {
        "cliente": ("meus_chamados", "Chamados"),
        "gestor": ("fila_chamados", "Fila de chamados"),
        "tecnico": ("meus_atendimentos", "Meus atendimentos"),
    }
    rota_voltar, rotulo_voltar = voltar_por_perfil[perfil]
    return render_template(
        "detalhes_chamado.html",
        nome_projeto="Call2Help",
        chamado=chamado,
        prioridade=sugerir_prioridade(chamado["impacto"], chamado["atividade_continua"]),
        tecnicos=tecnicos,
        token_atribuicao=token_atribuicao,
        relatorio=relatorio,
        token_resolucao=token_resolucao,
        rota_voltar=rota_voltar,
        rotulo_voltar=rotulo_voltar,
    )

# Registra o relatório e muda o status juntos, apenas para o técnico responsável.
@app.post("/chamados/<int:chamado_id>/resolver")
def resolver_chamado(chamado_id):
    token = session.get("token_resolucao")
    enviado = request.form.get("token_resolucao", "")
    if not token or not compare_digest(token.encode(), enviado.encode()):
        abort(403)

    diagnostico = request.form.get("diagnostico", "").strip()
    servico = request.form.get("servico_realizado", "").strip()
    resultado = request.form.get("resultado_teste", "").strip()

    if any(not 1 <= len(texto) <= 4000 for texto in (diagnostico, servico, resultado)):
        abort(400, description="Preencha os três campos com até 4.000 caracteres cada.")
    if request.form.get("teste_aprovado") != "sim":
        abort(400, description="Confirme que o teste foi aprovado.")

    tecnico_id = g.usuario["id"]
    with psycopg.connect() as conexao:
        # A condição evita resolver duas vezes ou após uma redistribuição.
        chamado = conexao.execute(
            """
            UPDATE chamados
            SET status = 'Resolvido'
            WHERE id = %s AND tecnico_id = %s AND status = 'Em atendimento'
            RETURNING id
            """,
            (chamado_id, tecnico_id),
        ).fetchone()
        if chamado is None:
            abort(409, description="O chamado não está disponível para resolução.")

        conexao.execute(
            """
            INSERT INTO relatorios_chamado (
                chamado_id, tecnico_id, diagnostico, servico_realizado, resultado_teste
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (chamado_id, tecnico_id, diagnostico, servico, resultado),
        )

    flash("Chamado resolvido. O relatório está disponível no portal.")
    return redirect(url_for("detalhes_chamado", chamado_id=chamado_id), code=303)

# Grava a atribuição e o histórico juntos, inclusive em caso de redistribuição.
@app.post("/chamados/<int:chamado_id>/atribuir")
def atribuir_chamado(chamado_id):
    token = session.get("token_atribuicao")
    enviado = request.form.get("token_atribuicao", "")
    if not token or not compare_digest(token.encode(), enviado.encode()):
        abort(403)

    tecnico_id = request.form.get("tecnico_id", type=int)
    with psycopg.connect() as conexao:
        tecnico = conexao.execute(
            "SELECT id FROM usuarios WHERE id = %s AND perfil = 'tecnico' FOR SHARE",
            (tecnico_id,),
        ).fetchone()
        if tecnico is None:
            abort(400, description="Selecione um técnico cadastrado.")

        chamado = conexao.execute(
            "SELECT status, tecnico_id FROM chamados WHERE id = %s FOR UPDATE",
            (chamado_id,),
        ).fetchone()
        if chamado is None:
            abort(404)
        status, tecnico_atual = chamado
        if status not in ("Aberto", "Em atendimento"):
            abort(409, description="Este chamado está fora da fila de atendimento.")

        if tecnico_atual != tecnico_id or status != "Em atendimento":
            conexao.execute(
                """
                UPDATE chamados
                SET tecnico_id = %s, status = 'Em atendimento'
                WHERE id = %s
                """,
                (tecnico_id, chamado_id),
            )
            conexao.execute(
                """
                INSERT INTO atribuicoes_chamados (chamado_id, gestor_id, tecnico_id)
                VALUES (%s, %s, %s)
                """,
                (chamado_id, g.usuario["id"], tecnico_id),
            )

    flash("Chamado atualizado.")
    return redirect(url_for("detalhes_chamado", chamado_id=chamado_id), code=303)


# O técnico vê apenas os chamados que estão atribuídos à sua conta.
@app.get("/meus-atendimentos")
def meus_atendimentos():
    with psycopg.connect(row_factory=dict_row) as conexao:
        chamados = conexao.execute(
            """
            SELECT id, titulo, status, impacto, atividade_continua
            FROM chamados
            WHERE tecnico_id = %s
            ORDER BY id DESC
            """,
            (g.usuario["id"],),
        ).fetchall()

    for chamado in chamados:
        chamado["prioridade"] = sugerir_prioridade(
            chamado["impacto"], chamado["atividade_continua"]
        )

    return render_template(
        "meus_chamados.html",
        nome_projeto="Call2Help",
        chamados=chamados,
        atendimentos=True,
    )


# Exibe os chamados em aberto e em atendimento para o gestor.
@app.get("/fila")
def fila_chamados():
    with psycopg.connect(row_factory=dict_row) as conexao:
        chamados = conexao.execute(
            """
            SELECT c.id, c.titulo, c.status, c.impacto, c.atividade_continua,
                   u.nome AS responsavel,
                   FLOOR(EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - c.criado_em)) / 60)
                       ::integer AS espera_minutos
            FROM chamados AS c
            LEFT JOIN usuarios AS u ON u.id = c.tecnico_id
            WHERE c.status IN ('Aberto', 'Em atendimento')
            ORDER BY c.criado_em ASC, c.id ASC
            """,
        ).fetchall()

    ordem_prioridade = {"Extrema": 0, "Alta": 1, "Baixa": 2, None: 3}

    for chamado in chamados:
        chamado["prioridade"] = sugerir_prioridade(
            chamado["impacto"],
            chamado["atividade_continua"],
        )

    # Entre chamados da mesma prioridade, mantém os mais antigos primeiro.
    chamados.sort(key=lambda chamado: ordem_prioridade[chamado["prioridade"]])

    return render_template(
        "fila_chamados.html",
        nome_projeto="Call2Help",
        chamados=chamados,
    )