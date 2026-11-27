import psycopg
from flask import Blueprint, redirect, render_template, session, url_for
from psycopg.rows import dict_row

from perfil import identidade


painel = Blueprint("painel", __name__)


def secao(db, icone, titulo, vazio, consulta, parametros=(), *, destino=None, geral=None):
    linhas = db.execute(consulta, parametros).fetchall()
    for linha in linhas:
        if destino:
            rota, argumento = destino
            linha["link"] = url_for(rota, **{argumento: linha["id"]})
        elif geral:
            linha["link"] = url_for(geral)
    return {"icone": icone, "titulo": titulo, "vazio": vazio, "linhas": linhas}


def tecnico(db, usuario):
    id = usuario["id"]
    chamado = ("chamados.detalhes_chamado", "chamado_id")
    return [
        secao(db, "tempo", "Prazos de resolução", "Nenhum atendimento com prazo pendente.",
              """
              SELECT c.id, concat('#', c.id, ' · ', c.titulo) AS titulo,
                     concat(s.prioridade, ' · ', s.situacao) AS detalhe, s.prazo_local AS data,
                     s.situacao = 'Vencido' AS urgente
              FROM chamados c JOIN sla_chamados s ON s.id=c.id
              WHERE c.tecnico_id=%s AND c.status IN ('Aberto', 'Em atendimento') AND s.prazo IS NOT NULL
              ORDER BY s.prazo, c.id LIMIT 5
              """, (id,), destino=chamado),
        secao(db, "local", "Visitas agendadas", "Nenhuma visita agendada nos seus chamados.",
              """
              SELECT c.id, concat('#', c.id, ' · ', c.titulo) AS titulo,
                     concat_ws(' · ', c.local_atendimento, u.nome) AS detalhe,
                     v.agendada_em AT TIME ZONE 'America/Sao_Paulo' AS data
              FROM visitas_chamado v JOIN chamados c ON c.id=v.chamado_id
              JOIN usuarios u ON u.id=v.tecnico_id
              WHERE c.tecnico_id=%s AND v.status='Agendada'
              ORDER BY v.agendada_em, v.id LIMIT 5
              """, (id,), destino=("campo.chamado", "chamado_id")),
        secao(db, "arquivo", "Peças pendentes", "Nenhuma retirada pendente nos seus chamados.",
              """
              SELECT c.id, concat(p.pn, ' · ', p.nome) AS titulo,
                     concat(r.quantidade, ' un. · chamado #', c.id) AS detalhe
              FROM retiradas_pecas r JOIN chamados c ON c.id=r.chamado_id
              JOIN pecas p ON p.id=r.peca_id
              WHERE c.tecnico_id=%s AND r.destino IS NULL
              ORDER BY r.retirado_em, r.id LIMIT 5
              """, (id,), destino=("logistica.chamado_pecas", "chamado_id")),
    ]


