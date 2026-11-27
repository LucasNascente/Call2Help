BEGIN;
CREATE TABLE participantes_chamado (
    chamado_id integer NOT NULL REFERENCES chamados(id),
    cliente_id integer NOT NULL REFERENCES usuarios(id),
    convidado_em timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (chamado_id, cliente_id)
);
ALTER TABLE mensagens_chamado DROP CONSTRAINT mensagens_chamado_texto_check;
ALTER TABLE mensagens_chamado
    ADD COLUMN anexo_nome text,
    ADD COLUMN anexo_tipo text,
    ADD COLUMN anexo_dados bytea,
    ADD CONSTRAINT mensagens_conteudo CHECK (
        char_length(texto) <= 4000 AND (btrim(texto) <> '' OR anexo_dados IS NOT NULL)
    ),
    ADD CONSTRAINT mensagens_anexo CHECK (
        (anexo_dados IS NULL AND anexo_nome IS NULL AND anexo_tipo IS NULL)
        OR (anexo_dados IS NOT NULL AND anexo_nome IS NOT NULL
            AND anexo_tipo IS NOT NULL AND anexo_tipo IN ('application/pdf','image/jpeg')
            AND octet_length(anexo_dados) BETWEEN 1 AND 5242880)
    );
COMMIT;
