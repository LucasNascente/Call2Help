BEGIN;
CREATE TABLE equipamentos (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    empresa_id integer NOT NULL REFERENCES empresas(id),
    patrimonio varchar(80) NOT NULL,
    nome varchar(120) NOT NULL,
    local varchar(200),
    UNIQUE (empresa_id, patrimonio)
);
ALTER TABLE chamados ADD COLUMN equipamento_id integer REFERENCES equipamentos(id);
CREATE INDEX ON chamados(equipamento_id);

CREATE TABLE visitas_chamado (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    chamado_id integer NOT NULL REFERENCES chamados(id),
    tecnico_id integer NOT NULL REFERENCES usuarios(id),
    agendada_em timestamptz NOT NULL,
    status text NOT NULL DEFAULT 'Agendada' CHECK (status IN ('Agendada', 'Realizada', 'Cancelada')),
    observacao varchar(1000),
    encerrada_em timestamptz
);
CREATE INDEX ON visitas_chamado(chamado_id, agendada_em);
COMMIT;
