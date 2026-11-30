"""Movimentações de estoque executadas na transação do chamador."""


from espera import retomar_por_reposicao


class ConflitoEstoque(ValueError):
    pass


def solicitar_reposicao(db, peca_id, quantidade, usuario_id):
    db.execute(
        "INSERT INTO reposicoes_pecas(peca_id,quantidade,solicitado_por) VALUES (%s,%s,%s)",
        (peca_id, quantidade, usuario_id),
    )


def receber_reposicao(db, reposicao_id, usuario_id):
    recebida = db.execute(
        """UPDATE reposicoes_pecas SET recebido_por=%s, recebido_em=CURRENT_TIMESTAMP
           WHERE id=%s AND recebido_em IS NULL RETURNING peca_id, quantidade""",
        (usuario_id, reposicao_id),
    ).fetchone()
    if not recebida:
        raise ConflitoEstoque("Essa reposição já foi recebida ou não existe.")
    retomar_por_reposicao(db, reposicao_id)
    db.execute("UPDATE pecas SET estoque=estoque+%s WHERE id=%s", (recebida["quantidade"], recebida["peca_id"]))


def retirar_peca(db, chamado, peca_id, quantidade, usuario_id):
    if chamado["status"] != "Em atendimento":
        raise ConflitoEstoque("A retirada exige um chamado em atendimento.")
    abatido = db.execute(
        "UPDATE pecas SET estoque=estoque-%s WHERE id=%s AND estoque >= %s RETURNING id",
        (quantidade, peca_id, quantidade),
    ).fetchone()
    if not abatido:
        raise ConflitoEstoque("Estoque insuficiente para a retirada.")
    db.execute(
        "INSERT INTO retiradas_pecas(peca_id,chamado_id,quantidade,retirado_por) VALUES (%s,%s,%s,%s)",
        (peca_id, chamado["id"], quantidade, usuario_id),
    )


def finalizar_retirada(db, chamado, retirada_id, usuario_id, *, instalar):
    equipamento = chamado["equipamento_id"] if instalar else None
    if instalar and (chamado["status"] != "Em atendimento" or not equipamento):
        raise ConflitoEstoque("Para registrar a instalação, vincule um equipamento a um chamado em atendimento.")
    retirada = db.execute(
        """UPDATE retiradas_pecas SET destino=%s, equipamento_id=%s, finalizado_por=%s,
                  finalizado_em=CURRENT_TIMESTAMP
           WHERE id=%s AND chamado_id=%s AND destino IS NULL RETURNING peca_id, quantidade""",
        ("Instalada" if instalar else "Devolvida", equipamento, usuario_id, retirada_id, chamado["id"]),
    ).fetchone()
    if not retirada:
        raise ConflitoEstoque("A retirada já foi finalizada ou não está neste chamado.")
    if not instalar:
        db.execute("UPDATE pecas SET estoque=estoque+%s WHERE id=%s", (retirada["quantidade"], retirada["peca_id"]))
