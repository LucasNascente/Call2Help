"""Persistência de chamados. A transação pertence ao chamador."""


# O detalhe e a foto usam a mesma regra de acesso ao chamado.
ACESSO_CHAMADO = """
    (%(perfil)s = 'gestor'
     OR (%(perfil)s = 'cliente' AND c.empresa_id = %(empresa)s)
     OR (%(perfil)s = 'tecnico' AND c.tecnico_id = %(usuario)s))
"""


def parametros_chamado(chamado_id, usuario):
    return {"chamado": chamado_id, "perfil": usuario["perfil"],
            "empresa": usuario["empresa_id"], "usuario": usuario["id"]}


def inserir_chamado(conexao, usuario, titulo, descricao, impacto, atividade_continua, local_atendimento, foto, categoria):
    return conexao.execute(
        """
        INSERT INTO chamados (
            titulo, descricao, impacto, atividade_continua,
            autor_id, empresa_id, local_atendimento, foto_arquivo, categoria
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (titulo, descricao, impacto, atividade_continua, usuario['id'], usuario['empresa_id'], local_atendimento, foto, categoria),
    ).fetchone()[0]


def listar_da_empresa(conexao, usuario_id, empresa_id):
    return conexao.execute(
        """
        SELECT c.id, c.titulo, c.categoria,
               EXISTS (SELECT 1 FROM participantes_chamado p
                       WHERE p.chamado_id=c.id AND p.cliente_id=%s) AS convidado
        FROM chamados c
        WHERE c.empresa_id = %s
        ORDER BY c.id DESC
        """,
        (usuario_id, empresa_id),
    ).fetchall()


def buscar_foto(conexao, chamado_id, usuario):
    return conexao.execute(
        f"SELECT c.foto_problema, c.foto_arquivo FROM chamados c WHERE c.id=%(chamado)s AND {ACESSO_CHAMADO}",
        parametros_chamado(chamado_id, usuario),
    ).fetchone()


def buscar_detalhes(conexao, chamado_id, usuario):
    return conexao.execute(
        f"""
        SELECT c.id, c.titulo, c.categoria, c.descricao, c.status, c.impacto,
               c.local_atendimento, e.nome AS empresa, (c.foto_arquivo IS NOT NULL OR c.foto_problema IS NOT NULL) AS tem_foto,
               c.nivel_exigido, s.tempo_pausado, u.nivel_tecnico AS nivel_responsavel,
               s.prioridade, s.horas AS sla_horas, s.prazo_local AS sla_prazo, s.situacao AS sla_situacao,
               c.atividade_continua, c.tecnico_id, c.autor_id, u.nome AS responsavel,
               autor.email AS email_contato, autor.telefone AS telefone_contato,
               EXISTS (SELECT 1 FROM participantes_chamado p
                       WHERE p.chamado_id=c.id AND p.cliente_id=%(usuario)s) AS convidado
        FROM chamados AS c
        LEFT JOIN usuarios AS u ON u.id = c.tecnico_id
        LEFT JOIN empresas AS e ON e.id = c.empresa_id
        LEFT JOIN usuarios AS autor ON autor.id = c.autor_id
        JOIN sla_chamados AS s ON s.id = c.id
        WHERE c.id = %(chamado)s AND {ACESSO_CHAMADO}
        """,
        parametros_chamado(chamado_id, usuario),
    ).fetchone()


def listar_visualizacoes(conexao, chamado_id):
    return conexao.execute(
        """
        SELECT u.nome, v.perfil, v.visualizada_em,
               v.visualizada_em AT TIME ZONE 'America/Sao_Paulo' AS horario
        FROM visualizacoes_chamado v JOIN usuarios u ON u.id=v.usuario_id
        WHERE v.chamado_id=%s ORDER BY v.visualizada_em, v.usuario_id, v.perfil
        """,
        (chamado_id,),
    ).fetchall()


def registrar_visualizacao(conexao, chamado_id, usuario):
    conexao.execute(
        """
        INSERT INTO visualizacoes_chamado (chamado_id, usuario_id, perfil)
        SELECT c.id, %(usuario)s, %(perfil)s FROM chamados c
        WHERE c.id=%(chamado)s AND (%(perfil)s = 'gestor' OR c.tecnico_id=%(usuario)s)
        ON CONFLICT DO NOTHING
        """,
        parametros_chamado(chamado_id, usuario),
    )


def listar_convidados(conexao, chamado_id, empresa_id):
    return conexao.execute(
        """
        SELECT u.id, u.nome, u.email FROM participantes_chamado p
        JOIN usuarios u ON u.id=p.cliente_id
        WHERE p.chamado_id=%s AND u.empresa_id=%s ORDER BY u.nome, u.id
        """,
        (chamado_id, empresa_id),
    ).fetchall()


def ultimo_relatorio(conexao, chamado_id):
    return conexao.execute(
        """
        SELECT id, diagnostico, servico_realizado, conclusao_atendimento,
                resposta_cliente, motivo_reabertura
        FROM relatorios_chamado
        WHERE chamado_id = %s
        ORDER BY id DESC
        LIMIT 1
        """,
        (chamado_id,),
    ).fetchone()


def listar_tecnicos_disponiveis(conexao, categoria):
    return conexao.execute(
        """
        SELECT u.id, u.nome, u.nivel_tecnico, u.especialidades, count(c.id) AS ativos,
               %s = ANY(u.categorias_tecnicas) AS sugerido
        FROM usuarios AS u
        LEFT JOIN chamados AS c
            ON c.tecnico_id = u.id AND c.status = 'Em atendimento'
        WHERE u.perfil = 'tecnico' AND u.ativa
        GROUP BY u.id
        ORDER BY sugerido DESC, u.nivel_tecnico, ativos, u.nome, u.id
        """, (categoria,),
    ).fetchall()


def bloquear_para_conversa(conexao, chamado_id, usuario, *, atualizar=False):
    bloqueio = "FOR UPDATE OF c" if atualizar else "FOR SHARE OF c"
    return conexao.execute(
        """
        SELECT c.autor_id, c.tecnico_id, c.empresa_id, c.status,
               EXISTS (SELECT 1 FROM participantes_chamado p
                       WHERE p.chamado_id=c.id AND p.cliente_id=%(usuario)s) AS convidado
        FROM chamados c WHERE c.id=%(chamado)s AND
          (%(perfil)s <> 'cliente' OR c.empresa_id=%(empresa)s)
        """ + bloqueio,
        parametros_chamado(chamado_id, usuario),
    ).fetchone()


def buscar_cliente_para_convite(conexao, email, usuario):
    return conexao.execute(
        """SELECT id FROM usuarios WHERE email=%s AND perfil='cliente'
        AND empresa_id=%s AND id<>%s""",
        (email, usuario['empresa_id'], usuario['id']),
    ).fetchone()


def incluir_participante(conexao, chamado_id, cliente_id):
    conexao.execute(
        """INSERT INTO participantes_chamado (chamado_id, cliente_id)
        VALUES (%s,%s) ON CONFLICT DO NOTHING""",
        (chamado_id, cliente_id),
    )


def remover_participante(conexao, chamado_id, cliente_id):
    conexao.execute(
        "DELETE FROM participantes_chamado WHERE chamado_id=%s AND cliente_id=%s",
        (chamado_id, cliente_id),
    )


def buscar_anexo(conexao, chamado_id, mensagem_id):
    return conexao.execute(
        """SELECT anexo_nome, anexo_tipo, anexo_dados, anexo_arquivo FROM mensagens_chamado
        WHERE chamado_id=%s AND id=%s AND (anexo_arquivo IS NOT NULL OR anexo_dados IS NOT NULL)""",
        (chamado_id, mensagem_id),
    ).fetchone()


def inserir_mensagem(conexao, chamado_id, autor_id, texto, nome, tipo, arquivo):
    return conexao.execute(
        """
        INSERT INTO mensagens_chamado (chamado_id, autor_id, texto, anexo_nome, anexo_tipo, anexo_arquivo)
        VALUES (%s, %s, %s, %s, %s, %s) RETURNING id
        """,
        (chamado_id, autor_id, texto, nome, tipo, arquivo),
    ).fetchone()


def buscar_relatorio_pdf(conexao, chamado_id, relatorio_id, usuario):
    return conexao.execute(
        """
        SELECT c.titulo, r.diagnostico, r.servico_realizado, r.conclusao_atendimento,
               u.nome AS tecnico, e.nome AS empresa, c.local_atendimento, c.categoria,
               r.criado_em AT TIME ZONE 'America/Sao_Paulo' AS resolvido_em
        FROM relatorios_chamado AS r
        JOIN chamados AS c ON c.id = r.chamado_id
        LEFT JOIN empresas AS e ON e.id = c.empresa_id
        JOIN usuarios AS u ON u.id = r.tecnico_id
        WHERE c.id = %(chamado)s AND r.id = %(relatorio)s
          AND (%(perfil)s = 'gestor'
               OR (%(perfil)s = 'cliente' AND c.autor_id = %(usuario)s
                   AND c.empresa_id = %(empresa)s)
               OR (%(perfil)s = 'tecnico' AND c.tecnico_id = %(usuario)s))
        """,
        dict(parametros_chamado(chamado_id, usuario), relatorio=relatorio_id),
    ).fetchone()


def listar_atendimentos(conexao, tecnico_id):
    return conexao.execute(
        """
        SELECT c.id, c.titulo, c.categoria, c.status, s.prioridade,
               s.prazo_local AS sla_prazo, s.situacao AS sla_situacao
        FROM chamados c JOIN sla_chamados s ON s.id=c.id
        WHERE c.tecnico_id = %s
        ORDER BY c.id DESC
        """,
        (tecnico_id,),
    ).fetchall()


def listar_equipe(conexao):
    return conexao.execute(
        """
        SELECT nome, perfil, nivel_tecnico, especialidades
        FROM usuarios WHERE perfil IN ('gestor', 'tecnico', 'logistica')
        ORDER BY CASE perfil WHEN 'gestor' THEN 1 WHEN 'tecnico' THEN 2 ELSE 3 END,
                 nome, id
        """,
    ).fetchall()


def listar_fila(conexao, busca, prioridade, categoria, situacao, limite, deslocamento):
    return conexao.execute(
        """
        SELECT c.id, c.titulo, c.categoria, c.status, s.prioridade,
               s.prazo_local AS sla_prazo, s.situacao AS sla_situacao,
               u.nome AS responsavel, autor.nome AS solicitante,
               FLOOR(EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - c.criado_em)) / 60)
                   ::integer AS espera_minutos
        FROM chamados AS c
        LEFT JOIN usuarios AS u ON u.id = c.tecnico_id
        LEFT JOIN usuarios AS autor ON autor.id = c.autor_id
        JOIN sla_chamados s ON s.id=c.id
        WHERE c.status IN ('Aberto', 'Em atendimento', 'Aguardando peça', 'Aguardando cliente')
          AND (%s='' OR strpos(lower(c.titulo), lower(%s))>0 OR c.id::text=%s)
          AND (%s='' OR coalesce(s.prioridade, 'Sem dados')=%s)
          AND (%s='' OR c.categoria=%s) AND (%s='' OR c.status=%s)
        ORDER BY s.horas NULLS LAST, s.prazo, c.criado_em, c.id
        LIMIT %s OFFSET %s
        """,
        (busca, busca, busca.removeprefix('#'), prioridade, prioridade, categoria, categoria, situacao, situacao, limite, deslocamento),
    ).fetchall()


def buscar_pausa_aberta(conexao, chamado_id):
    return conexao.execute(
        """SELECT p.motivo, p.inicio AT TIME ZONE 'America/Sao_Paulo' AS inicio, p.reposicao_id
           FROM pausas_chamado p WHERE p.chamado_id=%s AND p.fim IS NULL""", (chamado_id,),
    ).fetchone()


def listar_reposicoes_pendentes(conexao):
    return conexao.execute(
        """SELECT r.id, p.pn, p.nome FROM reposicoes_pecas r JOIN pecas p ON p.id=r.peca_id
           WHERE r.recebido_em IS NULL ORDER BY r.solicitado_em DESC, r.id DESC LIMIT 50""",
    ).fetchall()
