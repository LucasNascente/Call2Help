BEGIN;

ALTER TABLE usuarios
    ADD COLUMN sessao_versao integer NOT NULL DEFAULT 0,
    ADD COLUMN notificacoes_vistas_em timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP;

CREATE TABLE recuperacoes_senha (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario_id integer NOT NULL REFERENCES usuarios(id),
    solicitado_em timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    token_hash text UNIQUE,
    expira_em timestamptz,
    resolvida_em timestamptz,
    CHECK ((token_hash IS NULL) = (expira_em IS NULL)),
    CHECK (resolvida_em IS NULL OR token_hash IS NULL)
);

CREATE UNIQUE INDEX recuperacoes_pendentes_por_usuario
    ON recuperacoes_senha (usuario_id) WHERE resolvida_em IS NULL;

COMMIT;
