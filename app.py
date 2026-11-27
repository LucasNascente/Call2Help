import os
from secrets import compare_digest, token_urlsafe
from io import BytesIO
from xml.sax.saxutils import escape
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate
import psycopg
from dotenv import load_dotenv
from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for, send_file
from psycopg.rows import dict_row

from acesso import acesso
from administracao import administracao
from conversa import ler_anexo, listar_historico, participantes_da_conversa
from fotos import preparar_foto, resposta_foto
from perfil import perfil as perfil_conta
from campo import campo
from logistica import logistica
from painel import painel
from recuperacao import recuperacao
from seguranca import configurar_seguranca


load_dotenv()
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ["SECRET_KEY"]
configurar_seguranca(app)
app.register_blueprint(recuperacao)
app.register_blueprint(acesso)
app.register_blueprint(administracao)
app.register_blueprint(perfil_conta)
app.register_blueprint(campo)
app.register_blueprint(logistica)
app.register_blueprint(painel)


# As rotas de chamados consultam o perfil atual da conta antes de acessar dados.
PERFIS_POR_ROTA = {
    "abrir_chamado": {"cliente"},
    "meus_chamados": {"cliente"},
    "detalhes_chamado": {"cliente", "gestor", "tecnico"},
    "enviar_mensagem": {"cliente", "tecnico"},
    "participantes_chamado": {"cliente"},
    "baixar_anexo_mensagem": {"cliente", "tecnico", "gestor"},
    "foto_chamado": {"cliente", "gestor", "tecnico"},
    "fila_chamados": {"gestor"},
    "equipe_gestor": {"gestor", "tecnico", "logistica"},
    "atribuir_chamado": {"gestor"},
    "meus_atendimentos": {"tecnico"},
    "resolver_chamado": {"tecnico"},
    "baixar_relatorio": {"cliente", "gestor", "tecnico"},
    "responder_relatorio": {"cliente"},
}
CHAVE_SESSAO = {
    "cliente": "cliente_id",
    "gestor": "gestor_id",
    "tecnico": "tecnico_id",
    "logistica": "logistica_id",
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
            SELECT u.id, u.perfil, u.empresa_id
            FROM usuarios u LEFT JOIN empresas e ON e.id=u.empresa_id
            WHERE u.id = %s AND u.perfil = %s
              AND (u.perfil <> 'cliente' OR e.arquivada_em IS NULL)
            """,
            (usuario_id, perfil),
        ).fetchone()

    if g.usuario is None:
        session.clear()
        return redirect(url_for("acesso.login"), code=303)


# Página inicial do Call2Help.
@app.get("/")
def inicio():
    return render_template("Inicio.html", nome_projeto="Call2Help")


# Exibe o formulário no GET e grava o chamado da empresa do cliente no POST.
@app.route("/chamados/novo", methods=["GET", "POST"])
def abrir_chamado():
    titulo = ""
    descricao = ""
    local_atendimento = ""
    erro = ""

    if request.method == "POST":
        titulo = request.form.get("titulo", "").strip()
        descricao = request.form.get("descricao", "").strip()
        local_atendimento = request.form.get("local_atendimento", "").strip()
        impacto = request.form.get("impacto", "")
        resposta_atividade = request.form.get("atividade_continua", "")

        if not titulo or not descricao:
            erro = "Preencha o título e a descrição do chamado."
        elif not 1 <= len(local_atendimento) <= 200:
            erro = "Informe um local de atendimento com até 200 caracteres."
        elif impacto not in ("pessoa", "equipe", "unidade"):
            erro = "Selecione quem foi afetado."
        elif resposta_atividade not in ("sim", "nao"):
            erro = "Informe se a atividade consegue continuar."
        foto = None
        arquivo = request.files.get("foto_problema")
        if not erro and arquivo and arquivo.filename:
            try:
                foto = preparar_foto(arquivo, tamanho=1280)
            except ValueError as exc:
                erro = str(exc)

        if not erro:
            atividade_continua = resposta_atividade == "sim"

            try:
                with psycopg.connect() as conexao:
                    resultado = conexao.execute(
                        """
                        INSERT INTO chamados (
                            titulo, descricao, impacto, atividade_continua,
                            autor_id, empresa_id, local_atendimento, foto_problema
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        RETURNING id
                        """,
                        (
                            titulo,
                            descricao,
                            impacto,
                            atividade_continua,
                            g.usuario["id"],
                            g.usuario["empresa_id"],
                            local_atendimento,
                            foto,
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
        local_atendimento=local_atendimento,
        erro=erro,
    )


# Lista os chamados da empresa do cliente, do mais novo ao mais antigo.
@app.get("/chamados")
def meus_chamados():
    with psycopg.connect(row_factory=dict_row) as conexao:
        chamados = conexao.execute(
            """
            SELECT c.id, c.titulo,
                   EXISTS (SELECT 1 FROM participantes_chamado p
                           WHERE p.chamado_id=c.id AND p.cliente_id=%s) AS convidado
            FROM chamados c
            WHERE c.empresa_id = %s
            ORDER BY c.id DESC
            """,
            (g.usuario["id"], g.usuario["empresa_id"]),
        ).fetchall()

    return render_template(
        "meus_chamados.html",
        nome_projeto="Call2Help",
        chamados=chamados,
    )


# O detalhe e a foto usam a mesma regra de acesso ao chamado.
ACESSO_CHAMADO = """
    (%(perfil)s = 'gestor'
     OR (%(perfil)s = 'cliente' AND c.empresa_id = %(empresa)s)
     OR (%(perfil)s = 'tecnico' AND c.tecnico_id = %(usuario)s))
"""


def parametros_chamado(chamado_id):
    return {"chamado": chamado_id, "perfil": g.usuario["perfil"],
            "empresa": g.usuario["empresa_id"], "usuario": g.usuario["id"]}


@app.get("/chamados/<int:chamado_id>/foto")
def foto_chamado(chamado_id):
    with psycopg.connect() as conexao:
        foto = conexao.execute(
            f"SELECT c.foto_problema FROM chamados c WHERE c.id=%(chamado)s AND {ACESSO_CHAMADO}",
            parametros_chamado(chamado_id),
        ).fetchone()
    return resposta_foto(foto)


# Clientes consultam a empresa, técnicos consultam suas atribuições e gestores consultam a fila.
@app.get("/chamados/<int:chamado_id>")
def detalhes_chamado(chamado_id):
    perfil = g.usuario["perfil"]
    with psycopg.connect(row_factory=dict_row) as conexao:
        chamado = conexao.execute(
            f"""
            SELECT c.id, c.titulo, c.descricao, c.status, c.impacto,
                   c.local_atendimento, e.nome AS empresa, c.foto_problema IS NOT NULL AS tem_foto,
                   c.nivel_exigido, u.nivel_tecnico AS nivel_responsavel,
                   s.prioridade, s.horas AS sla_horas, s.prazo_local AS sla_prazo, s.situacao AS sla_situacao,
                   c.atividade_continua, c.tecnico_id, c.autor_id, u.nome AS responsavel,
                   autor.email AS email_contato, autor.telefone AS telefone_contato,
                   EXISTS (SELECT 1 FROM participantes_chamado p
                           WHERE p.chamado_id=c.id AND p.cliente_id=%(usuario)s) AS convidado
            FROM chamados AS c
            LEFT JOIN usuarios AS u ON u.id = c.tecnico_id
            LEFT JOIN empresas AS e ON e.id = c.empresa_id
            LEFT JOIN usuarios AS autor ON autor.id = c.autor_id
            JOIN sla_chamados AS s ON s.id = c.id
            WHERE c.id = %(chamado)s AND {ACESSO_CHAMADO}
            """,
            parametros_chamado(chamado_id),
        ).fetchone()
        if chamado is None:
            abort(404)

        participante = participantes_da_conversa(chamado, g.usuario)
        visualizacoes = None
        if perfil == "cliente" and participante:
            visualizacoes = conexao.execute(
                """
                SELECT u.nome, v.perfil, v.visualizada_em,
                       v.visualizada_em AT TIME ZONE 'America/Sao_Paulo' AS horario
                FROM visualizacoes_chamado v JOIN usuarios u ON u.id=v.usuario_id
                WHERE v.chamado_id=%s ORDER BY v.visualizada_em, v.usuario_id, v.perfil
                """, (chamado_id,),
            ).fetchall()
        elif perfil in {"gestor", "tecnico"} and request.method == "GET":
            proposito = request.headers.get("Sec-Purpose", "") + " " + request.headers.get("Purpose", "")
            if "prefetch" not in proposito.lower():
                conexao.execute(
                    """
                    INSERT INTO visualizacoes_chamado (chamado_id, usuario_id, perfil)
                    SELECT c.id, %(usuario)s, %(perfil)s FROM chamados c
                    WHERE c.id=%(chamado)s AND (%(perfil)s = 'gestor' OR c.tecnico_id=%(usuario)s)
                    ON CONFLICT DO NOTHING
                    """, parametros_chamado(chamado_id),
                )

        historico = listar_historico(conexao, chamado_id) if participante or perfil == "gestor" else None
        token_mensagem = None
        if participante and chamado["status"] != "Encerrado":
            if "token_mensagem" not in session:
                session["token_mensagem"] = token_urlsafe(32)
            token_mensagem = session["token_mensagem"]

        convidados = []
        pode_convidar = perfil == "cliente" and chamado["autor_id"] == g.usuario["id"] and token_mensagem
        if pode_convidar:
            convidados = conexao.execute(
                """
                SELECT u.id, u.nome, u.email FROM participantes_chamado p
                JOIN usuarios u ON u.id=p.cliente_id
                WHERE p.chamado_id=%s AND u.empresa_id=%s ORDER BY u.nome, u.id
                """, (chamado_id, g.usuario["empresa_id"]),
            ).fetchall()

        relatorio = None
        if perfil != "cliente" or chamado["autor_id"] == g.usuario["id"]:
            relatorio = conexao.execute(
                """
                SELECT id, diagnostico, servico_realizado, conclusao_atendimento,
                        resposta_cliente, motivo_reabertura
                FROM relatorios_chamado
                WHERE chamado_id = %s
                ORDER BY id DESC
                LIMIT 1
                """,
                (chamado_id,),
            ).fetchone()

        token_resposta = None
        if (
            perfil == "cliente"
            and relatorio
            and chamado["status"] == "Resolvido"
            and relatorio["resposta_cliente"] is None
        ):
            if "token_resposta" not in session:
                session["token_resposta"] = token_urlsafe(32)
            token_resposta = session["token_resposta"]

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
                SELECT u.id, u.nome, u.nivel_tecnico, u.especialidades, count(c.id) AS ativos
                FROM usuarios AS u
                LEFT JOIN chamados AS c
                    ON c.tecnico_id = u.id AND c.status = 'Em atendimento'
                WHERE u.perfil = 'tecnico'
                GROUP BY u.id
                ORDER BY u.nivel_tecnico, ativos, u.nome, u.id
                """
            ).fetchall()
            if tecnicos:
                if "token_atribuicao" not in session:
                    session["token_atribuicao"] = token_urlsafe(32)
                token_atribuicao = session["token_atribuicao"]

    atribuicao = {}
    if perfil == "gestor" and request.method == "GET":
        tentativa = session.get("erro_atribuicao", {})
        if tentativa.get("chamado_id") == chamado_id:
            atribuicao = session.pop("erro_atribuicao")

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
        prioridade=chamado["prioridade"],
        tecnicos=tecnicos,
        token_atribuicao=token_atribuicao,
        atribuicao=atribuicao,
        relatorio=relatorio,
        historico=historico,
        visualizacoes=visualizacoes,
        pode_convidar=pode_convidar,
        convidados=convidados,
        token_mensagem=token_mensagem,
        token_resposta=token_resposta,
        token_resolucao=token_resolucao,
        rota_voltar=rota_voltar,
        rotulo_voltar=rotulo_voltar,
    )

