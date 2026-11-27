-- Cada pessoa da equipe tem um registro da primeira abertura do chamado.
CREATE TABLE visualizacoes_chamado (
    chamado_id integer NOT NULL REFERENCES chamados(id),
    usuario_id integer NOT NULL REFERENCES usuarios(id),
    perfil text NOT NULL CHECK (perfil IN ('tecnico', 'gestor')),
    visualizada_em timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (chamado_id, usuario_id, perfil)
);
