import re

from conftest import SENHA, enviar, entrar


def test_solicitacao_ativacao_e_recuperacao(sistema):
    app, db, _, empresa = sistema
    visitante = app.test_client()
    admin = entrar(app, "admin")
    email = "novo@example.test"
    assert visitante.get("/solicitar-acesso").status_code == 200
    assert enviar(visitante, "/solicitar-acesso", nome="Novo cliente", email=email, empresa_id=empresa,
                  temporaria=SENHA).status_code == 303
    pedido = db.execute("SELECT id FROM solicitacoes_acesso WHERE email=%s", (email,)).fetchone()[0]
    assert enviar(admin, f"/admin/solicitacoes/{pedido}/decidir", acao="aprovar", empresa_id=empresa).status_code == 303
    assert visitante.get("/primeiro-acesso").status_code == 200
    assert enviar(visitante, "/primeiro-acesso", email=email, temporaria=SENHA).status_code == 303
    senha_nova = "NovaSenha#812"
    assert visitante.get("/primeiro-acesso/definir-senha").status_code == 200
    assert enviar(visitante, "/primeiro-acesso/definir-senha", senha=senha_nova, confirmacao=senha_nova).status_code == 303
    logado = entrar(app, "novo", senha_nova)

    assert visitante.get("/esqueci-senha").status_code == 200
    assert enviar(visitante, "/esqueci-senha", email=email).status_code == 303
    recuperacao = db.execute("SELECT id FROM recuperacoes_senha").fetchone()[0]
    link = enviar(admin, f"/admin/mensagens/{recuperacao}/link").get_data(as_text=True)
    rota = re.search(r"/redefinir-senha/[A-Za-z0-9_-]+", link)[0]
    assert visitante.get(rota).status_code == 200
    senha_redefinida = "Recuperada#912"
    assert enviar(visitante, rota, senha=senha_redefinida, confirmacao=senha_redefinida).status_code == 303
    assert visitante.get(rota).status_code == 410
    assert logado.get("/painel").location == "/login"
    assert entrar(app, "novo", senha_redefinida).get("/painel").status_code == 200
