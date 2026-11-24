BEGIN;

-- Guarda o técnico responsável atualmente.
ALTER TABLE chamados
    ADD COLUMN tecnico_id integer REFERENCES usuarios (id);

-- Registra quem atribuiu o chamado, para quem e quando.
CREATE TABLE atribuicoes_chamados (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    chamado_id integer NOT NULL REFERENCES chamados (id),
    gestor_id integer NOT NULL REFERENCES usuarios (id),
    tecnico_id integer NOT NULL REFERENCES usuarios (id),
    criado_em timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX ON chamados (tecnico_id);
CREATE INDEX ON atribuicoes_chamados (chamado_id, id);

COMMIT;