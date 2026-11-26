-- Renomeia o campo e preserva o conteúdo dos relatórios existentes.
ALTER TABLE relatorios_chamado
    RENAME COLUMN resultado_teste TO conclusao_atendimento;
