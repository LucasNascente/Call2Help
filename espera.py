"""Pausas de SLA e integração opcional com reposições de peças."""
from atendimento import ChamadoNaoEncontrado, ConflitoAtendimento
from banco import banco
from email_fila import notificar_chamado


SITUACOES_ESPERA = ("Aguardando peça", "Aguardando cliente")


def mudar_espera(chamado_id, usuario, acao, motivo, reposicao_id):
    with banco() as db:
        # O recebimento também bloqueia primeiro a reposição e depois o chamado.
        if acao == "Aguardando peça" and reposicao_id is not None:
            existe = db.execute(
                "SELECT id FROM reposicoes_pecas WHERE id=%s AND recebido_em IS NULL FOR SHARE",
                (reposicao_id,),
            ).fetchone()
            if not existe:
                raise ConflitoAtendimento("Selecione uma reposição que ainda esteja pendente.")
        else:
            reposicao_id = None

        registro = db.execute(
            "SELECT status, tecnico_id FROM chamados WHERE id=%s AND (%s OR tecnico_id=%s) FOR UPDATE",
            (chamado_id, usuario["perfil"] == "gestor", usuario["id"]),
        ).fetchone()
        if not registro:
            raise ChamadoNaoEncontrado
        status, tecnico = registro

        if acao == "retomar":
            if status not in SITUACOES_ESPERA:
                raise ConflitoAtendimento("Este chamado não está em espera.")
            _retomar(db, chamado_id, "O atendimento foi retomado.")
        elif status == "Em atendimento" and tecnico:
            db.execute(
                """INSERT INTO pausas_chamado (chamado_id, usuario_id, situacao, motivo, reposicao_id)
                   VALUES (%s, %s, %s, %s, %s)""",
                (chamado_id, usuario["id"], acao, motivo, reposicao_id),
            )
            db.execute("UPDATE chamados SET status=%s WHERE id=%s", (acao, chamado_id))
            notificar_chamado(db, chamado_id, f"O chamado mudou para {acao}. Consulte os detalhes no portal.")
        else:
            raise ConflitoAtendimento("A pausa exige um chamado em atendimento com técnico atribuído.")


def _retomar(db, chamado_id, mensagem):
    db.execute(
        "UPDATE pausas_chamado SET fim=clock_timestamp() WHERE chamado_id=%s AND fim IS NULL",
        (chamado_id,),
    )
    db.execute("UPDATE chamados SET status='Em atendimento' WHERE id=%s", (chamado_id,))
    notificar_chamado(db, chamado_id, mensagem)


def retomar_por_resposta(db, chamado_id):
    _retomar(db, chamado_id, "A resposta foi recebida e o atendimento foi retomado.")


def retomar_por_reposicao(db, reposicao_id):
    linhas = db.execute(
        """SELECT c.id FROM chamados c JOIN pausas_chamado p ON p.chamado_id=c.id AND p.fim IS NULL
           WHERE p.reposicao_id=%s AND c.status='Aguardando peça' ORDER BY c.id FOR UPDATE OF c""",
        (reposicao_id,),
    ).fetchall()
    for linha in linhas:
        # Uma retomada manual seguida de outra pausa pode ter ocorrido durante o bloqueio.
        atual = db.execute(
            "SELECT 1 FROM pausas_chamado WHERE chamado_id=%s AND reposicao_id=%s AND fim IS NULL",
            (linha["id"], reposicao_id),
        ).fetchone()
        if atual:
            _retomar(db, linha["id"], "A reposição de peça chegou e o atendimento foi retomado.")
