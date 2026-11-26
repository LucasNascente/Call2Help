BEGIN;

-- Cada resolução recebe, no máximo, uma decisão do autor.
ALTER TABLE relatorios_chamado
    ADD COLUMN resposta_cliente text,
    ADD COLUMN respondido_em timestamptz,
    ADD COLUMN motivo_reabertura text,
    ADD CONSTRAINT relatorios_resposta_cliente_check CHECK ((
        (resposta_cliente IS NULL AND respondido_em IS NULL AND motivo_reabertura IS NULL)
        OR (resposta_cliente = 'ciente' AND respondido_em IS NOT NULL AND motivo_reabertura IS NULL)
        OR (resposta_cliente = 'reaberto' AND respondido_em IS NOT NULL
            AND char_length(btrim(motivo_reabertura)) BETWEEN 1 AND 4000)
    ) IS TRUE);

COMMIT;