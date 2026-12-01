from datetime import date, timedelta
import re
from smtplib import SMTPDataError

import pytest

from email_fila import processar_email
from tarefas import encerrar_resolvidos
from conftest import enviar, entrar


def iniciar_chamado(sistema, *, categoria="Hardware"):
    app, _, ids, _ = sistema
    cliente = entrar(app, "cliente")
    gestor = entrar(app, "gestor")
    tecnico = entrar(app, "tecnico")
    aberto = enviar(cliente, "/chamados/novo", titulo="Pane operacional", descricao="Sem funcionamento.",
                    local_atendimento="Loja", categoria=categoria, impacto="unidade", atividade_continua="nao")
    assert aberto.status_code == 303
    rota = aberto.location
    identificado = int(rota.rsplit("/", 1)[1])
    assert enviar(gestor, rota + "/atribuir", tecnico_id=ids["tecnico"]).status_code == 303
    return rota, identificado, cliente, gestor, tecnico


def resolver(tecnico, rota):
    return enviar(tecnico, rota + "/resolver", diagnostico="Falha localizada", servico_realizado="Reparo",
                  conclusao_atendimento="Teste concluído", teste_aprovado="sim")


def test_pausa_sla_e_reposicao_retomam_o_chamado(sistema):
    app, db, _, _ = sistema
    rota, chamado, cliente, _, tecnico = iniciar_chamado(sistema)
    assert enviar(cliente, rota + "/espera", acao="Aguardando cliente", motivo="Teste").status_code == 403
    assert enviar(tecnico, rota + "/espera", acao="Aguardando cliente", motivo="Aguardando informação").status_code == 303
    assert "Contagem pausada" in cliente.get(rota).get_data(as_text=True)
    db.execute("UPDATE chamados SET criado_em=CURRENT_TIMESTAMP - interval '6 hours' WHERE id=%s", (chamado,))
    db.execute("UPDATE pausas_chamado SET inicio=CURRENT_TIMESTAMP - interval '4 hours' WHERE chamado_id=%s", (chamado,))
    situacao, horas = db.execute("SELECT situacao, tempo_util FROM sla_chamados WHERE id=%s", (chamado,)).fetchone()
    assert situacao == "Pausado"
    assert abs(horas - timedelta(hours=2)) < timedelta(seconds=1)
    assert resolver(tecnico, rota).status_code == 409
    assert enviar(cliente, rota + "/mensagens", mensagem="Enviei a informação que faltava.").status_code == 303
    assert db.execute("SELECT situacao FROM sla_chamados WHERE id=%s", (chamado,)).fetchone() == ("No prazo",)
    logistica = entrar(app, "logistica")
    assert enviar(logistica, "/estoque", acao="cadastrar", pn="AB12", nome="Fonte").status_code == 303
    assert enviar(logistica, "/estoque", acao="solicitar", pn="AB12", quantidade=2).status_code == 303
    reposicao = db.execute("SELECT id FROM reposicoes_pecas").fetchone()[0]
    assert enviar(tecnico, rota + "/espera", acao="Aguardando peça", motivo="Falta fonte",
                  reposicao_id=reposicao).status_code == 303
    assert enviar(logistica, "/estoque", acao="receber", reposicao_id=reposicao).status_code == 303
    assert db.execute("SELECT status FROM chamados WHERE id=%s", (chamado,)).fetchone() == ("Em atendimento",)
    assert db.execute("SELECT count(*) FROM pausas_chamado WHERE chamado_id=%s AND fim IS NOT NULL", (chamado,)).fetchone() == (2,)


def test_autoencerramento_ignora_chamado_recente(sistema):
    app, db, _, _ = sistema
    rota, chamado, cliente, _, tecnico = iniciar_chamado(sistema)
    assert resolver(tecnico, rota).status_code == 303
    with app.app_context():
        assert encerrar_resolvidos(7) == 0
    db.execute("UPDATE relatorios_chamado SET criado_em=CURRENT_TIMESTAMP - interval '8 days' WHERE chamado_id=%s", (chamado,))
    with app.app_context():
        assert encerrar_resolvidos(7) == 1
        assert encerrar_resolvidos(7) == 0
    assert db.execute("SELECT status FROM chamados WHERE id=%s", (chamado,)).fetchone() == ("Encerrado",)
    assert db.execute("SELECT resposta_cliente FROM relatorios_chamado WHERE chamado_id=%s", (chamado,)).fetchone() == ("automatico",)
    assert "encerrado automaticamente" in cliente.get(rota).get_data(as_text=True)


