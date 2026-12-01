"""Carrega os dados fictícios do portfólio em um banco exclusivo de demonstração."""

from datetime import timedelta
from getpass import getpass
import os

import psycopg
from werkzeug.security import generate_password_hash


BANCO_DEMO = "call2help_demo"
EMPRESAS = ("Aurora Comércio (Demo)", "Horizonte Serviços (Demo)")
EQUIPAMENTOS = (
    (0, "AUR-001", "Estação do caixa", "Loja Centro"),
    (0, "AUR-002", "Impressora de etiquetas", "Expedição"),
    (1, "HOR-001", "Roteador da filial", "Filial Norte"),
    (1, "HOR-002", "Notebook do financeiro", "Escritório"),
)
# Equipamento, categoria, situação, impacto, continuidade, idade em horas, título e relato.
CHAMADOS = (
    (0, "Hardware", "Aberto", "unidade", False, 1, "Caixa principal reinicia sozinho",
     "O caixa reinicia ao emitir o comprovante e a loja está sem atendimento."),
    (2, "Rede", "Aberto", "equipe", False, 18, "Wi-Fi indisponível na sala de reuniões",
     "Os notebooks da equipe não conseguem se conectar desde a manhã."),
    (3, "Software", "Em atendimento", "pessoa", True, 7, "Planilha fecha ao exportar PDF",
     "O fechamento mensal segue em um segundo computador enquanto investigamos a falha."),
    (1, "Impressora", "Aguardando peça", "equipe", False, 16, "Impressora puxa duas etiquetas",
     "O rolete de alimentação está desgastado e as etiquetas saem cortadas."),
    (2, "Rede", "Aguardando cliente", "equipe", True, 20, "Conexão cai após o almoço",
     "Quedas curtas afetam chamadas de vídeo, mas os demais sistemas continuam disponíveis."),
    (0, "Hardware", "Resolvido", "equipe", False, 22, "Monitor do caixa perde vídeo",
     "A imagem desaparece ao movimentar o suporte do monitor."),
    (3, "Software", "Encerrado", "equipe", False, 76, "Atualização impede acesso ao financeiro",
     "O aplicativo de conciliação mostra uma mensagem de versão incompatível."),
    (1, "Impressora", "Encerrado", "pessoa", True, 90, "Etiquetas saem sem código de barras",
     "O modelo novo imprime o texto, mas omite o código usado na conferência."),
    (2, "Rede", "Em atendimento", "unidade", False, 50, "VPN da filial volta a cair",
     "O acesso à matriz voltou a falhar depois do primeiro reparo."),
    (0, "Outros", "Aberto", "pessoa", True, 3, "Solicitação de inspeção preventiva",
     "A equipe quer agendar uma inspeção no posto de atendimento antes do inventário."),
)
RELATORIOS = {
    5: (4, None, None, "Cabo de vídeo com mau contato", "Cabo substituído e conector fixado"),
    6: (23, "ciente", None, "Versão do cliente incompatível", "Atualização validada e reaplicada"),
    7: (5, "ciente", None, "Campo do código ausente no modelo", "Modelo corrigido e publicado"),
    8: (2, "reaberto", "A VPN voltou a cair na troca de turno.",
        "Rota da VPN ficou indisponível", "Rota refeita e conectividade restabelecida"),
}


