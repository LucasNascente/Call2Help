import pytest

from conftest import SENHA, enviar, entrar


def test_logout_revoga_apenas_a_sessao_atual(sistema):
    app, db, ids, _ = sistema
    primeira = entrar(app, "gestor")
    segunda = entrar(app, "gestor")
    assert enviar(primeira, "/sair").status_code == 303
    assert primeira.get("/fila").location == "/login"
    assert segunda.get("/fila").status_code == 200
    assert db.execute("SELECT count(*) FROM sessoes WHERE usuario_id=%s", (ids["gestor"],)).fetchone() == (1,)
    assert db.execute("SELECT sessao_versao FROM usuarios WHERE id=%s", (ids["gestor"],)).fetchone() == (0,)


@pytest.mark.parametrize("campos", (
    {"acao": "senha", "nova": "Alterada#812a", "confirmacao": "Alterada#812a"},
    {"acao": "email", "email": "gestor-novo@example.test"},
))
def test_troca_de_credencial_mantem_apenas_sessao_atual(sistema, campos):
    app, _, _, _ = sistema
    primeira = entrar(app, "gestor")
    segunda = entrar(app, "gestor")
    assert primeira.get("/perfil").status_code == 200
    assert enviar(primeira, "/perfil", atual=SENHA, **campos).status_code == 303
    assert primeira.get("/fila").status_code == 200
    assert segunda.get("/fila").location == "/login"


def test_admin_desativa_e_reativa_funcionario(sistema):
    app, db, ids, _ = sistema
    admin = entrar(app, "admin")
    tecnico = entrar(app, "tecnico")
    rota = f"/admin/usuarios/{ids['tecnico']}/situacao"
    assert enviar(tecnico, rota, acao="desativar").status_code == 403
    assert enviar(admin, rota, acao="desativar", csrf_token="").status_code == 403
    assert enviar(admin, rota, acao="desativar").status_code == 303
    assert tecnico.get("/meus-atendimentos").location == "/login"
    assert tecnico.get("/login").status_code == 200
    assert enviar(tecnico, "/login", email="tecnico@example.test", senha=SENHA).status_code == 200
    assert db.execute("SELECT ativa FROM usuarios WHERE id=%s", (ids["tecnico"],)).fetchone() == (False,)
    assert enviar(admin, rota, acao="reativar").status_code == 303
    assert entrar(app, "tecnico").get("/meus-atendimentos").status_code == 200


def test_fila_reutiliza_uma_conexao(sistema, monkeypatch):
    app, _, _, _ = sistema
    gestor = entrar(app, "gestor")
    pool = app.extensions["banco"]
    original = pool.getconn
    aquisicoes = []

    def contar(*args, **kwargs):
        aquisicoes.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(pool, "getconn", contar)
    assert gestor.get("/fila").status_code == 200
    assert len(aquisicoes) == 1


def test_admin_desativa_cliente_sem_afetar_empresa(sistema):
    app, db, ids, empresa = sistema
    admin = entrar(app, "admin")
    cliente = entrar(app, "cliente")
    rota = f"/admin/usuarios/{ids['cliente']}/situacao"
    db.execute("UPDATE usuarios SET empresa_id=%s WHERE id=%s", (empresa, ids["externo"]))
    colega = entrar(app, "externo")
    edicao = admin.get(f"/admin/usuarios/{ids['cliente']}").get_data(as_text=True)
    assert edicao.count(f'action="{rota}"') == 1
    assert enviar(cliente, rota, acao="desativar").status_code == 403
    assert enviar(admin, rota, acao="desativar").location == "/admin/clientes"
    assert cliente.get("/chamados").location == "/login"
    assert colega.get("/chamados").status_code == 200
    assert db.execute("SELECT arquivada_em FROM empresas WHERE id=%s", (empresa,)).fetchone() == (None,)
    assert "Conta desativada" in admin.get("/admin/clientes").get_data(as_text=True)
    assert enviar(admin, rota, acao="reativar").location == "/admin/clientes"
    assert entrar(app, "cliente").get("/chamados").status_code == 200


def test_sessao_expira_no_servidor(sistema):
    app, db, ids, _ = sistema
    gestor = entrar(app, "gestor")
    db.execute("UPDATE sessoes SET expira_em=CURRENT_TIMESTAMP WHERE usuario_id=%s", (ids["gestor"],))
    assert gestor.get("/fila").location == "/login"
