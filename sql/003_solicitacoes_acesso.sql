CREATE TABLE unidades (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nome text NOT NULL UNIQUE
);

CREATE TABLE solicitacoes_acesso (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nome text NOT NULL,
    email text NOT NULL,
    unidade_id integer NOT NULL REFERENCES unidades (id),
    status text NOT NULL DEFAULT 'Pendente'
        CHECK (status IN ('Pendente', 'Aprovada', 'Recusada')),
    criado_em timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE UNIQUE INDEX solicitacoes_acesso_email_pendente
    ON solicitacoes_acesso (email)
    WHERE status = 'Pendente';