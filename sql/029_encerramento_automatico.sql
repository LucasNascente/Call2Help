ALTER TABLE relatorios_chamado DROP CONSTRAINT relatorios_resposta_cliente_check;
ALTER TABLE relatorios_chamado ADD CONSTRAINT relatorios_resposta_cliente_check CHECK ((
    (resposta_cliente IS NULL AND respondido_em IS NULL AND motivo_reabertura IS NULL)
    OR (resposta_cliente IN ('ciente', 'automatico') AND respondido_em IS NOT NULL AND motivo_reabertura IS NULL)
    OR (resposta_cliente = 'reaberto' AND respondido_em IS NOT NULL
        AND char_length(btrim(motivo_reabertura)) BETWEEN 1 AND 4000)
) IS TRUE);

CREATE INDEX chamados_pendentes_de_ciencia ON chamados(id) WHERE status = 'Resolvido';
