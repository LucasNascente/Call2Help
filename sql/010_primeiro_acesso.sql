BEGIN;
ALTER TABLE solicitacoes_acesso
    ADD COLUMN senha_temporaria_hash text,
    ADD COLUMN ativada boolean NOT NULL DEFAULT false;

UPDATE solicitacoes_acesso s SET ativada = true
WHERE status = 'Aprovada' AND EXISTS (
    SELECT 1 FROM usuarios u WHERE u.email = s.email
);
COMMIT;
