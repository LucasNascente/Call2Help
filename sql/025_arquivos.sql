ALTER TABLE usuarios ADD COLUMN foto_arquivo uuid;
ALTER TABLE solicitacoes_acesso ADD COLUMN foto_arquivo uuid;
ALTER TABLE chamados ADD COLUMN foto_arquivo uuid;

ALTER TABLE mensagens_chamado
    ADD COLUMN anexo_arquivo uuid,
    DROP CONSTRAINT mensagens_conteudo,
    DROP CONSTRAINT mensagens_anexo,
    ADD CONSTRAINT mensagens_conteudo CHECK (
        char_length(texto) <= 4000
        AND (btrim(texto) <> '' OR anexo_dados IS NOT NULL OR anexo_arquivo IS NOT NULL)
    ),
    ADD CONSTRAINT mensagens_anexo CHECK (
        (anexo_dados IS NULL AND anexo_arquivo IS NULL AND anexo_nome IS NULL AND anexo_tipo IS NULL)
        OR (
            num_nonnulls(anexo_dados, anexo_arquivo) = 1
            AND anexo_nome IS NOT NULL AND anexo_tipo IS NOT NULL
            AND anexo_tipo IN ('application/pdf','image/jpeg')
            AND (anexo_dados IS NULL OR octet_length(anexo_dados) BETWEEN 1 AND 5242880)
        )
    );