def conferir_token_mensagem():
    token = session.get("token_mensagem")
    recebido = request.form.get("token_mensagem", "")
    if not token or not compare_digest(token.encode(), recebido.encode()):
        abort(403)


def chamado_da_conversa(conexao, chamado_id):
    return conexao.execute(
        """
        SELECT c.autor_id, c.tecnico_id, c.empresa_id, c.status,
               EXISTS (SELECT 1 FROM participantes_chamado p
                       WHERE p.chamado_id=c.id AND p.cliente_id=%(usuario)s) AS convidado
        FROM chamados c WHERE c.id=%(chamado)s AND
          (%(perfil)s <> 'cliente' OR c.empresa_id=%(empresa)s)
        FOR SHARE OF c
        """, parametros_chamado(chamado_id),
    ).fetchone()


@app.post("/chamados/<int:chamado_id>/participantes")
def participantes_chamado(chamado_id):
    conferir_token_mensagem()
    with psycopg.connect(row_factory=dict_row) as conexao:
        chamado = chamado_da_conversa(conexao, chamado_id)
        if not chamado or chamado["autor_id"] != g.usuario["id"]:
            abort(404)
        if chamado["status"] == "Encerrado":
            abort(409, description="O chamado está encerrado.")
        acao = request.form.get("acao")
        if acao == "convidar":
            email = request.form.get("email", "").strip().lower()
            cliente = conexao.execute(
                """SELECT id FROM usuarios WHERE email=%s AND perfil='cliente'
                   AND empresa_id=%s AND id<>%s""",
                (email, g.usuario["empresa_id"], g.usuario["id"]),
            ).fetchone()
            if not cliente:
                abort(400, description="Informe o e-mail de outro cliente da sua empresa.")
            conexao.execute(
                """INSERT INTO participantes_chamado (chamado_id, cliente_id)
                   VALUES (%s,%s) ON CONFLICT DO NOTHING""", (chamado_id, cliente["id"]),
            )
            flash("Colega incluído na conversa.")
        elif acao == "remover":
            conexao.execute(
                "DELETE FROM participantes_chamado WHERE chamado_id=%s AND cliente_id=%s",
                (chamado_id, request.form.get("cliente_id", type=int)),
            )
            flash("Acesso do convidado à conversa removido.")
        else:
            abort(400)
    return redirect(url_for("detalhes_chamado", chamado_id=chamado_id, _anchor="titulo-conversa"), code=303)


