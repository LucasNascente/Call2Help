from flask import g, url_for
from psycopg.rows import dict_row

from autenticacao import identidade

from banco import banco


# As notificações reutilizam os registros dos fluxos existentes e as suas regras de acesso.
EVENTOS = {
    "administrador": """
        SELECT s.criado_em AS quando, 'acesso' AS tipo, s.id, concat('Solicitação de acesso: ', s.nome) AS titulo
        FROM solicitacoes_acesso s JOIN empresas e ON e.id=s.empresa_id
        WHERE s.status='Pendente' AND e.arquivada_em IS NULL
        UNION ALL
        SELECT r.solicitado_em, 'recuperacao', r.id, concat('Recuperação de senha: ', u.nome)
        FROM recuperacoes_senha r JOIN usuarios u ON u.id=r.usuario_id LEFT JOIN empresas e ON e.id=u.empresa_id
        WHERE r.resolvida_em IS NULL AND u.ativa AND (u.perfil<>'cliente' OR e.arquivada_em IS NULL)
    """,
    "cliente": """
        WITH acessiveis AS (
            SELECT c.id, c.titulo, c.autor_id FROM chamados c JOIN usuarios u ON u.id=%(usuario)s
            WHERE c.empresa_id=u.empresa_id AND (
                c.autor_id=u.id OR EXISTS (
                    SELECT 1 FROM participantes_chamado p WHERE p.chamado_id=c.id AND p.cliente_id=u.id
                )
            )
        )
        SELECT p.convidado_em AS quando, 'chamado' AS tipo, c.id, concat('Chamado compartilhado: ', c.titulo) AS titulo
        FROM acessiveis c JOIN participantes_chamado p ON p.chamado_id=c.id
        WHERE p.cliente_id=%(usuario)s
        UNION ALL
        SELECT a.criado_em, 'chamado', c.id, concat('Técnico atribuído: ', c.titulo)
        FROM acessiveis c JOIN atribuicoes_chamados a ON a.chamado_id=c.id
        UNION ALL
        SELECT r.criado_em, 'chamado', c.id, concat('Chamado resolvido: ', c.titulo)
        FROM acessiveis c JOIN relatorios_chamado r ON r.chamado_id=c.id
        UNION ALL
        SELECT m.criado_em, 'chamado', c.id, concat('Nova mensagem: ', c.titulo)
        FROM acessiveis c JOIN mensagens_chamado m ON m.chamado_id=c.id
        WHERE m.autor_id<>%(usuario)s
    """,
    "tecnico": """
        SELECT a.criado_em AS quando, 'chamado' AS tipo, c.id, concat('Chamado atribuído a você: ', c.titulo) AS titulo
        FROM chamados c JOIN atribuicoes_chamados a ON a.chamado_id=c.id
        WHERE c.tecnico_id=%(usuario)s AND a.tecnico_id=%(usuario)s
        UNION ALL
        SELECT r.respondido_em, 'chamado', c.id, concat('Chamado reaberto: ', c.titulo)
        FROM chamados c JOIN relatorios_chamado r ON r.chamado_id=c.id
        WHERE c.tecnico_id=%(usuario)s AND r.resposta_cliente='reaberto'
        UNION ALL
        SELECT m.criado_em, 'chamado', c.id, concat('Nova mensagem: ', c.titulo)
        FROM chamados c JOIN mensagens_chamado m ON m.chamado_id=c.id
        WHERE c.tecnico_id=%(usuario)s AND m.autor_id<>%(usuario)s
    """,
    "gestor": """
        SELECT c.criado_em AS quando, 'chamado' AS tipo, c.id, concat('Novo chamado: ', c.titulo) AS titulo
        FROM chamados c WHERE c.status='Aberto' AND c.tecnico_id IS NULL
        UNION ALL
        SELECT r.respondido_em, 'chamado', c.id,
               concat(CASE WHEN r.resposta_cliente='reaberto' THEN 'Chamado reaberto: ' WHEN r.resposta_cliente='automatico' THEN 'Encerrado automaticamente: ' ELSE 'Ciência confirmada: ' END, c.titulo)
        FROM chamados c JOIN relatorios_chamado r ON r.chamado_id=c.id
        WHERE r.resposta_cliente IS NOT NULL
    """,
    "logistica": """
        SELECT r.solicitado_em AS quando, 'estoque' AS tipo, r.id,
               concat('Reposição aguardando recebimento: ', p.pn, ' · ', r.quantidade, ' un.') AS titulo
        FROM reposicoes_pecas r JOIN pecas p ON p.id=r.peca_id
        WHERE r.recebido_em IS NULL
        UNION ALL
        SELECT r.retirado_em, 'estoque', r.id, concat('Retirada de ', p.pn, ' · ', r.quantidade, ' un.')
        FROM retiradas_pecas r JOIN pecas p ON p.id=r.peca_id
        UNION ALL
        SELECT r.finalizado_em, 'estoque', r.id, concat('Devolução de ', p.pn, ' · ', r.quantidade, ' un.')
        FROM retiradas_pecas r JOIN pecas p ON p.id=r.peca_id
        WHERE r.destino='Devolvida'
    """,
}


def destino(notificacao):
    tipo, id = notificacao["tipo"], notificacao["id"]
    if tipo == "chamado":
        return url_for("chamados.detalhes_chamado", chamado_id=id)
    if tipo == "acesso":
        return url_for("solicitacoes.pedidos_pendentes")
    if tipo == "recuperacao":
        return url_for("recuperacao.mensagens", _anchor=f"recuperacao-{id}")
    return url_for("logistica.estoque")


def listar_notificacoes():
    if "notificacoes" in g:
        return g.notificacoes
    usuario, papel = identidade()
    if papel not in EVENTOS:
        return []
    with banco(row_factory=dict_row) as db:
        g.notificacoes = db.execute(
            """
            SELECT ev.tipo, ev.id, ev.titulo, ev.quando,
                   ev.quando AT TIME ZONE 'America/Sao_Paulo' AS horario,
                   ev.quando > u.notificacoes_vistas_em AS nova
            FROM (
            """ + EVENTOS[papel] + """
            ) ev JOIN usuarios u ON u.id=%(usuario)s
            ORDER BY ev.quando DESC, ev.tipo, ev.id DESC LIMIT 30
            """, {"usuario": usuario},
        ).fetchall()
    for item in g.notificacoes:
        item["url"] = destino(item)
    return g.notificacoes
