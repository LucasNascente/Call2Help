CREATE TABLE usuarios (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nome text NOT NULL,
    email text NOT NULL UNIQUE,
    senha_hash text NOT NULL,
    perfil text NOT NULL
        CHECK (perfil IN ('administrador', 'cliente', 'gestor', 'tecnico', 'logistica')),
    unidade_id integer REFERENCES unidades (id),
    criado_em timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (perfil <> 'cliente' OR unidade_id IS NOT NULL)
);