def gestor(db, _usuario):
    chamado = ("chamados.detalhes_chamado", "chamado_id")
    return [
        secao(db, "ticket", "Chamados sem responsável", "Todos os chamados abertos estão atribuídos.",
              """
              SELECT c.id, concat('#', c.id, ' · ', c.titulo) AS titulo,
                     concat_ws(' · ', e.nome, s.prioridade) AS detalhe
              FROM chamados c JOIN sla_chamados s ON s.id=c.id LEFT JOIN empresas e ON e.id=c.empresa_id
              WHERE c.status IN ('Aberto', 'Em atendimento') AND c.tecnico_id IS NULL
              ORDER BY s.horas NULLS LAST, c.criado_em, c.id LIMIT 5
              """, destino=chamado),
        secao(db, "aviso", "SLA vencido ou próximo do prazo", "Nenhum prazo vencido ou com vencimento nas próximas 8 horas.",
              """
              SELECT c.id, concat('#', c.id, ' · ', c.titulo) AS titulo,
                     concat(s.prioridade, ' · ', CASE WHEN s.situacao='Vencido'
                            THEN 'Vencido' ELSE 'Vence em até 8 h' END) AS detalhe, s.prazo_local AS data,
                     s.situacao = 'Vencido' AS urgente
              FROM chamados c JOIN sla_chamados s ON s.id=c.id
              WHERE c.status IN ('Aberto', 'Em atendimento') AND s.prazo <= CURRENT_TIMESTAMP + interval '8 hours'
              ORDER BY s.prazo, c.id LIMIT 5
              """, destino=chamado),
        secao(db, "participantes", "Carga da equipe técnica", "Nenhum técnico cadastrado.",
              """
              SELECT u.nome AS titulo, concat('N', u.nivel_tecnico, ' · ', count(c.id), ' em atendimento') AS detalhe
              FROM usuarios u LEFT JOIN chamados c ON c.tecnico_id=u.id AND c.status='Em atendimento'
              WHERE u.perfil='tecnico'
              GROUP BY u.id ORDER BY count(c.id) DESC, u.nome, u.id LIMIT 5
              """, geral="chamados.equipe_gestor"),
    ]


def logistica(db, _usuario):
    return [
        secao(db, "arquivo", "Peças sem estoque", "Nenhuma peça cadastrada está com saldo zero.",
              "SELECT concat(pn, ' · ', nome) AS titulo FROM pecas WHERE estoque=0 ORDER BY pn LIMIT 5",
              geral="logistica.estoque"),
        secao(db, "tempo", "Reposições aguardando recebimento", "Nenhuma reposição pendente.",
              """
              SELECT concat(p.pn, ' · ', p.nome) AS titulo, concat(r.quantidade, ' un.') AS detalhe,
                     r.solicitado_em AT TIME ZONE 'America/Sao_Paulo' AS data
              FROM reposicoes_pecas r JOIN pecas p ON p.id=r.peca_id
              WHERE r.recebido_em IS NULL ORDER BY r.solicitado_em, r.id LIMIT 5
              """, geral="logistica.estoque"),
        secao(db, "fila", "Movimentações recentes", "Nenhuma movimentação registrada.",
              """
              WITH movimentos AS (
                  SELECT p.pn, p.nome, r.quantidade, 'Reposição recebida' AS operacao, r.recebido_em AS quando
                  FROM reposicoes_pecas r JOIN pecas p ON p.id=r.peca_id WHERE r.recebido_em IS NOT NULL
                  UNION ALL
                  SELECT p.pn, p.nome, r.quantidade, 'Retirada', r.retirado_em
                  FROM retiradas_pecas r JOIN pecas p ON p.id=r.peca_id
                  UNION ALL
                  SELECT p.pn, p.nome, r.quantidade, r.destino, r.finalizado_em
                  FROM retiradas_pecas r JOIN pecas p ON p.id=r.peca_id WHERE r.finalizado_em IS NOT NULL
              )
              SELECT concat(pn, ' · ', nome) AS titulo,
                     concat(operacao, ' · ', quantidade, ' un.') AS detalhe,
                     quando AT TIME ZONE 'America/Sao_Paulo' AS data
              FROM movimentos ORDER BY quando DESC, pn, operacao LIMIT 5
              """, geral="logistica.estoque"),
    ]


def administrador(db, _usuario):
    pendencias = """
        SELECT s.nome AS titulo, concat_ws(' · ', s.email, e.nome) AS detalhe
        FROM solicitacoes_acesso s JOIN empresas e ON e.id=s.empresa_id
        WHERE e.arquivada_em IS NULL AND s.status=%s AND NOT s.ativada
          AND NOT EXISTS (SELECT 1 FROM usuarios u WHERE u.email=s.email)
        ORDER BY s.criado_em, s.id LIMIT 5
    """
    return [
        secao(db, "solicitacoes", "Solicitações pendentes", "Nenhuma solicitação aguardando aprovação.",
              pendencias, ("Pendente",), geral="solicitacoes.pedidos_pendentes"),
        secao(db, "chave", "Contas aguardando ativação", "Nenhuma conta aguardando primeiro acesso.",
              pendencias, ("Aprovada",), geral="solicitacoes.pedidos_pendentes"),
    ]


