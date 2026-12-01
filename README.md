# Call2Help

O Call2Help é um portal de atendimento de TI, manutenção de equipamentos e serviços de campo. O projeto acompanha o chamado desde a abertura até a confirmação do cliente e reúne, no mesmo lugar, a fila da equipe técnica, o estoque de peças e os indicadores de atendimento.

[**Abrir demonstração pública**](https://call2help-lucasnascente.onrender.com) · [Arquitetura](ARQUITETURA.md) · [Como rodar](#como-rodar)

A demonstração usa dados fictícios e roda no Render Free com PostgreSQL no Neon. A primeira visita pode levar mais tempo após um período de inatividade. O deploy público roda o serviço web. O worker faz parte do projeto e roda na instalação com Docker Compose.

## O que o sistema faz

| Perfil | Ações |
| --- | --- |
| **Cliente** | Abre chamados, acompanha prazos, conversa com o técnico e compartilha o atendimento com colegas da mesma empresa. Confirma a resolução ou reabre o chamado com um motivo. |
| **Gestor** | Filtra a fila por prioridade, categoria e situação, acompanha o SLA, atribui ou escalona chamados e consulta métricas com exportação CSV. |
| **Técnico** | Acompanha os chamados atribuídos, agenda visitas, registra equipamentos e movimentações de peças e entrega o relatório de resolução. |
| **Logística** | Cadastra peças, solicita e recebe reposições e acompanha o saldo do estoque. |
| **Administração** | Cadastra empresas e equipe, aprova solicitações de acesso, desativa contas e gera links de primeiro acesso e recuperação de senha. |

### Fluxo de atendimento

1. O cliente informa o problema, o local e o impacto. O sistema calcula a prioridade e o prazo de SLA.
2. O gestor vê quem abriu o chamado e quem é o técnico responsável. As sugestões de atribuição consideram categoria e nível técnico.
3. Durante o atendimento, a conversa mantém o histórico, aceita fotos com prévia e PDFs para download. O técnico pode registrar visitas e movimentações de peças.
4. O chamado pode aguardar uma resposta ou uma peça. A espera pausa a contagem do SLA. Uma resposta do cliente ou o recebimento de uma reposição vinculada pode retomar o atendimento.
5. O técnico registra diagnóstico, serviço realizado e conclusão. O sistema gera o relatório em PDF. O cliente que abriu o chamado confirma o encerramento ou pede a reabertura. Com o worker ativo, resoluções sem resposta podem ser encerradas automaticamente após o prazo configurado.

A caixa de mensagens exibe avisos conforme o perfil. Abrir um aviso marca aquele item como lido. A opção **Marcar tudo como lido** também está disponível.

### SLA e indicadores

| Impacto | A atividade continua | A atividade parou |
| --- | --- | --- |
| Uma pessoa | Baixa, 48 h | Média, 24 h |
| Uma equipe | Média, 24 h | Alta, 12 h |
| Toda a filial ou loja | Alta, 12 h | Extrema, 4 h |

O SLA usa horas corridas e desconta as pausas do ciclo atual. Uma reabertura inicia outro ciclo. Uma pausa preserva a indicação de que o prazo já estava vencido. Chamados antigos sem dados de impacto mostram **Sem dados**.

Os indicadores usam o período de abertura no horário de São Paulo e podem ser exportados em CSV. O percentual de SLA considera resoluções com prazo conhecido. O tempo médio usa o último ciclo de chamados resolvidos ou encerrados. A taxa de reabertura considera os chamados com pelo menos uma resolução.

## Como rodar

### Docker Compose

Com Docker e Compose instalados, execute na raiz do repositório:

```sh
docker compose up --build
```

O Compose sobe PostgreSQL, aplica as migrações e inicia o Flask com Gunicorn e o worker. Abra [localhost:5000](http://localhost:5000). Em outro terminal, crie a primeira conta administrativa:

```sh
docker compose exec app python -m flask --app app acesso criar-admin
```

Cadastre uma empresa pelo painel administrativo. Na tela de login, solicite uma conta de cliente. Aprove o pedido e use **Primeiro acesso pós-aprovação** para definir a senha. O cadastro da equipe fica no painel administrativo.

Os volumes `dados`, `arquivos` e `config` preservam o banco, as mídias e a chave local usada pelas sessões entre recriações dos contêineres.

### Python e PostgreSQL

Prepare um banco vazio e use Python 3.12. Os comandos abaixo usam PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -c "import secrets; print(secrets.token_hex(32))"
```

Crie um arquivo `.env` na raiz com os valores da sua instalação:

```dotenv
PGHOST=localhost
PGPORT=5432
PGDATABASE=call2help
PGUSER=postgres
PGPASSWORD='SUA_SENHA_DO_POSTGRES'
SECRET_KEY='COLE_A_CHAVE_GERADA'
```

Também é possível fornecer `DATABASE_URL` no lugar das variáveis `PG*`. Em desenvolvimento sem chave configurada, a chave temporária é recriada a cada inicialização, o que invalida sessões e convites anteriores.

```powershell
python migrar.py
python -m flask --app app acesso criar-admin
python -m flask --app app run
```

Execute `python -m tarefas` em um segundo terminal com o mesmo ambiente para rodar o worker.

### Dados de demonstração

Crie um banco separado chamado `call2help_demo` e aponte `DATABASE_URL` para ele no ambiente do terminal. Use a senha do seu PostgreSQL na URL:

```powershell
$env:DATABASE_URL = 'postgresql://usuario:senha@localhost:5432/call2help_demo'
python migrar.py
python popular_demo.py
python -m flask --app app run
```

Escolha uma senha de pelo menos 12 caracteres quando o script pedir ou defina `CALL2HELP_DEMO_SENHA` no ambiente. O script cria empresas, equipamentos, chamados, relatórios, uma visita e movimentações de estoque. Uma segunda execução preserva os dados existentes.

| Perfil | Contas locais criadas pela carga |
| --- | --- |
| Cliente | `cliente.aurora@example.test` e `cliente.horizonte@example.test` |
| Gestor | `gestor@example.test` |
| Técnico | `tecnico@example.test` e `tecnico.redes@example.test` |
| Logística | `logistica@example.test` |

## Operação

### Migrações e arquivos

Execute `python migrar.py` antes de iniciar uma nova versão. O comando registra cada script e valida o checksum das migrações já aplicadas. Para um banco antigo instalado manualmente, faça backup e confirme qual foi o último script executado antes de usar `python migrar.py --adotar-ate NOME_DO_SCRIPT.sql`.

As mídias novas ficam em `CALL2HELP_ARQUIVOS` ou, no ambiente local, em `instance/arquivos`. As rotas também leem arquivos antigos guardados no banco. Para migrá-los para um diretório persistente, faça backup e use `python -m flask --app app migrar-arquivos`. Em uma instalação com múltiplos processos, todos devem acessar o mesmo diretório. O backup deve incluir PostgreSQL e mídias.

O disco do Render Free é temporário. Em uma instalação que precisa preservar novos uploads entre reinícios e deploys, configure armazenamento persistente.

### HTTPS e variáveis de produção

Defina `CALL2HELP_PRODUCAO=1`, `SECRET_KEY` com uma chave forte e estável e `CALL2HELP_HOSTS` com os domínios permitidos. Use HTTPS. Se o proxy terminar o TLS, configure `CALL2HELP_PROXY_HTTPS=1` e faça o proxy preservar o cabeçalho `Host` e sobrescrever `X-Forwarded-Proto` com o protocolo do acesso.

O Compose expõe o Gunicorn em `127.0.0.1:5000`. Para um banco novo no Compose, configure a senha com `CALL2HELP_POSTGRES_PASSWORD`. Em um volume existente, a senha da conta no PostgreSQL também precisa ser atualizada ao trocar essa configuração.

### Worker e e-mails

O worker entrega as mensagens enfileiradas, com até cinco tentativas para falhas temporárias, e verifica os chamados resolvidos sem resposta. O encerramento automático usa **7 dias corridos** por padrão. Ajuste o prazo com `CALL2HELP_ENCERRAR_APOS_DIAS`.

Para ativar o envio por SMTP, configure:

```dotenv
CALL2HELP_URL_PUBLICA=https://portal.seudominio.com
CALL2HELP_EMAIL_DE=suporte@seudominio.com
CALL2HELP_SMTP_HOST=smtp.seuprovedor.com
CALL2HELP_SMTP_PORT=587
CALL2HELP_SMTP_MODO=starttls
CALL2HELP_SMTP_USUARIO=usuario
CALL2HELP_SMTP_SENHA='SUA_SENHA_SMTP'
```

O fluxo manual de primeiro acesso e recuperação continua disponível quando o SMTP está desativado. O encerramento automático depende do worker e funciona sem SMTP.

## Testes

Use um PostgreSQL descartável e um usuário com permissão para criar esquemas. A suíte aplica as migrações em esquemas isolados e testa autenticação, permissões, SLA, encerramento, notificações, anexos e estoque:

```powershell
python -m pip install -r requirements-dev.txt
$env:CALL2HELP_TEST_DSN = 'postgresql://usuario:senha@localhost:5432/call2help_test'
python -m pytest -q
```

O [GitHub Actions](https://github.com/LucasNascente/Call2Help/actions) executa a suíte com PostgreSQL e verifica a inicialização do portal e do worker com Docker Compose.

## Tecnologias e estrutura

Python 3.12, Flask, Jinja, PostgreSQL, psycopg, HTML, CSS e JavaScript. O projeto usa ReportLab para PDFs, Pillow para imagens, Gunicorn no contêiner e pytest nos testes.

| Área | Arquivos principais |
| --- | --- |
| Inicialização, segurança e autenticação | [app.py](app.py), [seguranca.py](seguranca.py), [autenticacao.py](autenticacao.py), [banco.py](banco.py) |
| Chamados, conversa e relatórios | [chamados.py](chamados.py), [atendimento.py](atendimento.py), [conversa.py](conversa.py), [relatorios_pdf.py](relatorios_pdf.py) |
| Equipamentos, visitas e estoque | [campo.py](campo.py), [logistica.py](logistica.py), [estoque.py](estoque.py) |
| Notificações e tarefas | [notificacoes.py](notificacoes.py), [email_fila.py](email_fila.py), [tarefas.py](tarefas.py) |
| Migrações e testes | [migrar.py](migrar.py), [sql](sql), [tests](tests) |
| Interface e arquivos | [templates](templates), [static](static), [arquivos.py](arquivos.py), [fotos.py](fotos.py) |

A [documentação de arquitetura](ARQUITETURA.md) detalha a organização da aplicação, as regras de acesso, as transações de atendimento e o processamento em segundo plano.
