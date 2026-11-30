from io import BytesIO
from xml.sax.saxutils import escape

import psycopg
from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, send_file, session, url_for
from psycopg.rows import dict_row
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate

import chamados_repositorio as repositorio
from arquivos import fonte, salvar
from atendimento import (
    ChamadoNaoEncontrado, ConflitoAtendimento, ErroAtribuicao, atribuir, registrar_resolucao, registrar_resposta,
)
from autenticacao import verificar_perfil
from categorias import CATEGORIAS
from email_fila import notificar_chamado
from espera import SITUACOES_ESPERA, mudar_espera, retomar_por_resposta
from conversa import ler_anexo, listar_historico, participantes_da_conversa
from fotos import preparar_foto, resposta_foto

from banco import banco
from paginacao import intervalo, pagina_atual, paginar


chamados = Blueprint("chamados", __name__)


# As rotas de chamados consultam o perfil atual da conta antes de acessar dados.
PERFIS_POR_ROTA = {
    "chamados.abrir_chamado": {"cliente"},
    "chamados.meus_chamados": {"cliente"},
    "chamados.detalhes_chamado": {"cliente", "gestor", "tecnico"},
    "chamados.enviar_mensagem": {"cliente", "tecnico"},
    "chamados.participantes_chamado": {"cliente"},
    "chamados.baixar_anexo_mensagem": {"cliente", "tecnico", "gestor"},
    "chamados.foto_chamado": {"cliente", "gestor", "tecnico"},
    "chamados.fila_chamados": {"gestor"},
    "chamados.equipe_gestor": {"gestor", "tecnico", "logistica"},
    "chamados.atribuir_chamado": {"gestor"},
    "chamados.meus_atendimentos": {"tecnico"},
    "chamados.resolver_chamado": {"tecnico"},
    "chamados.espera": {"gestor", "tecnico"},
    "chamados.baixar_relatorio": {"cliente", "gestor", "tecnico"},
    "chamados.responder_relatorio": {"cliente"},
}


@chamados.before_request
def carregar_usuario_dos_chamados():
    return verificar_perfil(*PERFIS_POR_ROTA[request.endpoint])


# Exibe o formulário no GET e grava o chamado da empresa do cliente no POST.
@chamados.route("/chamados/novo", methods=["GET", "POST"])
def abrir_chamado():
    titulo = ""
    categoria = ""
    descricao = ""
    local_atendimento = ""
    erro = ""

    if request.method == "POST":
        titulo = request.form.get("titulo", "").strip()
        descricao = request.form.get("descricao", "").strip()
        local_atendimento = request.form.get("local_atendimento", "").strip()
        categoria = request.form.get("categoria", "Outros")
        impacto = request.form.get("impacto", "")
        resposta_atividade = request.form.get("atividade_continua", "")

        if not titulo or not descricao:
            erro = "Preencha o título e a descrição do chamado."
        elif not 1 <= len(local_atendimento) <= 200:
            erro = "Informe um local de atendimento com até 200 caracteres."
        elif categoria not in CATEGORIAS:
            erro = "Selecione uma categoria válida."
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
                with banco() as conexao:
                    chamado_id = repositorio.inserir_chamado(
                        conexao, g.usuario, titulo, descricao, impacto, atividade_continua,
                        local_atendimento, salvar(foto), categoria,
                    )
                    notificar_chamado(conexao, chamado_id, "Seu chamado foi aberto.")
            except psycopg.Error:
                current_app.logger.exception("Falha ao gravar chamado")
                erro = "Não foi possível gravar o chamado. Tente novamente."
            else:
                return redirect(
                    url_for("chamados.detalhes_chamado", chamado_id=chamado_id),
                    code=303,
                )

    return render_template(
        "abrir_chamado.html",
        nome_projeto="Call2Help",
        titulo=titulo,
        categoria=categoria,
        descricao=descricao,
        local_atendimento=local_atendimento,
        erro=erro,
    )


# Lista os chamados da empresa do cliente, do mais novo ao mais antigo.
@chamados.get("/chamados")
def meus_chamados():
    with banco(row_factory=dict_row) as conexao:
        chamados = repositorio.listar_da_empresa(conexao, g.usuario["id"], g.usuario["empresa_id"])

    return render_template(
        "meus_chamados.html",
        nome_projeto="Call2Help",
        chamados=chamados,
    )


