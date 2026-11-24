-- Registra quem abriu o chamado e a unidade atendida.
ALTER TABLE chamados
    ADD COLUMN autor_id integer REFERENCES usuarios (id),
    ADD COLUMN unidade_id integer REFERENCES unidades (id);