@app.get("/chamados/<int:chamado_id>/mensagens/<int:mensagem_id>/anexo")
def baixar_anexo_mensagem(chamado_id, mensagem_id):
    with psycopg.connect(row_factory=dict_row) as conexao:
        chamado = chamado_da_conversa(conexao, chamado_id)
        if not chamado or not (g.usuario["perfil"] == "gestor" or participantes_da_conversa(chamado, g.usuario)):
            abort(404)
        anexo = conexao.execute(
            """SELECT anexo_nome, anexo_tipo, anexo_dados FROM mensagens_chamado
               WHERE chamado_id=%s AND id=%s AND anexo_dados IS NOT NULL""", (chamado_id, mensagem_id),
        ).fetchone()
    if not anexo:
        abort(404)
    resposta = send_file(BytesIO(anexo["anexo_dados"]), mimetype=anexo["anexo_tipo"],
                         download_name=anexo["anexo_nome"], as_attachment=True)
    resposta.headers["X-Content-Type-Options"] = "nosniff"
    resposta.cache_control.no_store = True
    return resposta


# Revalida autor, empresa e atribuição no momento do envio.
@app.post("/chamados/<int:chamado_id>/mensagens")
def enviar_mensagem(chamado_id):
    conferir_token_mensagem()
    texto = request.form.get("mensagem", "").strip()
    nome, tipo, anexo = ler_anexo(request.files.get("anexo"))
    if len(texto) > 4000 or (not texto and anexo is None):
        abort(400, description="Escreva uma mensagem de até 4.000 caracteres ou envie um anexo.")

    with psycopg.connect(row_factory=dict_row) as conexao:
        chamado = chamado_da_conversa(conexao, chamado_id)
        if not chamado or not participantes_da_conversa(chamado, g.usuario):
            abort(404)
        if chamado["status"] == "Encerrado":
            abort(409, description="A conversa foi encerrada com o chamado.")

        mensagem = conexao.execute(
            """
            INSERT INTO mensagens_chamado (chamado_id, autor_id, texto, anexo_nome, anexo_tipo, anexo_dados)
            VALUES (%s, %s, %s, %s, %s, %s) RETURNING id
            """, (chamado_id, g.usuario["id"], texto, nome, tipo, anexo),
        ).fetchone()

    return redirect(url_for("detalhes_chamado", chamado_id=chamado_id, _anchor=f"mensagem-{mensagem['id']}"), code=303)


