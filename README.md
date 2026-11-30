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

O Compose serve para desenvolvimento local. Os volumes `dados` e `arquivos` guardam, respectivamente, o banco e as mídias entre reinicializações.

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

## Testes

```powershell
python -m pip install -r requirements-dev.txt
$env:CALL2HELP_TEST_DSN = 'postgresql://usuario:senha@localhost:5432/call2help_test'
python -m pytest -q
```

Use um banco descartável e um usuário com permissão para criar esquemas. A suíte cria esquemas isolados, executa as migrações e testa as rotas com dados fictícios. Cobre a matriz de SLA, escalonamento, resolução e reabertura, movimentações de estoque, sessões, permissões e desativação de contas.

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