def cliente(db, usuario):
    dados = (usuario["id"], usuario["empresa_id"])
    chamado = ("chamados.detalhes_chamado", "chamado_id")
    return [
        secao(db, "ticket", "Meus chamados em andamento", "Você não tem chamados em andamento.",
              """
              SELECT id, concat('#', id, ' · ', titulo) AS titulo, status AS detalhe
              FROM chamados WHERE autor_id=%s AND empresa_id=%s AND status IN ('Aberto', 'Em atendimento')
              ORDER BY criado_em DESC, id DESC LIMIT 5
              """, dados, destino=chamado),
        secao(db, "participantes", "Compartilhados comigo", "Nenhum chamado foi compartilhado com você.",
              """
              SELECT c.id, concat('#', c.id, ' · ', c.titulo) AS titulo, c.status AS detalhe
              FROM participantes_chamado p JOIN chamados c ON c.id=p.chamado_id
              WHERE p.cliente_id=%s AND c.empresa_id=%s
              ORDER BY p.convidado_em DESC, c.id DESC LIMIT 5
              """, dados, destino=chamado),
        secao(db, "ok", "Aguardando sua confirmação", "Nenhuma resolução aguardando sua ciência.",
              """
              SELECT c.id, concat('#', c.id, ' · ', c.titulo) AS titulo,
                     r.criado_em AT TIME ZONE 'America/Sao_Paulo' AS data
              FROM chamados c JOIN LATERAL (
                  SELECT criado_em, resposta_cliente FROM relatorios_chamado
                  WHERE chamado_id=c.id ORDER BY id DESC LIMIT 1
              ) r ON true
              WHERE c.autor_id=%s AND c.empresa_id=%s AND c.status='Resolvido' AND r.resposta_cliente IS NULL
              ORDER BY r.criado_em, c.id LIMIT 5
              """, dados, destino=chamado),
    ]


PERFIS = {
    "tecnico": (tecnico, (("Meus atendimentos", "chamados.meus_atendimentos"), ("Equipe", "chamados.equipe_gestor"))),
    "gestor": (gestor, (("Fila de chamados", "chamados.fila_chamados"), ("Equipamentos", "campo.equipamentos"))),
    "logistica": (logistica, (("Abrir estoque", "logistica.estoque"),)),
    "administrador": (administrador, (
        ("Revisar solicitações", "solicitacoes.pedidos_pendentes"),
        ("Cadastrar empresa", "administracao.empresas"),
        ("Cadastrar membro da equipe", "administracao.nova_conta"),
    )),
    "cliente": (cliente, (("Abrir chamado", "chamados.abrir_chamado"), ("Ver chamados", "chamados.meus_chamados"))),
}


@painel.get("/painel")
def inicio():
    id, perfil = identidade()
    if perfil not in PERFIS:
        return redirect(url_for("acesso.login"), code=303)
    with psycopg.connect(row_factory=dict_row) as db:
        usuario = db.execute(
            """
            SELECT u.id, u.nome, u.empresa_id FROM usuarios u
            LEFT JOIN empresas e ON e.id=u.empresa_id
            WHERE u.id=%s AND u.perfil=%s AND (u.perfil <> 'cliente' OR e.arquivada_em IS NULL)
            """, (id, perfil),
        ).fetchone()
        if not usuario:
            session.clear()
            return redirect(url_for("acesso.login"), code=303)
        montar_secoes, atalhos = PERFIS[perfil]
        secoes = montar_secoes(db, usuario)
    return render_template(
        "painel.html", usuario=usuario, perfil=perfil, secoes=secoes, atalhos=atalhos,
    )
