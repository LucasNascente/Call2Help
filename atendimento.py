"""Transições e invariantes do atendimento de chamados."""
from banco import banco
from email_fila import notificar_chamado


class ConflitoAtendimento(ValueError):
    pass


class ChamadoNaoEncontrado(LookupError):
    pass


class ErroAtribuicao(ValueError):
    def __init__(self, campo, mensagem, tecnico_id):
        super().__init__(mensagem)
        self.campo = campo
        self.tecnico_id = tecnico_id


def registrar_resposta(chamado_id, relatorio_id, usuario_id, empresa_id, acao, motivo):
    with banco() as conexao:
        # O bloqueio serializa respostas e mudanças de status do mesmo chamado.
        chamado = conexao.execute(
            """
            SELECT status FROM chamados
            WHERE id = %s AND autor_id = %s AND empresa_id = %s
            FOR UPDATE
            """,
            (chamado_id, usuario_id, empresa_id),
        ).fetchone()
        if chamado is None:
            raise ChamadoNaoEncontrado
        if chamado[0] != "Resolvido":
            raise ConflitoAtendimento("O chamado já saiu da etapa de resolução.")

        relatorio = conexao.execute(
            """
            UPDATE relatorios_chamado
            SET resposta_cliente = %s, respondido_em = clock_timestamp(),
                motivo_reabertura = %s
            WHERE chamado_id = %s AND id = %s AND resposta_cliente IS NULL
              AND id = (SELECT max(id) FROM relatorios_chamado WHERE chamado_id = %s)
            RETURNING id
            """,
            (acao, motivo if acao == "reaberto" else None, chamado_id, relatorio_id, chamado_id),
        ).fetchone()
        if relatorio is None:
            raise ConflitoAtendimento("Atualize a página e confira a resolução atual.")

        status = "Encerrado" if acao == "ciente" else "Em atendimento"
        conexao.execute("UPDATE chamados SET status = %s WHERE id = %s", (status, chamado_id))
        notificar_chamado(conexao, chamado_id, f"O chamado mudou para {status}.")


def registrar_resolucao(chamado_id, tecnico_id, diagnostico, servico, conclusao):
    with banco() as conexao:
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
            raise ConflitoAtendimento("O chamado não está disponível para resolução.")

        conexao.execute(
            """
            INSERT INTO relatorios_chamado (
                chamado_id, tecnico_id, diagnostico, servico_realizado, conclusao_atendimento, criado_em
            )
            VALUES (%s, %s, %s, %s, %s, clock_timestamp())
            """,
            (chamado_id, tecnico_id, diagnostico, servico, conclusao),
        )
        notificar_chamado(conexao, chamado_id, 'O atendimento foi resolvido. Confira o relatório e confirme ou reabra no portal.')


def atribuir(chamado_id, gestor_id, tecnico_id, escalonar, motivo):
    with banco() as conexao:
        tecnico = conexao.execute(
            "SELECT nivel_tecnico FROM usuarios WHERE id = %s AND perfil = 'tecnico' AND ativa FOR SHARE",
            (tecnico_id,),
        ).fetchone()
        chamado = conexao.execute(
            """SELECT c.status, c.tecnico_id, c.nivel_exigido, coalesce(u.nivel_tecnico, 1)
               FROM chamados c LEFT JOIN usuarios u ON u.id=c.tecnico_id
               WHERE c.id=%s FOR UPDATE OF c""",
            (chamado_id,),
        ).fetchone()
        if chamado is None:
            raise ChamadoNaoEncontrado
        status, tecnico_atual, nivel_exigido, nivel_atual = chamado
        if status not in ("Aberto", "Em atendimento"):
            raise ConflitoAtendimento("Este chamado está fora da fila de atendimento.")

        if tecnico is None:
            raise ErroAtribuicao("tecnico_id", "Selecione um técnico cadastrado.", None)

        nivel_destino = tecnico[0]
        if escalonar:
            if not motivo:
                raise ErroAtribuicao(
                    "motivo_escalonamento", "Informe por que o chamado precisa de um nível superior.", tecnico_id
                )
            if len(motivo) > 500:
                raise ErroAtribuicao("motivo_escalonamento", "Use até 500 caracteres.", tecnico_id)
            if tecnico_atual is None or nivel_destino <= max(nivel_atual, nivel_exigido):
                raise ErroAtribuicao("tecnico_id", "Selecione um técnico de nível superior ao atual.", tecnico_id)
            nivel_exigido = nivel_destino
        elif nivel_destino < nivel_exigido:
            raise ErroAtribuicao(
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
                (chamado_id, gestor_id, tecnico_id, motivo),
            )
            notificar_chamado(conexao, chamado_id, "O chamado foi atribuído a um técnico.")
