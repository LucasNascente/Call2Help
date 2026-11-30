"""Indicadores do gestor por data de abertura do chamado."""
import csv
from datetime import date, datetime, timedelta
from io import StringIO
from zoneinfo import ZoneInfo

from flask import Blueprint, Response, abort, render_template, request
from psycopg.rows import dict_row

from autenticacao import exige_perfil
from banco import banco


metricas = Blueprint("metricas", __name__)
FUSO = ZoneInfo("America/Sao_Paulo")


def periodo():
    hoje = datetime.now(FUSO).date()
    try:
        inicio = date.fromisoformat(request.args["inicio"]) if request.args.get("inicio") else hoje - timedelta(days=29)
        fim = date.fromisoformat(request.args["fim"]) if request.args.get("fim") else hoje
        if inicio > fim:
            raise ValueError
        exclusivo = fim + timedelta(days=1)
    except (ValueError, OverflowError):
        abort(400, description="Informe um período válido, com a data final a partir da inicial.")
    return inicio, fim, exclusivo


def consultar(inicio, fim):
    with banco(row_factory=dict_row) as db:
        return db.execute(
            """
            WITH base AS (
                SELECT c.id, c.categoria, c.empresa_id, c.tecnico_id, c.status,
                       coalesce(e.nome, 'Sem empresa') AS empresa,
                       coalesce(u.nome, 'Sem técnico') AS tecnico,
                       to_char(c.criado_em AT TIME ZONE 'America/Sao_Paulo', 'YYYY-MM') AS mes,
                       s.situacao, s.tempo_util,
                       coalesce(r.tem_resolucao, false) AS tem_resolucao,
                       coalesce(r.reaberto, false) AS reaberto
                FROM chamados c JOIN sla_chamados s ON s.id=c.id
                LEFT JOIN empresas e ON e.id=c.empresa_id LEFT JOIN usuarios u ON u.id=c.tecnico_id
                LEFT JOIN LATERAL (
                    SELECT true AS tem_resolucao, bool_or(resposta_cliente='reaberto') AS reaberto
                    FROM relatorios_chamado WHERE chamado_id=c.id HAVING count(*)>0
                ) r ON true
                WHERE c.criado_em >= (%s::date::timestamp AT TIME ZONE 'America/Sao_Paulo')
                  AND c.criado_em < (%s::date::timestamp AT TIME ZONE 'America/Sao_Paulo')
            ), contagens AS (
                SELECT 'Empresa' AS grupo, empresa AS nome, count(*) AS chamados
                FROM base GROUP BY empresa_id, empresa
                UNION ALL SELECT 'Técnico', tecnico, count(*) FROM base GROUP BY tecnico_id, tecnico
                UNION ALL SELECT 'Mês', mes, count(*) FROM base GROUP BY mes
                UNION ALL SELECT 'Categoria', categoria, count(*) FROM base GROUP BY categoria
            )
            SELECT 'Resumo' AS grupo, '' AS nome, count(*) AS chamados,
                   count(*) FILTER (WHERE status IN ('Resolvido','Encerrado')) AS resolvidos,
                   count(*) FILTER (WHERE situacao IN ('Cumprido','Resolvido com atraso')) AS com_sla,
                   round(100.0 * count(*) FILTER (WHERE situacao='Cumprido')
                         / nullif(count(*) FILTER (WHERE situacao IN ('Cumprido','Resolvido com atraso')),0),1) AS sla,
                   round(avg(extract(epoch FROM tempo_util) / 3600)
                         FILTER (WHERE status IN ('Resolvido','Encerrado')),2) AS horas,
                   count(*) FILTER (WHERE tem_resolucao) AS com_relatorio,
                   round(100.0 * count(*) FILTER (WHERE reaberto)
                         / nullif(count(*) FILTER (WHERE tem_resolucao),0),1) AS reabertura
            FROM base
            UNION ALL
            SELECT grupo, nome, chamados, NULL, NULL, NULL, NULL, NULL, NULL FROM contagens
            ORDER BY grupo, nome
            """, (inicio, fim),
        ).fetchall()


@metricas.get("/gestao/metricas")
@exige_perfil("gestor")
def index():
    inicio, fim, exclusivo = periodo()
    linhas = consultar(inicio, exclusivo)
    resumo = next(linha for linha in linhas if linha["grupo"] == "Resumo")
    return render_template("metricas.html", inicio=inicio, fim=fim, resumo=resumo,
                           linhas=[linha for linha in linhas if linha["grupo"] != "Resumo"])


def texto_csv(valor):
    if valor and valor.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + valor
    return valor


@metricas.get("/gestao/metricas.csv")
@exige_perfil("gestor")
def exportar():
    inicio, fim, exclusivo = periodo()
    saida = StringIO()
    escritor = csv.writer(saida, delimiter=";")
    escritor.writerow(("Início", "Fim", "Grupo", "Nome", "Chamados", "Resolvidos", "Com SLA",
                       "SLA cumprido (%)", "Tempo médio útil (h)", "Com relatório", "Reabertura (%)"))
    for linha in consultar(inicio, exclusivo):
        escritor.writerow((inicio, fim, linha["grupo"], texto_csv(linha["nome"]), linha["chamados"], linha["resolvidos"],
                           linha["com_sla"], linha["sla"], linha["horas"], linha["com_relatorio"], linha["reabertura"]))
    r = Response("\ufeff" + saida.getvalue(), content_type="text/csv; charset=utf-8")
    r.headers.set("Content-Disposition", "attachment", filename=f"call2help-metricas-{inicio}-{fim}.csv")
    r.cache_control.no_store = True
    return r
