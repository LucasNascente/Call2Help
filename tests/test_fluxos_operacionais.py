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
