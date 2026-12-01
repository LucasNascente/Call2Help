import pytest

from conftest import enviar, entrar


def abrir(cliente, impacto="unidade", continua="nao"):
    resposta = enviar(
        cliente, "/chamados/novo", titulo="Estação indisponível", descricao="Sem acesso.",
        local_atendimento="Depósito", impacto=impacto, atividade_continua=continua,
    )
    assert resposta.status_code == 303
    return resposta.location, int(resposta.location.rsplit("/", 1)[1])


@pytest.mark.parametrize("impacto,continua,horas", (
    ("pessoa", "sim", 48), ("pessoa", "nao", 24), ("equipe", "sim", 24),
    ("equipe", "nao", 12), ("unidade", "sim", 12), ("unidade", "nao", 4),
))
def test_matriz_sla(sistema, impacto, continua, horas):
    app, db, _, _ = sistema
    _, id_chamado = abrir(entrar(app, "cliente"), impacto, continua)
    assert db.execute("SELECT horas FROM sla_chamados WHERE id=%s", (id_chamado,)).fetchone() == (horas,)


def test_escalonamento_resolucao_e_reabertura(sistema):
    app, db, ids, _ = sistema
    cliente = entrar(app, "cliente")
    gestor = entrar(app, "gestor")
    especialista = entrar(app, "especialista")
    rota, chamado = abrir(cliente)
    assert entrar(app, "externo").get(rota).status_code == 404
    assert enviar(gestor, rota + "/atribuir", tecnico_id=ids["tecnico"]).status_code == 303
    assert enviar(gestor, rota + "/atribuir", tecnico_id=ids["especialista"], acao="escalonar", motivo_escalonamento="Falha avançada").status_code == 303
    assert enviar(gestor, rota + "/atribuir", tecnico_id=ids["tecnico"]).status_code == 303
    assert db.execute("SELECT tecnico_id, nivel_exigido FROM chamados WHERE id=%s", (chamado,)).fetchone() == (ids["especialista"], 3)
    dados = dict(diagnostico="Sem energia", servico_realizado="Troca de fonte", conclusao_atendimento="Testado", teste_aprovado="sim")
    assert especialista.get(rota).get_data(as_text=True).count('action="' + rota + '/resolver"') == 1
    assert enviar(especialista, rota + "/resolver", **dados).status_code == 303
    assert enviar(especialista, rota + "/resolver", **dados).status_code == 409
    rel = db.execute("SELECT id FROM relatorios_chamado WHERE chamado_id=%s", (chamado,)).fetchone()[0]
    assert cliente.get(rota + f"/relatorios/{rel}/pdf").data.startswith(b"%PDF-")
    assert enviar(cliente, rota + f"/relatorios/{rel}/responder", acao="reaberto", motivo="Voltou a falhar").status_code == 303
    assert db.execute("SELECT status FROM chamados WHERE id=%s", (chamado,)).fetchone() == ("Em atendimento",)
    assert db.execute("SELECT situacao FROM sla_chamados WHERE id=%s", (chamado,)).fetchone() == ("No prazo",)

    assert enviar(especialista, rota + "/resolver", **dados).status_code == 303
    final = db.execute("SELECT max(id) FROM relatorios_chamado WHERE chamado_id=%s", (chamado,)).fetchone()[0]
    assert enviar(cliente, rota + f"/relatorios/{rel}/responder", acao="ciente").status_code == 409
    assert enviar(cliente, rota + f"/relatorios/{final}/responder", acao="ciente").status_code == 303
    assert db.execute("SELECT status FROM chamados WHERE id=%s", (chamado,)).fetchone() == ("Encerrado",)


def test_estoque_nao_recebe_nem_devolve_duas_vezes(sistema):
    app, db, ids, _ = sistema
    logistica = entrar(app, "logistica")
    tecnico = entrar(app, "tecnico")
    gestor = entrar(app, "gestor")
    rota, _ = abrir(entrar(app, "cliente"))
    assert enviar(gestor, rota + "/atribuir", tecnico_id=ids["tecnico"]).status_code == 303
    assert enviar(logistica, "/estoque", acao="cadastrar", pn="P100", nome="Fonte").status_code == 303
    assert enviar(logistica, "/estoque", acao="solicitar", pn="P100", quantidade=2).status_code == 303
    rep = db.execute("SELECT id FROM reposicoes_pecas").fetchone()[0]
    assert enviar(logistica, "/estoque", acao="receber", reposicao_id=rep).status_code == 303
    assert enviar(logistica, "/estoque", acao="receber", reposicao_id=rep).status_code == 409
    assert enviar(tecnico, rota + "/pecas", acao="retirar", pn="P100", quantidade=3).status_code == 409
    assert enviar(tecnico, rota + "/pecas", acao="retirar", pn="P100", quantidade=2).status_code == 303
    retirada = db.execute("SELECT id FROM retiradas_pecas").fetchone()[0]
    assert enviar(tecnico, rota + "/pecas", acao="devolver", retirada_id=retirada).status_code == 303
    assert enviar(tecnico, rota + "/pecas", acao="devolver", retirada_id=retirada).status_code == 409
    assert db.execute("SELECT estoque FROM pecas").fetchone() == (2,)