@chamados.get("/chamados/<int:chamado_id>/foto")
def foto_chamado(chamado_id):
    with banco() as conexao:
        foto = repositorio.buscar_foto(conexao, chamado_id, g.usuario)
    return resposta_foto(foto)


# Clientes consultam a empresa, técnicos consultam suas atribuições e gestores consultam a fila.
@chamados.get("/chamados/<int:chamado_id>")
def detalhes_chamado(chamado_id):
    perfil = g.usuario["perfil"]
    with banco(row_factory=dict_row) as conexao:
        chamado = repositorio.buscar_detalhes(conexao, chamado_id, g.usuario)
        if chamado is None:
            abort(404)

        participante = participantes_da_conversa(chamado, g.usuario)
        visualizacoes = None
        if perfil == "cliente" and participante:
            visualizacoes = repositorio.listar_visualizacoes(conexao, chamado_id)
        elif perfil in {"gestor", "tecnico"} and request.method == "GET":
            proposito = request.headers.get("Sec-Purpose", "") + " " + request.headers.get("Purpose", "")
            if "prefetch" not in proposito.lower():
                repositorio.registrar_visualizacao(conexao, chamado_id, g.usuario)

        historico = listar_historico(conexao, chamado_id) if participante or perfil == "gestor" else None
        convidados = []
        pode_convidar = perfil == "cliente" and chamado["autor_id"] == g.usuario["id"] and chamado["status"] != "Encerrado"
        if pode_convidar:
            convidados = repositorio.listar_convidados(conexao, chamado_id, g.usuario["empresa_id"])

        relatorio = None
        if perfil != "cliente" or chamado["autor_id"] == g.usuario["id"]:
            relatorio = repositorio.ultimo_relatorio(conexao, chamado_id)

        tecnicos = []
        if perfil == "gestor" and chamado["status"] in ("Aberto", "Em atendimento"):
            tecnicos = repositorio.listar_tecnicos_disponiveis(conexao, chamado["categoria"])
        pausa = repositorio.buscar_pausa_aberta(conexao, chamado_id) if chamado["status"] in SITUACOES_ESPERA else None
        reposicoes = (repositorio.listar_reposicoes_pendentes(conexao)
                      if perfil in {"gestor", "tecnico"} and chamado["status"] == "Em atendimento" else [])
    atribuicao = {}
    if perfil == "gestor" and request.method == "GET":
        tentativa = session.get("erro_atribuicao", {})
        if tentativa.get("chamado_id") == chamado_id:
            atribuicao = session.pop("erro_atribuicao")

    voltar_por_perfil = {
        "cliente": ("chamados.meus_chamados", "Chamados"),
        "gestor": ("chamados.fila_chamados", "Fila de chamados"),
        "tecnico": ("chamados.meus_atendimentos", "Meus atendimentos"),
    }
    rota_voltar, rotulo_voltar = voltar_por_perfil[perfil]
    return render_template(
        "detalhes_chamado.html",
        nome_projeto="Call2Help",
        chamado=chamado,
        prioridade=chamado["prioridade"],
        tecnicos=tecnicos,
        atribuicao=atribuicao,
        relatorio=relatorio,
        historico=historico,
        visualizacoes=visualizacoes,
        pode_convidar=pode_convidar,
        convidados=convidados,
        pausa=pausa,
        reposicoes=reposicoes,
        rota_voltar=rota_voltar,
        rotulo_voltar=rotulo_voltar,
    )

@chamados.post("/chamados/<int:chamado_id>/espera")
def espera(chamado_id):
    acao = request.form.get("acao")
    motivo = request.form.get("motivo", "").strip()
    if acao not in (*SITUACOES_ESPERA, "retomar"):
        abort(400, description="Selecione um motivo de espera ou retome o atendimento.")
    if acao != "retomar" and not 1 <= len(motivo) <= 500:
        abort(400, description="Descreva o motivo da pausa em até 500 caracteres.")
    try:
        mudar_espera(chamado_id, g.usuario, acao, motivo, request.form.get("reposicao_id", type=int))
    except ChamadoNaoEncontrado:
        abort(404)
    except ConflitoAtendimento as erro:
        flash(str(erro), "erro")
    else:
        flash("Situação do atendimento atualizada.")
    return redirect(url_for("chamados.detalhes_chamado", chamado_id=chamado_id, _anchor="espera"), code=303)


