BEGIN;

ALTER TABLE chamados ADD COLUMN foto_problema bytea;

-- Prazos iniciais em horas corridas. Cada reabertura inicia um novo ciclo.
CREATE VIEW sla_chamados AS
WITH ciclos AS (
    SELECT c.id, c.status,
           coalesce(r.reaberto_em, c.criado_em) AS inicio,
           r.resolvido_em,
           CASE
               WHEN c.impacto IS NULL OR c.atividade_continua IS NULL THEN NULL
               WHEN c.impacto = 'unidade' AND NOT c.atividade_continua THEN 4
               WHEN c.impacto = 'unidade' OR (c.impacto = 'equipe' AND NOT c.atividade_continua) THEN 12
               WHEN c.impacto = 'equipe' OR NOT c.atividade_continua THEN 24
               ELSE 48
           END AS horas
    FROM chamados c
    LEFT JOIN LATERAL (
        SELECT max(criado_em) AS resolvido_em,
               max(respondido_em) FILTER (WHERE resposta_cliente = 'reaberto') AS reaberto_em
        FROM relatorios_chamado
        WHERE chamado_id = c.id
    ) r ON true
), prazos AS (
    SELECT *, inicio + horas * interval '1 hour' AS prazo
    FROM ciclos
)
SELECT id, horas, prazo, prazo AT TIME ZONE 'America/Sao_Paulo' AS prazo_local,
       CASE horas WHEN 4 THEN 'Extrema' WHEN 12 THEN 'Alta'
                  WHEN 24 THEN 'Média' WHEN 48 THEN 'Baixa' END AS prioridade,
       CASE
           WHEN prazo IS NULL THEN NULL
           WHEN status IN ('Resolvido', 'Encerrado') AND resolvido_em < inicio THEN NULL
           WHEN status IN ('Resolvido', 'Encerrado') AND resolvido_em IS NULL THEN NULL
           WHEN status IN ('Resolvido', 'Encerrado') AND resolvido_em <= prazo THEN 'Cumprido'
           WHEN status IN ('Resolvido', 'Encerrado') THEN 'Resolvido com atraso'
           WHEN CURRENT_TIMESTAMP >= prazo THEN 'Vencido'
           ELSE 'No prazo'
       END AS situacao
FROM prazos;

COMMIT;