def test_categoria_sugere_tecnico_e_metricas_so_para_gestor(sistema):
    app, db, ids, empresa = sistema
    rota, _, cliente, gestor, tecnico = iniciar_chamado(sistema, categoria="Rede")
    admin = entrar(app, "admin")
    assert enviar(admin, f"/admin/usuarios/{ids['especialista']}", nome="Especialista",
                  editar_categorias="1", categorias_tecnicas="Rede").status_code == 303
    assert "Sugerido para Rede" in gestor.get(rota).get_data(as_text=True)
    assert "Pane operacional" in gestor.get("/fila?categoria=Rede").get_data(as_text=True)
    assert "Pane operacional" not in gestor.get("/fila?categoria=Software").get_data(as_text=True)
    assert resolver(tecnico, rota).status_code == 303
    db.execute("UPDATE empresas SET nome='=Exemplo' WHERE id=%s", (empresa,))
    janela = f"?inicio={date.today() - timedelta(days=2)}&fim={date.today() + timedelta(days=2)}"
    assert cliente.get("/gestao/metricas.csv" + janela).status_code == 403
    assert "100,0%" in gestor.get("/gestao/metricas" + janela).get_data(as_text=True)
    exportado = gestor.get("/gestao/metricas.csv" + janela)
    assert exportado.status_code == 200
    assert "'=Exemplo" in exportado.get_data(as_text=True)
    assert ";Rede;1;" in exportado.get_data(as_text=True)


@pytest.fixture
def smtp_simulado(sistema):
    app, _, _, _ = sistema
    app.config.update(SMTP_HOST="nao-enviar.test", EMAIL_DE="portal@example.test", URL_PUBLICA="https://portal.example.test")
    return sistema


def test_fila_envia_fora_da_requisicao_e_repete_falha(smtp_simulado):
    app, db, _, _ = smtp_simulado
    rota, chamado, _, _, tecnico = iniciar_chamado(smtp_simulado)
    assert enviar(tecnico, rota + "/mensagens", mensagem="Conteúdo privado da conversa").status_code == 303
    linhas = db.execute("SELECT id, corpo FROM fila_email ORDER BY id").fetchall()
    assert len(linhas) == 3
    assert f"https://portal.example.test/chamados/{chamado}" in linhas[-1][1]
    assert "Conteúdo privado" not in linhas[-1][1]

    def falhar(_item):
        raise SMTPDataError(451, b"Tente novamente")

    with app.app_context():
        assert processar_email(falhar)
    assert db.execute("SELECT tentativas, enviar_apos>CURRENT_TIMESTAMP FROM fila_email WHERE id=%s",
                      (linhas[0][0],)).fetchone() == (1, True)
    db.execute("UPDATE fila_email SET enviar_apos=CURRENT_TIMESTAMP WHERE id=%s", (linhas[0][0],))
    entregues = []
    with app.app_context():
        while processar_email(entregues.append):
            pass
    assert {item["id"] for item in entregues} == {linha[0] for linha in linhas}
    assert db.execute("SELECT count(*) FROM fila_email WHERE enviado_em IS NOT NULL AND corpo IS NULL").fetchone() == (3,)