# Entrega o PDF às mesmas pessoas que podem ler o relatório no portal.
@app.get("/chamados/<int:chamado_id>/relatorios/<int:relatorio_id>/pdf")
def baixar_relatorio(chamado_id, relatorio_id):
    with psycopg.connect(row_factory=dict_row) as conexao:
        relatorio = conexao.execute(
            """
            SELECT c.titulo, r.diagnostico, r.servico_realizado, r.conclusao_atendimento,
                   u.nome AS tecnico, e.nome AS empresa, c.local_atendimento
            FROM relatorios_chamado AS r
            JOIN chamados AS c ON c.id = r.chamado_id
            LEFT JOIN empresas AS e ON e.id = c.empresa_id
            JOIN usuarios AS u ON u.id = r.tecnico_id
            WHERE c.id = %(chamado)s AND r.id = %(relatorio)s
              AND (%(perfil)s = 'gestor'
                   OR (%(perfil)s = 'cliente' AND c.autor_id = %(usuario)s
                       AND c.empresa_id = %(empresa)s)
                   OR (%(perfil)s = 'tecnico' AND c.tecnico_id = %(usuario)s))
            """,
            {
                "chamado": chamado_id,
                "relatorio": relatorio_id,
                "perfil": g.usuario["perfil"],
                "usuario": g.usuario["id"],
                "empresa": g.usuario["empresa_id"],
            },
        ).fetchone()
    if relatorio is None:
        abort(404)

    arquivo = BytesIO()
    estilos = getSampleStyleSheet()
    documento = SimpleDocTemplate(arquivo, pagesize=A4, title=f"Relatório do chamado #{chamado_id}")
    pagina = [
        Paragraph("Call2Help", estilos["Heading2"]),
        Paragraph(f"Relatório do chamado #{chamado_id}", estilos["Title"]),
        Paragraph(escape(relatorio["titulo"]), estilos["Heading2"]),
        Paragraph(f"Técnico: {escape(relatorio['tecnico'])}", estilos["BodyText"]),
    ]
    for rotulo, campo in (("Empresa", "empresa"), ("Local de atendimento", "local_atendimento")):
        if relatorio[campo]:
            pagina.append(Paragraph(f"{rotulo}: {escape(relatorio[campo])}", estilos["BodyText"]))
    for rotulo, campo in (
        ("Diagnóstico", "diagnostico"),
        ("Serviço realizado", "servico_realizado"),
        ("Conclusão do Atendimento", "conclusao_atendimento"),
    ):
        texto = "<br/>".join(escape(linha) for linha in relatorio[campo].splitlines())
        pagina.append(Paragraph(rotulo, estilos["Heading2"]))
        pagina.append(Paragraph(texto, estilos["BodyText"]))

    documento.build(pagina)
    arquivo.seek(0)
    resposta = send_file(
        arquivo, mimetype="application/pdf", as_attachment=True,
        download_name=f"chamado-{chamado_id}-relatorio-{relatorio_id}.pdf",
    )
    resposta.cache_control.no_store = True
    return resposta


