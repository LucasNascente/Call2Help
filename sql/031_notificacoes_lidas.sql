CREATE TABLE notificacoes_lidas (
    usuario_id integer NOT NULL REFERENCES usuarios (id) ON DELETE CASCADE,
    chave_evento text NOT NULL,
    ocorrida_em timestamptz NOT NULL,
    PRIMARY KEY (usuario_id, chave_evento, ocorrida_em)
);
