CREATE TABLE chamados (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    titulo text NOT NULL,
    descricao text NOT NULL,
    status text NOT NULL DEFAULT 'Aberto',
    criado_em timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);