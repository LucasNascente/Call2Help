CREATE TABLE sessoes (
    token_hash bytea PRIMARY KEY CHECK (octet_length(token_hash) = 32),
    usuario_id integer NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    versao integer NOT NULL,
    expira_em timestamptz NOT NULL
);

CREATE INDEX sessoes_expiracao ON sessoes (expira_em);
