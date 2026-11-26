BEGIN;

-- Preserva os IDs e todos os vínculos existentes ao adotar o cadastro de empresas.
ALTER TABLE unidades RENAME TO empresas;
ALTER TABLE solicitacoes_acesso RENAME COLUMN unidade_id TO empresa_id;
ALTER TABLE usuarios RENAME COLUMN unidade_id TO empresa_id;
ALTER TABLE chamados RENAME COLUMN unidade_id TO empresa_id;
ALTER TABLE chamados ADD COLUMN local_atendimento varchar(200);

COMMIT;
