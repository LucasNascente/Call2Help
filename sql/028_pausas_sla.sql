CREATE TABLE pausas_chamado (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    chamado_id integer NOT NULL REFERENCES chamados(id),
    usuario_id integer NOT NULL REFERENCES usuarios(id),
    situacao text NOT NULL CHECK (situacao IN ('Aguardando peça', 'Aguardando cliente')),
    motivo text NOT NULL CHECK (char_length(btrim(motivo)) BETWEEN 1 AND 500),
    reposicao_id integer REFERENCES reposicoes_pecas(id),
    inicio timestamptz NOT NULL DEFAULT clock_timestamp(),
    fim timestamptz,
    CHECK (fim IS NULL OR fim >= inicio),
    CHECK (reposicao_id IS NULL OR situacao = 'Aguardando peça')
);

CREATE UNIQUE INDEX pausas_chamado_aberta ON pausas_chamado(chamado_id) WHERE fim IS NULL;
CREATE INDEX pausas_chamado_periodos ON pausas_chamado(chamado_id, inicio);
CREATE INDEX pausas_chamado_reposicao ON pausas_chamado(reposicao_id) WHERE fim IS NULL;

CREATE OR REPLACE VIEW sla_chamados AS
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
), referencias AS (
    SELECT *, CASE WHEN status IN ('Resolvido', 'Encerrado') THEN resolvido_em
                   ELSE CURRENT_TIMESTAMP END AS referencia
    FROM ciclos
), contagem AS (
    SELECT r.*, coalesce(p.pausado, interval '0') AS pausado
    FROM referencias r
    LEFT JOIN LATERAL (
        SELECT sum(least(coalesce(p.fim, r.referencia), r.referencia) - greatest(p.inicio, r.inicio)) AS pausado
        FROM pausas_chamado p
        WHERE p.chamado_id = r.id AND p.inicio < r.referencia
          AND coalesce(p.fim, r.referencia) > r.inicio
    ) p ON true
), prazos AS (
    SELECT *, inicio + horas * interval '1 hour' + pausado AS prazo,
           CASE WHEN referencia >= inicio THEN referencia - inicio - pausado END AS tempo_util
    FROM contagem
)
SELECT id, horas, prazo, prazo AT TIME ZONE 'America/Sao_Paulo' AS prazo_local,
       CASE horas WHEN 4 THEN 'Extrema' WHEN 12 THEN 'Alta'
                  WHEN 24 THEN 'Média' WHEN 48 THEN 'Baixa' END AS prioridade,
       CASE
           WHEN prazo IS NULL OR tempo_util IS NULL THEN NULL
           WHEN status IN ('Resolvido', 'Encerrado') AND resolvido_em <= prazo THEN 'Cumprido'
           WHEN status IN ('Resolvido', 'Encerrado') THEN 'Resolvido com atraso'
           WHEN CURRENT_TIMESTAMP >= prazo THEN 'Vencido'
           WHEN status IN ('Aguardando peça', 'Aguardando cliente') THEN 'Pausado'
           ELSE 'No prazo'
       END AS situacao,
       inicio AS inicio_ciclo, tempo_util, pausado AS tempo_pausado
FROM prazos;
