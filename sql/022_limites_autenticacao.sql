CREATE TABLE tentativas_autenticacao (
    chave text PRIMARY KEY,
    quantidade smallint NOT NULL CHECK (quantidade > 0),
    vence_em timestamptz NOT NULL
);

CREATE INDEX ON tentativas_autenticacao (vence_em);
