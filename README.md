# Call2Help

Portal de portfólio para atendimento de TI, manutenção de equipamentos e serviços de campo. Usa Flask, Jinja e PostgreSQL. Clientes abrem e acompanham chamados. Gestores organizam a fila, atribuem e escalonam atendimentos. Técnicos registram visitas, peças e resoluções. Logística controla reposições e estoque. A administração gerencia empresas, contas e solicitações de acesso.

## Rodar com Docker Compose

```sh
docker compose up --build
```

O Compose sobe o PostgreSQL, aguarda o banco ficar pronto, aplica as migrações pendentes e abre o portal em [localhost:5000](http://localhost:5000). Use outro terminal para criar a primeira conta e cadastrar uma empresa pelo painel administrativo.

```sh
docker compose exec app python -m flask --app app acesso criar-admin
```

Depois, solicite uma conta de cliente na tela de entrada. Aprove a solicitação no painel administrativo e use **Primeiro acesso pós-aprovação** para definir a senha definitiva. O cadastro de gestor, técnico e logística está em **Equipe**.

O Compose serve a aplicação com Gunicorn. Os volumes `dados` e `arquivos` guardam, respectivamente, o banco e as mídias entre reinicializações. No modo local do Compose, o volume `config` guarda a chave gerada na primeira execução. Assim, os processos do Gunicorn compartilham a chave e reiniciar ou recriar o contêiner preserva sessões e convites.

## Rodar com Python e PostgreSQL

Crie um banco vazio no PostgreSQL. No Windows, abra o PowerShell na pasta do projeto.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Crie o arquivo `.env`. Gere a sua chave com `python -c "import secrets; print(secrets.token_hex(32))"`.

```dotenv
PGHOST=localhost
PGPORT=5432
PGDATABASE=call2help
PGUSER=postgres
PGPASSWORD='SUA_SENHA_DO_POSTGRES'
SECRET_KEY='COLE_A_CHAVE_GERADA'
```

Você também pode usar `DATABASE_URL` no lugar das variáveis de conexão. Se a chave ficar em branco no ambiente local, o Flask gera uma a cada inicialização e as sessões e convites anteriores perdem a validade. Em produção, habilite `CALL2HELP_PRODUCAO=1`, use HTTPS e mantenha uma chave forte e estável em todos os processos.

```powershell
python migrar.py
python -m flask --app app acesso criar-admin
python -m flask --app app run
```

### Banco que já foi instalado manualmente

Faça backup e confirme, pelos registros da instalação, qual foi o último script executado. Informe o nome desse script na primeira execução. O exemplo abaixo assume que o banco já recebeu todos os scripts até o 023.

```powershell
python migrar.py --adotar-ate 023_recuperacao_de_senha.sql
```

As próximas atualizações usam somente `python migrar.py`. O histórico registra o conteúdo de cada script aplicado. Alterações futuras de esquema devem entrar em um novo arquivo numerado.

### Fotos e anexos existentes

Novos arquivos ficam no disco, e as rotas também leem dados antigos do banco. Para mover os arquivos existentes, defina `CALL2HELP_ARQUIVOS` para um diretório persistente e execute:

```powershell
python -m flask --app app migrar-arquivos
```

No ambiente local, o diretório padrão é `instance/arquivos`. Em instalações com mais de um processo ou servidor, todos precisam acessar o mesmo diretório. Inclua o banco e esse diretório no backup. Faça a migração em janela de manutenção e só retome o serviço depois de conferir a leitura dos arquivos. Se uma gravação no banco falhar depois do arquivo ser salvo, pode sobrar um arquivo sem referência.

## Hospedar com HTTPS

Para um host com Docker, configure `CALL2HELP_PRODUCAO=1`, uma `SECRET_KEY` forte e estável, `CALL2HELP_HOSTS` com o domínio público e `CALL2HELP_POSTGRES_PASSWORD` para um banco novo. Em um volume de banco existente, trocar a variável requer atualizar também a senha da conta no PostgreSQL.

O Compose publica o Gunicorn em `127.0.0.1:5000`. Configure um proxy HTTPS no host para encaminhar para essa porta e preservar o cabeçalho `Host` público. Se o proxy terminar o TLS, configure `CALL2HELP_PROXY_HTTPS=1` e faça o proxy sobrescrever `X-Forwarded-Proto` com o protocolo usado pelo navegador. O cookie de sessão exige HTTPS no modo de produção.

## Testes

```powershell
python -m pip install -r requirements-dev.txt
$env:CALL2HELP_TEST_DSN = 'postgresql://usuario:senha@localhost:5432/call2help_test'
python -m pytest -q
```

Use um banco descartável e um usuário com permissão para criar esquemas. A suíte cria esquemas isolados, executa as migrações e testa as rotas com dados fictícios. Cobre a matriz de SLA, escalonamento, resolução e reabertura, movimentações de estoque, sessões, permissões e desativação de contas.

## E-mails e worker

O Compose inicia o serviço `worker` junto com o portal. Com Python e PostgreSQL locais, abra um segundo terminal no mesmo ambiente e execute `python -m tarefas`. O worker trata e-mails e verifica a cada minuto se há chamados que podem ser encerrados. O prazo é de **7 dias corridos** desde a última resolução e pode ser configurado em `CALL2HELP_ENCERRAR_APOS_DIAS` antes de iniciar o worker.

Para habilitar e-mail, configure no `.env`:

```dotenv
CALL2HELP_URL_PUBLICA=https://portal.seudominio.com
CALL2HELP_EMAIL_DE=suporte@seudominio.com
CALL2HELP_SMTP_HOST=smtp.seuprovedor.com
CALL2HELP_SMTP_PORT=587
CALL2HELP_SMTP_MODO=starttls
CALL2HELP_SMTP_USUARIO=usuario
CALL2HELP_SMTP_SENHA=senha
```

O sistema enfileira aprovação e convites, recuperação de senha, respostas do técnico e mudanças no andamento do chamado. O worker oferece até cinco tentativas, com intervalos crescentes, para falhas temporárias. Convites e links vencidos são descartados. Em ambiente sem SMTP, os fluxos manuais de convite e recuperação continuam disponíveis. O encerramento automático funciona mesmo sem SMTP.

## Espera, categorias e indicadores

Técnicos responsáveis e gestores podem pausar um chamado em atendimento e devem registrar o motivo. Em **Aguardando peça**, o vínculo a uma reposição é opcional. Ao receber uma reposição vinculada, o estoque retoma o chamado. Em **Aguardando cliente**, uma resposta na conversa retoma o atendimento. Também é possível retomar manualmente. A pausa desconta o tempo de espera, e o prazo já vencido continua vencido.

As categorias são Hardware, Rede, Software, Impressora e Outros. Chamados anteriores à classificação ficam em Outros. A administração pode informar quais categorias cada técnico atende. Elas orientam a sugestão de atribuição, respeitando o nível exigido do técnico.

No painel do gestor, abra **Métricas**. Os indicadores e o CSV usam o mesmo período de abertura dos chamados, no horário de São Paulo. O SLA considera as resoluções com prazo conhecido. O tempo médio usa o último ciclo de chamados resolvidos ou encerrados, com pausas descontadas. A taxa de reabertura conta chamados reabertos pelo menos uma vez entre os que têm pelo menos uma resolução.

## SLA

| Quem foi afetado | A atividade continua | A atividade parou |
| --- | --- | --- |
| Uma pessoa | Baixa (48 h) | Média (24 h) |
| Uma equipe | Média (24 h) | Alta (12 h) |
| Toda a filial ou loja | Alta (12 h) | Extrema (4 h) |

O prazo usa horas corridas desde a abertura ou a última reabertura. A resolução encerra a contagem. Chamados anteriores à coleta de impacto aparecem como **Sem dados**.

## Estrutura

| Área | Arquivos |
| --- | --- |
| Aplicação, autenticação e acesso ao banco | `app.py`, `autenticacao.py`, `seguranca.py`, `banco.py` |
| Rotas de chamados e transições do atendimento | `chamados.py`, `atendimento.py` |
| Equipamentos, visitas e estoque | `campo.py`, `logistica.py` |
| Fotos e anexos | `arquivos.py`, `fotos.py`, `conversa.py` |
| Esquema e integração | `migrar.py`, `sql/`, `tests/` |

A [arquitetura](ARQUITETURA.md) descreve as fronteiras e transações da aplicação.