def test_aprovacao_e_recuperacao_entram_na_fila(smtp_simulado):
    app, db, _, empresa = smtp_simulado
    navegador = app.test_client()
    assert navegador.get("/solicitar-acesso").status_code == 200
    assert enviar(navegador, "/solicitar-acesso", nome="Visitante", email="visitante@example.test",
                  empresa_id=empresa, temporaria="Temporaria#55").status_code == 303
    pedido = db.execute("SELECT id FROM solicitacoes_acesso").fetchone()[0]
    admin = entrar(app, "admin")
    assert enviar(admin, f"/admin/solicitacoes/{pedido}/decidir", acao="aprovar", empresa_id=empresa).status_code == 303
    assert navegador.get("/esqueci-senha").status_code == 200
    assert enviar(navegador, "/esqueci-senha", email="cliente@example.test").status_code == 303
    assert enviar(navegador, "/esqueci-senha", email="cliente@example.test").status_code == 303
    assert enviar(navegador, "/esqueci-senha", email="nao-existe@example.test").status_code == 303
    convite, reset = db.execute("SELECT destinatario, corpo FROM fila_email ORDER BY id").fetchall()
    assert convite[0] == "visitante@example.test"
    assert "https://portal.example.test/primeiro-acesso" in convite[1]
    assert reset[0] == "cliente@example.test"
    caminho = "/" + reset[1].split("/", 3)[-1]
    assert caminho.startswith("/redefinir-senha/")
    assert navegador.get(caminho).status_code == 200


def test_reabertura_nao_carrega_pausa_do_ciclo_anterior(sistema):
    _, db, ids, _ = sistema
    _, chamado, _, _, _ = iniciar_chamado(sistema)
    db.execute("UPDATE chamados SET criado_em=CURRENT_TIMESTAMP - interval '10 hours' WHERE id=%s", (chamado,))
    db.execute(
        """INSERT INTO pausas_chamado (chamado_id, usuario_id, situacao, motivo, inicio, fim)
           VALUES (%s,%s,'Aguardando cliente','Informação pendente',
                   CURRENT_TIMESTAMP - interval '9 hours',CURRENT_TIMESTAMP - interval '7 hours')""",
        (chamado, ids["tecnico"]),
    )
    db.execute(
        """INSERT INTO relatorios_chamado
               (chamado_id,tecnico_id,diagnostico,servico_realizado,conclusao_atendimento,
                criado_em,resposta_cliente,respondido_em,motivo_reabertura)
           VALUES (%s,%s,'Diagnóstico','Reparo','Concluído',CURRENT_TIMESTAMP - interval '6 hours',
                   'reaberto',CURRENT_TIMESTAMP - interval '5 hours','Falha voltou')""",
        (chamado, ids["tecnico"]),
    )
    assert db.execute("SELECT situacao FROM sla_chamados WHERE id=%s", (chamado,)).fetchone() == ("Vencido",)
    db.execute(
        """INSERT INTO pausas_chamado (chamado_id, usuario_id, situacao, motivo, inicio, fim)
           VALUES (%s,%s,'Aguardando peça','Peça pendente',
                   CURRENT_TIMESTAMP - interval '4 hours',CURRENT_TIMESTAMP - interval '2 hours')""",
        (chamado, ids["tecnico"]),
    )
    situacao, pausa = db.execute("SELECT situacao, tempo_pausado FROM sla_chamados WHERE id=%s", (chamado,)).fetchone()
    assert situacao == "No prazo"
    assert pausa == timedelta(hours=2)


def test_abertura_marca_so_a_notificacao_selecionada(sistema):
    rota, _, cliente, gestor, tecnico = iniciar_chamado(sistema)
    fila = gestor.get("/fila").get_data(as_text=True)
    assert "Solicitante · cliente" in fila
    assert "Técnico · tecnico" in fila

    for texto in ("Primeira atualização.", "Segunda atualização."):
        assert enviar(tecnico, rota + "/mensagens", mensagem=texto).status_code == 303
    caixa = cliente.get("/mensagens").get_data(as_text=True)
    chaves = re.findall(r'name="notificacao" value="(mensagem:[^"]+)"', caixa)
    assert len(chaves) == 2
    assert "3 notificações novas" in caixa

    resposta = enviar(cliente, "/mensagens", notificacao=chaves[0])
    assert resposta.status_code == 303
    assert resposta.location == rota
    caixa = cliente.get("/mensagens").get_data(as_text=True)
    assert "2 notificações novas" in caixa
    assert chaves[0] not in caixa
    assert chaves[1] in caixa
    assert caixa.count("Nova mensagem: Pane operacional") == 2

    assert enviar(cliente, "/mensagens", notificacao=chaves[0]).location == rota
    assert enviar(cliente, "/mensagens").location == "/mensagens"
    caixa = cliente.get("/mensagens").get_data(as_text=True)
    assert 'name="notificacao"' not in caixa
    assert "Marcar tudo como lido" not in caixa
