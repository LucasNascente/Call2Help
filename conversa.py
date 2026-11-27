def listar_historico(conexao, chamado_id):
    # Reúne os eventos já persistidos e as mensagens sem duplicar registros históricos.
    return conexao.execute(
        """
        WITH eventos AS (
            SELECT c.criado_em AS quando, 0 AS ordem, c.id,
                   CASE WHEN u.id IS NULL THEN 'Chamado aberto.'
                        ELSE concat('Chamado aberto por ', u.nome, '.') END AS texto,
                   NULL::text AS nome
            FROM chamados c LEFT JOIN usuarios u ON u.id=c.autor_id
            WHERE c.id=%(chamado)s
            UNION ALL
            SELECT a.criado_em, 1, a.id, concat('Atendimento atribuído a ', t.nome, '.'), NULL
            FROM atribuicoes_chamados a JOIN usuarios t ON t.id=a.tecnico_id
            WHERE a.chamado_id=%(chamado)s
            UNION ALL
            SELECT r.criado_em, 2, r.id, concat('Chamado resolvido por ', t.nome, '.'), NULL
            FROM relatorios_chamado r JOIN usuarios t ON t.id=r.tecnico_id
            WHERE r.chamado_id=%(chamado)s
            UNION ALL
            SELECT r.respondido_em, 3, r.id,
                   CASE r.resposta_cliente
                       WHEN 'reaberto' THEN concat('Chamado reaberto. Motivo: ', r.motivo_reabertura)
                       WHEN 'ciente' THEN 'Ciência confirmada pelo cliente. Chamado encerrado.'
                   END, NULL
            FROM relatorios_chamado r
            WHERE r.chamado_id=%(chamado)s AND r.resposta_cliente IS NOT NULL
            UNION ALL
            SELECT m.criado_em, 4, m.id, m.texto, u.nome
            FROM mensagens_chamado m JOIN usuarios u ON u.id=m.autor_id
            WHERE m.chamado_id=%(chamado)s
        )
        SELECT id, texto, nome, quando, quando AT TIME ZONE 'America/Sao_Paulo' AS horario
        FROM eventos ORDER BY quando, ordem, id
        """, {"chamado": chamado_id},
    ).fetchall()


def participantes_da_conversa(chamado, usuario):
    return (
        (usuario["perfil"] == "cliente" and chamado["autor_id"] == usuario["id"])
        or (usuario["perfil"] == "tecnico" and chamado["tecnico_id"] == usuario["id"])
    )