# Registra uma única decisão por resolução e atualiza o chamado na mesma transação.
@app.post("/chamados/<int:chamado_id>/relatorios/<int:relatorio_id>/responder")
def responder_relatorio(chamado_id, relatorio_id):
    token = session.get("token_resposta")
    enviado = request.form.get("token_resposta", "")
    if not token or not compare_digest(token.encode(), enviado.encode()):
        abort(403)

    acao = request.form.get("acao")
    motivo = request.form.get("motivo", "").strip()
    if acao not in ("ciente", "reaberto"):
        abort(400, description="Selecione uma resposta para o relatório.")
    if acao == "reaberto" and not 1 <= len(motivo) <= 4000:
        abort(400, description="Informe o motivo da reabertura, com até 4.000 caracteres.")

    with psycopg.connect() as conexao:
        # O bloqueio serializa respostas e mudanças de status do mesmo chamado.
        chamado = conexao.execute(
            """
            SELECT status FROM chamados
            WHERE id = %s AND autor_id = %s AND empresa_id = %s
            FOR UPDATE
            """,
            (chamado_id, g.usuario["id"], g.usuario["empresa_id"]),
        ).fetchone()
        if chamado is None:
            abort(404)
        if chamado[0] != "Resolvido":
            abort(409, description="O chamado já saiu da etapa de resolução.")

        relatorio = conexao.execute(
            """
            UPDATE relatorios_chamado
            SET resposta_cliente = %s, respondido_em = CURRENT_TIMESTAMP,
                motivo_reabertura = %s
            WHERE chamado_id = %s AND id = %s AND resposta_cliente IS NULL
              AND id = (SELECT max(id) FROM relatorios_chamado WHERE chamado_id = %s)
            RETURNING id
            """,
            (acao, motivo if acao == "reaberto" else None, chamado_id, relatorio_id, chamado_id),
        ).fetchone()
        if relatorio is None:
            abort(409, description="Atualize a página e confira a resolução atual.")

        status = "Encerrado" if acao == "ciente" else "Em atendimento"
        conexao.execute("UPDATE chamados SET status = %s WHERE id = %s", (status, chamado_id))

    flash("Ciência registrada. Chamado encerrado." if acao == "ciente" else "Chamado reaberto.")
    return redirect(url_for("detalhes_chamado", chamado_id=chamado_id), code=303)

