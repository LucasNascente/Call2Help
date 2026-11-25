-- Cada resolução gera um relatório e preserva os anteriores após reabertura.
CREATE TABLE relatorios_chamado (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    chamado_id integer NOT NULL REFERENCES chamados (id),
    tecnico_id integer NOT NULL REFERENCES usuarios (id),
    diagnostico text NOT NULL CHECK (btrim(diagnostico) <> ''),
    servico_realizado text NOT NULL CHECK (btrim(servico_realizado) <> ''),
    resultado_teste text NOT NULL CHECK (btrim(resultado_teste) <> ''),
    criado_em timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX ON relatorios_chamado (chamado_id, id);