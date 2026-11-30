# Arquitetura do Call2Help

O portal é um monólito Flask com páginas Jinja. Blueprints dividem o código por área. As rotas recebem formulários, aplicam permissões e renderizam páginas ou redirecionam. O módulo `atendimento.py` concentra as transições transacionais de atribuição, resolução e resposta à resolução. `estoque.py` concentra as movimentações que alteram saldos. As consultas, os filtros e as operações de persistência dos chamados ficam em `chamados_repositorio.py`, que recebe a conexão e os parâmetros de autorização. Outras áreas ainda mantêm consultas simples nos blueprints.

## Requisições e sessões

O cookie assinado carrega um identificador aleatório. O PostgreSQL guarda apenas o hash desse identificador, a conta, a versão e o prazo de oito horas. A migração exige novo login para cookies emitidos antes dessa mudança. `autenticacao.py` carrega a conta ativa em `g.usuario`. Rotas e blueprints usam essa identidade para aplicar as permissões do perfil. As consultas de detalhe, imagens e anexos também verificam o acesso ao registro.

O formulário global de CSRF protege os métodos de escrita. A ação Sair revoga somente a sessão daquele aparelho. A versão da conta serve para revogação em conjunto. A troca autenticada de e-mail ou senha avança essa versão e atualiza a sessão atual na mesma transação. Recuperação de senha e desativação revogam as sessões existentes. Escolhemos PostgreSQL para aproveitar as transações existentes e manter a revogação consistente entre processos. A desativação preserva os registros e permite que o gestor redistribua chamados pendentes.

## Persistência

Cada processo tem um pool PostgreSQL. Uma requisição reutiliza a mesma conexão, devolvida ao final do atendimento. Cada operação abre sua própria transação explícita. O PostgreSQL calcula o SLA na visão `sla_chamados`. As operações que mudam atribuição e estado de um chamado serializam as alterações na linha daquele chamado. O estoque usa atualizações condicionais para impedir saldo negativo e finalização duplicada.

O processo de migração serializa a aplicação de scripts e registra seus checksums. A fila filtra no servidor e a fila, o estoque e o cadastro de equipamentos limitam as linhas retornadas por página.

O banco guarda as referências a arquivos novos. O diretório de arquivos fica fora dos recursos públicos do Flask. O serviço verifica as permissões antes da leitura. A migração de binários antigos usa lotes e grava cada arquivo antes de registrar sua referência. Banco e diretório persistente precisam de backup conjunto.


## Execução

A imagem Docker executa o WSGI com Gunicorn. No Compose local, a chave é criada uma vez no volume de configuração para que workers e recriações usem a mesma assinatura. Em produção, a chave vem de configuração explícita e o Gunicorn fica atrás de um proxy HTTPS no host.


## Processamento em segundo plano

Alterações de estado e e-mails correspondentes são gravados na mesma transação. Um worker reserva itens da fila com`FOR UPDATE SKIP LOCKED`, entrega via SMTP fora da transação e grava o resultado em outra transação. Uma reserva abandonada expira. A entrega é pelo menos uma vez, então uma queda após o aceite pelo SMTP pode repetir uma mensagem. O identificador da mensagem é o mesmo em todas as tentativas. Conteúdos com links são apagados da fila após o envio ou descarte.

O mesmo worker verifica periodicamente resoluções sem resposta e encerra lotes tomando bloqueios nas linhas de chamados. O encerramento automático fica identificado no relatório com decisão própria, sem ser registrado como ciência do cliente.

A view de SLA soma os intervalos de espera que cruzam o ciclo atual. Uma reabertura inicia outro ciclo. Pausa, retomada e atribuição tomam bloqueio sobre o chamado. Quando há reposição vinculada, pausa e recebimento bloqueiam primeiro a reposição e depois o chamado.