# Registra o relatório e muda o status juntos, apenas para o técnico responsável.
@app.post("/chamados/<int:chamado_id>/resolver")
def resolver_chamado(chamado_id):
    token = session.get("token_resolucao")
    enviado = request.form.get("token_resolucao", "")
    if not token or not compare_digest(token.encode(), enviado.encode()):
        abort(403)

    diagnostico = request.form.get("diagnostico", "").strip()
    servico = request.form.get("servico_realizado", "").strip()
    conclusao = request.form.get("conclusao_atendimento", "").strip()

    if any(not 1 <= len(texto) <= 4000 for texto in (diagnostico, servico, conclusao)):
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
                chamado_id, tecnico_id, diagnostico, servico_realizado, conclusao_atendimento
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (chamado_id, tecnico_id, diagnostico, servico, conclusao),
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
    escalonar = request.form.get("acao") == "escalonar"
    motivo = request.form.get("motivo_escalonamento", "").strip() if escalonar else None

    def corrigir_atribuicao(campo, mensagem, tecnico_selecionado):
        session["erro_atribuicao"] = {
            "chamado_id": chamado_id,
            "tecnico_id": tecnico_selecionado,
            "motivo": (motivo or "")[:500],
            "erros": {campo: mensagem},
        }
        return redirect(url_for("detalhes_chamado", chamado_id=chamado_id, _anchor="form-atribuicao"), code=303)

    with psycopg.connect() as conexao:
        tecnico = conexao.execute(
            "SELECT nivel_tecnico FROM usuarios WHERE id = %s AND perfil = 'tecnico' FOR SHARE",
            (tecnico_id,),
        ).fetchone()
        chamado = conexao.execute(
            """SELECT c.status, c.tecnico_id, c.nivel_exigido, coalesce(u.nivel_tecnico, 1)
               FROM chamados c LEFT JOIN usuarios u ON u.id=c.tecnico_id
               WHERE c.id=%s FOR UPDATE OF c""",
            (chamado_id,),
        ).fetchone()
        if chamado is None:
            abort(404)
        status, tecnico_atual, nivel_exigido, nivel_atual = chamado
        if status not in ("Aberto", "Em atendimento"):
            abort(409, description="Este chamado está fora da fila de atendimento.")

        if tecnico is None:
            return corrigir_atribuicao("tecnico_id", "Selecione um técnico cadastrado.", None)

        nivel_destino = tecnico[0]
        if escalonar:
            if not motivo:
                return corrigir_atribuicao(
                    "motivo_escalonamento", "Informe por que o chamado precisa de um nível superior.", tecnico_id
                )
            if len(motivo) > 500:
                return corrigir_atribuicao("motivo_escalonamento", "Use até 500 caracteres.", tecnico_id)
            if tecnico_atual is None or nivel_destino <= max(nivel_atual, nivel_exigido):
                return corrigir_atribuicao("tecnico_id", "Selecione um técnico de nível superior ao atual.", tecnico_id)
            nivel_exigido = nivel_destino
        elif nivel_destino < nivel_exigido:
            return corrigir_atribuicao(
                "tecnico_id", f"O chamado exige um técnico de nível N{nivel_exigido} ou superior.", tecnico_id
            )

        if tecnico_atual != tecnico_id or status != "Em atendimento":
            conexao.execute(
                """
                UPDATE chamados
                SET tecnico_id = %s, status = 'Em atendimento', nivel_exigido = %s
                WHERE id = %s
                """,
                (tecnico_id, nivel_exigido, chamado_id),
            )
            conexao.execute(
                """
                INSERT INTO atribuicoes_chamados (chamado_id, gestor_id, tecnico_id, motivo_escalonamento)
                VALUES (%s, %s, %s, %s)
                """,
                (chamado_id, g.usuario["id"], tecnico_id, motivo),
            )

    flash("Chamado atualizado.")
    return redirect(url_for("detalhes_chamado", chamado_id=chamado_id), code=303)