@chamados.post("/chamados/<int:chamado_id>/participantes")
def participantes_chamado(chamado_id):
    with banco(row_factory=dict_row) as conexao:
        chamado = repositorio.bloquear_para_conversa(conexao, chamado_id, g.usuario)
        if not chamado or chamado["autor_id"] != g.usuario["id"]:
            abort(404)
        if chamado["status"] == "Encerrado":
            abort(409, description="O chamado está encerrado.")
        acao = request.form.get("acao")
        if acao == "convidar":
            email = request.form.get("email", "").strip().lower()
            cliente = repositorio.buscar_cliente_para_convite(conexao, email, g.usuario)
            if not cliente:
                abort(400, description="Informe o e-mail de outro cliente da sua empresa.")
            repositorio.incluir_participante(conexao, chamado_id, cliente["id"])
            flash("Colega incluído na conversa.")
        elif acao == "remover":
            repositorio.remover_participante(conexao, chamado_id, request.form.get("cliente_id", type=int))
            flash("Acesso do convidado à conversa removido.")
        else:
            abort(400)
    return redirect(url_for("chamados.detalhes_chamado", chamado_id=chamado_id, _anchor="titulo-conversa"), code=303)


@chamados.get("/chamados/<int:chamado_id>/mensagens/<int:mensagem_id>/anexo")
def baixar_anexo_mensagem(chamado_id, mensagem_id):
    with banco(row_factory=dict_row) as conexao:
        chamado = repositorio.bloquear_para_conversa(conexao, chamado_id, g.usuario)
        if not chamado or not (g.usuario["perfil"] == "gestor" or participantes_da_conversa(chamado, g.usuario)):
            abort(404)
        anexo = repositorio.buscar_anexo(conexao, chamado_id, mensagem_id)
    if not anexo:
        abort(404)
    resposta = send_file(fonte(anexo["anexo_arquivo"], anexo["anexo_dados"]), mimetype=anexo["anexo_tipo"],
                         download_name=anexo["anexo_nome"], as_attachment=True)
    resposta.headers["X-Content-Type-Options"] = "nosniff"
    resposta.cache_control.no_store = True
    return resposta


# Revalida autor, empresa e atribuição no momento do envio.
@chamados.post("/chamados/<int:chamado_id>/mensagens")
def enviar_mensagem(chamado_id):
    texto = request.form.get("mensagem", "").strip()
    nome, tipo, anexo = ler_anexo(request.files.get("anexo"))
    if len(texto) > 4000 or (not texto and anexo is None):
        abort(400, description="Escreva uma mensagem de até 4.000 caracteres ou envie um anexo.")

    with banco(row_factory=dict_row) as conexao:
        chamado = repositorio.bloquear_para_conversa(conexao, chamado_id, g.usuario, atualizar=g.usuario["perfil"] == "cliente")
        if not chamado or not participantes_da_conversa(chamado, g.usuario):
            abort(404)
        if chamado["status"] == "Encerrado":
            abort(409, description="A conversa foi encerrada com o chamado.")

        mensagem = repositorio.inserir_mensagem(conexao, chamado_id, g.usuario["id"], texto, nome, tipo, salvar(anexo))

        if g.usuario["perfil"] == "tecnico":
            notificar_chamado(conexao, chamado_id, "O técnico respondeu ao seu chamado.")
        elif chamado["status"] == "Aguardando cliente":
            retomar_por_resposta(conexao, chamado_id)

    return redirect(url_for("chamados.detalhes_chamado", chamado_id=chamado_id, _anchor=f"mensagem-{mensagem['id']}"), code=303)


# Entrega o PDF às mesmas pessoas que podem ler o relatório no portal.
@chamados.get("/chamados/<int:chamado_id>/relatorios/<int:relatorio_id>/pdf")
def baixar_relatorio(chamado_id, relatorio_id):
    with banco(row_factory=dict_row) as conexao:
        relatorio = repositorio.buscar_relatorio_pdf(conexao, chamado_id, relatorio_id, g.usuario)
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
@chamados.post("/chamados/<int:chamado_id>/relatorios/<int:relatorio_id>/responder")
def responder_relatorio(chamado_id, relatorio_id):
    acao = request.form.get("acao")
    motivo = request.form.get("motivo", "").strip()
    if acao not in ("ciente", "reaberto"):
        abort(400, description="Selecione uma resposta para o relatório.")
    if acao == "reaberto" and not 1 <= len(motivo) <= 4000:
        abort(400, description="Informe o motivo da reabertura, com até 4.000 caracteres.")

    try:
        registrar_resposta(chamado_id, relatorio_id, g.usuario["id"], g.usuario["empresa_id"], acao, motivo)
    except ChamadoNaoEncontrado:
        abort(404)
    except ConflitoAtendimento as erro:
        abort(409, description=str(erro))

    flash("Ciência registrada. Chamado encerrado." if acao == "ciente" else "Chamado reaberto.")
    return redirect(url_for("chamados.detalhes_chamado", chamado_id=chamado_id), code=303)

