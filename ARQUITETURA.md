# Arquitetura do Call2Help

O portal é um monólito Flask com páginas Jinja. Blueprints dividem o código por área. As rotas recebem formulários, aplicam permissões e renderizam páginas ou redirecionam. O módulo `atendimento.py` concentra as transições transacionais de atribuição, resolução e resposta à resolução. `estoque.py` concentra as movimentações que alteram saldos. Leituras e operações simples ainda usam SQL nos blueprints.

## Requisições e sessões

Uma sessão assinada guarda o ID do usuário, a versão da sessão e o horário de início. `autenticacao.py` carrega a conta ativa em `g.usuario`. Rotas e blueprints usam essa identidade para aplicar as permissões do perfil. As consultas de detalhe, imagens e anexos também verificam o acesso ao registro.

O formulário global de CSRF protege os métodos de escrita. Logout revoga todas as sessões da conta. A troca autenticada de e-mail ou senha revoga as outras sessões e atualiza a versão da sessão atual. Recuperação de senha e desativação revogam as sessões existentes. A desativação preserva os registros e permite que o gestor redistribua chamados pendentes.

## Persistência

Cada processo tem um pool PostgreSQL. Uma requisição reutiliza a mesma conexão, devolvida ao final do atendimento. Cada operação abre sua própria transação explícita. O PostgreSQL calcula o SLA na visão `sla_chamados`. As operações que mudam atribuição e estado de um chamado serializam as alterações na linha daquele chamado. O estoque usa atualizações condicionais para impedir saldo negativo e finalização duplicada.

O processo de migração serializa a aplicação de scripts e registra seus checksums. A fila filtra no servidor e a fila, o estoque e o cadastro de equipamentos limitam as linhas retornadas por página.

O banco guarda as referências a arquivos novos. O diretório de arquivos fica fora dos recursos públicos do Flask. O serviço verifica as permissões antes da leitura. A migração de binários antigos usa lotes e grava cada arquivo antes de registrar sua referência. Banco e diretório persistente precisam de backup conjunto.