# O técnico vê apenas os chamados que estão atribuídos à sua conta.
@app.get("/meus-atendimentos")
def meus_atendimentos():
    with psycopg.connect(row_factory=dict_row) as conexao:
        chamados = conexao.execute(
            """
            SELECT c.id, c.titulo, c.status, s.prioridade,
                   s.prazo_local AS sla_prazo, s.situacao AS sla_situacao
            FROM chamados c JOIN sla_chamados s ON s.id=c.id
            WHERE c.tecnico_id = %s
            ORDER BY c.id DESC
            """,
            (g.usuario["id"],),
        ).fetchall()

    return render_template(
        "meus_chamados.html",
        nome_projeto="Call2Help",
        chamados=chamados,
        atendimentos=True,
    )


# Os perfis operacionais consultam as funções da equipe.
@app.get("/equipe")
def equipe_gestor():
    with psycopg.connect(row_factory=dict_row) as conexao:
        membros = conexao.execute(
            """
            SELECT nome, perfil, nivel_tecnico, especialidades
            FROM usuarios WHERE perfil IN ('gestor', 'tecnico', 'logistica')
            ORDER BY CASE perfil WHEN 'gestor' THEN 1 WHEN 'tecnico' THEN 2 ELSE 3 END,
                     nome, id
            """
        ).fetchall()
    return render_template("equipe_gestor.html", membros=membros)


# Exibe os chamados em aberto e em atendimento para o gestor.
@app.get("/fila")
def fila_chamados():
    with psycopg.connect(row_factory=dict_row) as conexao:
        chamados = conexao.execute(
            """
            SELECT c.id, c.titulo, c.status, s.prioridade,
                   s.prazo_local AS sla_prazo, s.situacao AS sla_situacao,
                   u.nome AS responsavel,
                   FLOOR(EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - c.criado_em)) / 60)
                       ::integer AS espera_minutos
            FROM chamados AS c
            LEFT JOIN usuarios AS u ON u.id = c.tecnico_id
            JOIN sla_chamados s ON s.id=c.id
            WHERE c.status IN ('Aberto', 'Em atendimento')
            ORDER BY s.horas NULLS LAST, s.prazo, c.criado_em, c.id
            """,
        ).fetchall()

    return render_template(
        "fila_chamados.html",
        nome_projeto="Call2Help",
        chamados=chamados,
    )