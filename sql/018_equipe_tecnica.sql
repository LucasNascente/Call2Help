BEGIN;
ALTER TABLE usuarios
    ADD COLUMN nivel_tecnico smallint NOT NULL DEFAULT 1 CHECK (nivel_tecnico BETWEEN 1 AND 3),
    ADD COLUMN especialidades text NOT NULL DEFAULT '' CHECK (char_length(especialidades) <= 160);
ALTER TABLE chamados ADD COLUMN nivel_exigido smallint NOT NULL DEFAULT 1 CHECK (nivel_exigido BETWEEN 1 AND 3);
ALTER TABLE atribuicoes_chamados ADD COLUMN motivo_escalonamento text;
COMMIT;
