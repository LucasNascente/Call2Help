from smtplib import SMTPDataError

import pytest

from email_fila import processar_email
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


def test_categoria_sugere_tecnico(sistema):
    app, _, ids, _ = sistema
    rota, _, _, gestor, _ = iniciar_chamado(sistema, categoria="Rede")
    admin = entrar(app, "admin")
    assert enviar(admin, f"/admin/usuarios/{ids['especialista']}", nome="Especialista",
                  editar_categorias="1", categorias_tecnicas="Rede").status_code == 303
    assert "Sugerido para Rede" in gestor.get(rota).get_data(as_text=True)
    assert "Pane operacional" in gestor.get("/fila?categoria=Rede").get_data(as_text=True)
    assert "Pane operacional" not in gestor.get("/fila?categoria=Software").get_data(as_text=True)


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
