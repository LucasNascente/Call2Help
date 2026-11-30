from io import BytesIO

from PIL import Image

from conftest import enviar, entrar


def test_lista_pagina_e_busca_no_banco(sistema):
    app, db, _, empresa = sistema
    db.execute(
        """INSERT INTO chamados (titulo, descricao, empresa_id, impacto, atividade_continua)
           SELECT 'Falha ' || n, 'Descrição', %s, 'equipe', false FROM generate_series(1, 35) n""",
        (empresa,),
    )
    gestor = entrar(app, "gestor")
    primeira = gestor.get("/fila").get_data(as_text=True)
    assert primeira.count("data-linha ") == 30
    assert 'href="/fila?pagina=2"' in primeira
    segunda = gestor.get("/fila?pagina=2").get_data(as_text=True)
    assert segunda.count("data-linha ") == 5
    filtrada = gestor.get("/fila?q=Falha+35&prioridade=Alta").get_data(as_text=True)
    assert filtrada.count("data-linha ") == 1
    assert "Falha 35" in filtrada


def test_paginas_de_estoque_e_equipamentos(sistema):
    app, db, _, empresa = sistema
    db.execute("INSERT INTO pecas (pn, nome) SELECT 'P' || n, 'Peça ' || n FROM generate_series(1, 32) n")
    db.execute(
        """INSERT INTO equipamentos (empresa_id, patrimonio, nome)
           SELECT %s, 'EQ' || n, 'Equipamento ' || n FROM generate_series(1, 32) n""", (empresa,),
    )
    gestor = entrar(app, "gestor")
    logistica = entrar(app, "logistica")
    assert 'href="/equipamentos?pagina=2"' in gestor.get("/equipamentos").get_data(as_text=True)
    assert 'href="/estoque?pagina=2"' in logistica.get("/estoque").get_data(as_text=True)
    assert gestor.get("/equipamentos?pagina=2").status_code == 200
    assert logistica.get("/estoque?pagina=2").status_code == 200


def test_envio_e_migracao_de_fotos_e_anexos(sistema):
    app, db, ids, _ = sistema
    cliente = entrar(app, "cliente")
    arquivo = BytesIO()
    Image.new("RGB", (5, 5), "red").save(arquivo, "PNG")
    arquivo.seek(0)
    aberto = enviar(cliente, "/chamados/novo", titulo="Foto", descricao="Problema", local_atendimento="Sala",
                    impacto="pessoa", atividade_continua="sim", foto_problema=(arquivo, "foto.png"))
    rota = aberto.location
    foto = cliente.get(rota + "/foto")
    assert foto.status_code == 200
    assert foto.data.startswith(b"\xff\xd8")
    assert db.execute("SELECT foto_problema IS NULL AND foto_arquivo IS NOT NULL FROM chamados").fetchone() == (True,)
    pdf = b"%PDF-1.0\n%%EOF"
    assert enviar(cliente, rota + "/mensagens", anexo=(BytesIO(pdf), "registro.pdf")).status_code == 303
    anexo = db.execute("SELECT id FROM mensagens_chamado WHERE anexo_dados IS NULL AND anexo_arquivo IS NOT NULL").fetchone()[0]
    assert cliente.get(rota + f"/mensagens/{anexo}/anexo").data == pdf
    assert entrar(app, "externo").get(rota + "/foto").status_code == 404

    db.execute("UPDATE usuarios SET foto_perfil=%s WHERE id=%s", (foto.data, ids["cliente"]))
    assert cliente.get("/perfil/foto").data == foto.data
    resultado = app.test_cli_runner().invoke(args=["migrar-arquivos"])
    assert resultado.exit_code == 0, resultado.exception
    assert db.execute("SELECT foto_perfil IS NULL AND foto_arquivo IS NOT NULL FROM usuarios WHERE id=%s",
                      (ids["cliente"],)).fetchone() == (True,)
    assert cliente.get("/perfil/foto").data == foto.data
    repeticao = app.test_cli_runner().invoke(args=["migrar-arquivos"])
    assert repeticao.exit_code == 0 and repeticao.output.startswith("0 arquivo")
