BEGIN;
CREATE TABLE pecas (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pn varchar(80) NOT NULL UNIQUE,
    nome varchar(120) NOT NULL,
    estoque integer NOT NULL DEFAULT 0 CHECK (estoque >= 0)
);
CREATE TABLE reposicoes_pecas (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    peca_id integer NOT NULL REFERENCES pecas(id),
    quantidade integer NOT NULL CHECK (quantidade BETWEEN 1 AND 100000),
    solicitado_por integer NOT NULL REFERENCES usuarios(id),
    solicitado_em timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    recebido_por integer REFERENCES usuarios(id),
    recebido_em timestamptz
);
CREATE TABLE retiradas_pecas (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    peca_id integer NOT NULL REFERENCES pecas(id),
    chamado_id integer NOT NULL REFERENCES chamados(id),
    quantidade integer NOT NULL CHECK (quantidade BETWEEN 1 AND 100000),
    retirado_por integer NOT NULL REFERENCES usuarios(id),
    retirado_em timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    destino text CHECK (destino IN ('Instalada', 'Devolvida')),
    equipamento_id integer REFERENCES equipamentos(id),
    finalizado_por integer REFERENCES usuarios(id),
    finalizado_em timestamptz,
    CHECK ((destino = 'Instalada' AND equipamento_id IS NOT NULL) OR
           (destino IS DISTINCT FROM 'Instalada' AND equipamento_id IS NULL))
);
CREATE INDEX ON retiradas_pecas(chamado_id, id);
CREATE INDEX ON retiradas_pecas(equipamento_id, finalizado_em);
COMMIT;