def popular_demo(db, senha):
    with db.transaction():
        banco, agora = db.execute("SELECT current_database(), CURRENT_TIMESTAMP").fetchone()
        if banco != BANCO_DEMO:
            raise ValueError(f"Use um banco exclusivo chamado {BANCO_DEMO}.")
        db.execute("SELECT pg_advisory_xact_lock(63573020)")
        db.execute("""CREATE TABLE IF NOT EXISTS cargas_demo_call2help (
            versao integer PRIMARY KEY
        )""")
        if not db.execute("INSERT INTO cargas_demo_call2help VALUES (1) ON CONFLICT DO NOTHING RETURNING versao").fetchone():
            return False

        empresas = [db.execute("INSERT INTO empresas (nome) VALUES (%s) RETURNING id", (nome,)).fetchone()[0]
                    for nome in EMPRESAS]
        hash_senha = generate_password_hash(senha)
        contas = {}
        for login, nome, perfil, empresa, nivel, categorias in (
            ("cliente.aurora", "Lívia Monteiro", "cliente", empresas[0], 1, []),
            ("cliente.horizonte", "Rafael Luz", "cliente", empresas[1], 1, []),
            ("gestor", "Helena Prado", "gestor", None, 1, []),
            ("tecnico", "Caio Ramos", "tecnico", None, 2, ["Hardware", "Impressora", "Software"]),
            ("tecnico.redes", "Bruna Teixeira", "tecnico", None, 3, ["Rede"]),
            ("logistica", "Nina Alves", "logistica", None, 1, []),
        ):
            contas[login] = db.execute(
                """INSERT INTO usuarios (nome, email, perfil, empresa_id, senha_hash, nivel_tecnico, categorias_tecnicas)
                   VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (nome, f"{login}@example.test", perfil, empresa, hash_senha, nivel, categorias),
            ).fetchone()[0]
        equipamentos = [db.execute(
            "INSERT INTO equipamentos (empresa_id, patrimonio, nome, local) VALUES (%s, %s, %s, %s) RETURNING id",
            (empresas[empresa], patrimonio, nome, local),
        ).fetchone()[0] for empresa, patrimonio, nome, local in EQUIPAMENTOS]

        rolete, cabo, _ = [db.execute(
            "INSERT INTO pecas (pn, nome, estoque) VALUES (%s, %s, %s) RETURNING id", peca,
        ).fetchone()[0] for peca in (
            ("DEMO-ROL-01", "Rolete de alimentação", 0), ("DEMO-HDMI-02", "Cabo HDMI de 2 m", 8),
            ("DEMO-FON-65", "Fonte USB-C de 65 W", 4),
        )]
        reposicao = db.execute(
            """INSERT INTO reposicoes_pecas (peca_id, quantidade, solicitado_por, solicitado_em)
               VALUES (%s, 5, %s, %s) RETURNING id""",
            (rolete, contas["logistica"], agora - timedelta(hours=13)),
        ).fetchone()[0]

        for indice, (equipamento, categoria, status, impacto, continua, idade, titulo, descricao) in enumerate(CHAMADOS):
            empresa, _, _, local = EQUIPAMENTOS[equipamento]
            cliente = contas[("cliente.aurora", "cliente.horizonte")[empresa]]
            tecnico = contas["tecnico.redes" if categoria == "Rede" else "tecnico"] if status != "Aberto" else None
            abertura = agora - timedelta(hours=idade)
            chamado = db.execute(
                """INSERT INTO chamados (titulo, descricao, status, categoria, impacto, atividade_continua,
                       empresa_id, autor_id, local_atendimento, equipamento_id, tecnico_id, criado_em)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (titulo, descricao, status, categoria, impacto, continua, empresas[empresa], cliente, local,
                 equipamentos[equipamento], tecnico, abertura),
            ).fetchone()[0]
            if tecnico is None:
                continue
            db.execute(
                """INSERT INTO atribuicoes_chamados (chamado_id, gestor_id, tecnico_id, criado_em)
                   VALUES (%s, %s, %s, %s)""", (chamado, contas["gestor"], tecnico, abertura + timedelta(minutes=30)),
            )
            if indice in RELATORIOS:
                horas, resposta, motivo, diagnostico, servico = RELATORIOS[indice]
                conclusao = abertura + timedelta(hours=horas)
                respondido = None
                if resposta == "reaberto":
                    respondido = agora - timedelta(hours=1)
                elif resposta:
                    respondido = conclusao + timedelta(hours=1)
                db.execute(
                    """INSERT INTO relatorios_chamado (chamado_id, tecnico_id, diagnostico, servico_realizado,
                           conclusao_atendimento, criado_em, resposta_cliente, respondido_em, motivo_reabertura)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (chamado, tecnico, diagnostico, servico, "Teste funcional concluído com sucesso.", conclusao,
                     resposta, respondido, motivo),
                )
            if status in ("Aguardando peça", "Aguardando cliente"):
                aguardando_peca = status == "Aguardando peça"
                motivo = ("Aguardando a reposição do rolete de alimentação." if aguardando_peca else
                          "Confirme o horário da queda e se ela afeta também a rede por cabo.")
                pausa = abertura + timedelta(hours=3)
                db.execute(
                    """INSERT INTO pausas_chamado (chamado_id, usuario_id, situacao, motivo, reposicao_id, inicio)
                       VALUES (%s, %s, %s, %s, %s, %s)""",
                    (chamado, tecnico, status, motivo, reposicao if aguardando_peca else None, pausa),
                )
                db.execute(
                    "INSERT INTO mensagens_chamado (chamado_id, autor_id, texto, criado_em) VALUES (%s, %s, %s, %s)",
                    (chamado, tecnico, motivo, pausa),
                )
            if indice == 5:
                db.execute(
                    """INSERT INTO retiradas_pecas (peca_id, chamado_id, quantidade, retirado_por, retirado_em,
                           destino, equipamento_id, finalizado_por, finalizado_em)
                       VALUES (%s, %s, 1, %s, %s, 'Instalada', %s, %s, %s)""",
                    (cabo, chamado, tecnico, abertura + timedelta(hours=2), equipamentos[equipamento], tecnico, conclusao),
                )
            if indice == 2:
                db.execute(
                    """INSERT INTO visitas_chamado (chamado_id, tecnico_id, agendada_em, observacao)
                       VALUES (%s, %s, %s, %s)""",
                    (chamado, tecnico, agora + timedelta(days=2), "Reproduzir a falha no posto do financeiro."),
                )
        return True


def main():
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise SystemExit(f"Defina DATABASE_URL para o banco {BANCO_DEMO} já migrado.")
    senha = os.getenv("CALL2HELP_DEMO_SENHA") or getpass("Senha para as contas da demonstração: ")
    if len(senha) < 12:
        raise SystemExit("Use uma senha com pelo menos 12 caracteres.")
    try:
        with psycopg.connect(dsn, connect_timeout=5) as db:
            criou = popular_demo(db, senha)
    except ValueError as erro:
        raise SystemExit(str(erro)) from erro
    print("Dados fictícios carregados." if criou else "Os dados de demonstração já estão carregados.")


if __name__ == "__main__":
    main()
