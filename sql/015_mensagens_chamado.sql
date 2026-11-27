CREATE TABLE mensagens_chamado (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    chamado_id integer NOT NULL REFERENCES chamados (id),
    autor_id integer NOT NULL REFERENCES usuarios (id),
    texto text NOT NULL CHECK (char_length(texto) <= 4000 AND btrim(texto) <> ''),
    criado_em timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX ON mensagens_chamado (chamado_id, id);
