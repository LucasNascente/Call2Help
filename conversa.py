from pathlib import PurePath

from flask import abort

from fotos import preparar_foto


def listar_historico(conexao, chamado_id):
    # Reúne os eventos já persistidos e as mensagens sem duplicar registros históricos.
    return conexao.execute(
        """
        WITH eventos AS (
            SELECT c.criado_em AS quando, 0 AS ordem, c.id,
                   CASE WHEN u.id IS NULL THEN 'Chamado aberto.'
                        ELSE concat('Chamado aberto por ', u.nome, '.') END AS texto,
                   NULL::text AS nome, NULL::text AS anexo_nome, NULL::text AS anexo_tipo
            FROM chamados c LEFT JOIN usuarios u ON u.id=c.autor_id
            WHERE c.id=%(chamado)s
            UNION ALL
            SELECT a.criado_em, 1, a.id,
                   CASE WHEN a.motivo_escalonamento IS NULL THEN concat('Atendimento atribuído a ', t.nome, '.')
                        ELSE concat('Chamado escalonado para ', t.nome, '. Motivo: ', a.motivo_escalonamento)
                   END, NULL, NULL, NULL
            FROM atribuicoes_chamados a JOIN usuarios t ON t.id=a.tecnico_id
            WHERE a.chamado_id=%(chamado)s
            UNION ALL
            SELECT r.criado_em, 2, r.id, concat('Chamado resolvido por ', t.nome, '.'), NULL, NULL, NULL
            FROM relatorios_chamado r JOIN usuarios t ON t.id=r.tecnico_id
            WHERE r.chamado_id=%(chamado)s
            UNION ALL
            SELECT r.respondido_em, 3, r.id,
                   CASE r.resposta_cliente
                       WHEN 'reaberto' THEN concat('Chamado reaberto. Motivo: ', r.motivo_reabertura)
                       WHEN 'automatico' THEN 'Chamado encerrado automaticamente após o prazo de resposta.'
                       WHEN 'ciente' THEN 'Ciência confirmada pelo cliente. Chamado encerrado.'
                   END, NULL, NULL, NULL
            FROM relatorios_chamado r
            WHERE r.chamado_id=%(chamado)s AND r.resposta_cliente IS NOT NULL
            UNION ALL
            SELECT p.inicio, 5, p.id, concat(p.situacao, '. Motivo: ', p.motivo), NULL, NULL, NULL
            FROM pausas_chamado p WHERE p.chamado_id=%(chamado)s
            UNION ALL
            SELECT p.fim, 6, p.id, 'Atendimento retomado.', NULL, NULL, NULL
            FROM pausas_chamado p WHERE p.chamado_id=%(chamado)s AND p.fim IS NOT NULL
            UNION ALL
            SELECT m.criado_em, 4, m.id, m.texto, u.nome, m.anexo_nome, m.anexo_tipo
            FROM mensagens_chamado m JOIN usuarios u ON u.id=m.autor_id
            WHERE m.chamado_id=%(chamado)s
        )
        SELECT id, texto, nome, anexo_nome, anexo_tipo, quando, quando AT TIME ZONE 'America/Sao_Paulo' AS horario
        FROM eventos ORDER BY quando, ordem, id
        """, {"chamado": chamado_id},
    ).fetchall()


def participantes_da_conversa(chamado, usuario):
    return (
        (usuario["perfil"] == "cliente" and (chamado["autor_id"] == usuario["id"] or chamado["convidado"]))
        or (usuario["perfil"] == "tecnico" and chamado["tecnico_id"] == usuario["id"])
    )


# As imagens são recodificadas; documentos são sempre oferecidos para download.
def ler_anexo(arquivo):
    if not arquivo or not arquivo.filename:
        return None, None, None
    nome = PurePath(arquivo.filename.replace(chr(92), "/")).name
    nome = "".join(c for c in nome if c.isprintable())[:180]
    if not nome:
        abort(400, description="O anexo precisa ter um nome.")
    if nome.lower().endswith(".pdf"):
        dados = arquivo.stream.read(5 * 1024 * 1024 + 1)
        if len(dados) > 5 * 1024 * 1024 or not dados.startswith(b"%PDF-") or b"%%EOF" not in dados[-1024:]:
            abort(400, description="Envie um PDF válido de até 5 MB.")
        return nome, "application/pdf", dados
    try:
        imagem = preparar_foto(arquivo, tamanho=1280)
    except ValueError as exc:
        abort(400, description=str(exc))
    return PurePath(nome).stem + ".jpg", "image/jpeg", imagem