# Registra o relatório e muda o status juntos, apenas para o técnico responsável.
@chamados.post("/chamados/<int:chamado_id>/resolver")
def resolver_chamado(chamado_id):
    diagnostico = request.form.get("diagnostico", "").strip()
    servico = request.form.get("servico_realizado", "").strip()
    conclusao = request.form.get("conclusao_atendimento", "").strip()

    if any(not 1 <= len(texto) <= 4000 for texto in (diagnostico, servico, conclusao)):
        abort(400, description="Preencha os três campos com até 4.000 caracteres cada.")
    if request.form.get("teste_aprovado") != "sim":
        abort(400, description="Confirme que o teste foi aprovado.")

    try:
        registrar_resolucao(chamado_id, g.usuario["id"], diagnostico, servico, conclusao)
    except ConflitoAtendimento as erro:
        abort(409, description=str(erro))

    flash("Chamado resolvido. O relatório está disponível no portal.")
    return redirect(url_for("chamados.detalhes_chamado", chamado_id=chamado_id), code=303)

# Grava a atribuição e o histórico juntos, inclusive em caso de redistribuição.
@chamados.post("/chamados/<int:chamado_id>/atribuir")
def atribuir_chamado(chamado_id):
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
        return redirect(url_for("chamados.detalhes_chamado", chamado_id=chamado_id, _anchor="form-atribuicao"), code=303)

    try:
        atribuir(chamado_id, g.usuario["id"], tecnico_id, escalonar, motivo)
    except ChamadoNaoEncontrado:
        abort(404)
    except ConflitoAtendimento as erro:
        abort(409, description=str(erro))
    except ErroAtribuicao as erro:
        return corrigir_atribuicao(erro.campo, str(erro), erro.tecnico_id)

    flash("Chamado atualizado.")
    return redirect(url_for("chamados.detalhes_chamado", chamado_id=chamado_id), code=303)


# O técnico vê apenas os chamados que estão atribuídos à sua conta.
@chamados.get("/meus-atendimentos")
def meus_atendimentos():
    with banco(row_factory=dict_row) as conexao:
        chamados = repositorio.listar_atendimentos(conexao, g.usuario["id"])

    return render_template(
        "meus_chamados.html",
        nome_projeto="Call2Help",
        chamados=chamados,
        atendimentos=True,
    )


# Os perfis operacionais consultam as funções da equipe.
@chamados.get("/equipe")
def equipe_gestor():
    with banco(row_factory=dict_row) as conexao:
        membros = repositorio.listar_equipe(conexao)
    return render_template("equipe_gestor.html", membros=membros)


# Exibe os chamados em aberto e em atendimento para o gestor.
@chamados.get("/fila")
def fila_chamados():
    pagina = pagina_atual()
    busca = request.args.get("q", "").strip()[:200]
    prioridade = request.args.get("prioridade", "")
    if prioridade not in {"Baixa", "Média", "Alta", "Extrema", "Sem dados"}:
        prioridade = ""
    categoria = request.args.get("categoria", "")
    if categoria not in CATEGORIAS:
        categoria = ""
    situacao = request.args.get("situacao", "")
    if situacao not in ("Aberto", "Em atendimento", *SITUACOES_ESPERA):
        situacao = ""
    with banco(row_factory=dict_row) as conexao:
        chamados = repositorio.listar_fila(conexao, busca, prioridade, categoria, situacao, *intervalo(pagina))
    chamados, navegacao = paginar(chamados, pagina)

    return render_template(
        "fila_chamados.html",
        nome_projeto="Call2Help",
        chamados=chamados, navegacao=navegacao, busca=busca, prioridade_filtro=prioridade, categoria_filtro=categoria, situacao_filtro=situacao,
    )