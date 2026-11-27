# Call2Help

Projeto de portfólio para atendimento de chamados de TI, manutenção de equipamentos e serviços de campo. A aplicação usa Python, Flask e Jinja para as páginas e Psycopg para acessar o PostgreSQL.

## O que funciona hoje

- Abrir chamados da empresa do cliente com título, descrição, local de atendimento obrigatório e informações de impacto.
- Listar chamados e consultar seus detalhes, incluindo a prioridade sugerida.
- Consultar a fila de chamados abertos por prioridade e tempo de espera. Dentro da mesma prioridade, os chamados mais antigos aparecem primeiro.
- Solicitar acesso informando nome, e-mail e empresa. O pedido fica pendente, com um pedido pendente por e-mail.
- Criar a primeira conta de administrador pelo terminal do Flask.

| Quem foi afetado | A atividade continua | A atividade parou |
| --- | --- | --- |
| Uma pessoa | Baixa (48 h) | Média (24 h) |
| Uma equipe | Média (24 h) | Alta (12 h) |
| Toda a filial ou loja | Alta (12 h) | Extrema (4 h) |

O SLA de resolução usa horas corridas. O prazo conta da abertura ou da reabertura mais recente e a resolução do técnico encerra a contagem.

Os chamados cadastrados antes das perguntas de impacto aparecem como **Sem dados** na fila e ficam depois dos chamados com prioridade calculada.

O projeto está em desenvolvimento local. O menu reúne as telas disponíveis para teste. Login, permissões por perfil, aprovação das solicitações e atribuição de chamados ainda serão implementados.

## Como rodar no Windows

Você precisa de Python 3.12, PostgreSQL e pgAdmin. Abra o PowerShell na pasta do projeto e execute:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### 1. Preparar o banco

No pgAdmin, crie um banco chamado `call2help`. No **Query Tool** desse banco, execute o conteúdo de cada arquivo abaixo, uma vez e na ordem indicada:

1. `sql/schema.sql`
2. `sql/002_impacto_chamados.sql`
3. `sql/003_solicitacoes_acesso.sql`
4. Execute os demais scripts da pasta `sql/` em ordem numérica, a partir de `004_usuarios.sql`.

Se estiver retomando o projeto em um banco já configurado, execute apenas os scripts que ainda faltam.

Para testar o formulário de acesso, cadastre empresas de exemplo no Query Tool:

```sql
INSERT INTO empresas (nome)
VALUES ('Smart Fit'), ('Bio Mundo')
ON CONFLICT (nome) DO NOTHING;
```

### 2. Configurar a conexão

Na pasta do `app.py`, crie um arquivo `.env` com os dados do seu PostgreSQL:

```dotenv
PGHOST=localhost
PGPORT=5432
PGDATABASE=call2help
PGUSER=postgres
PGPASSWORD='SUA_SENHA_DO_POSTGRES_AQUI'
```

Use em `PGDATABASE` o nome real do banco. Se ele já foi criado como `call2hellp`, por exemplo, mantenha esse nome. O `.env` é ignorado pelo Git. As credenciais e os registros do banco ficam no ambiente local.

Ao publicar atrás de HTTPS, use `CALL2HELP_PRODUCAO=1` no ambiente do servidor para que o cookie de sessão seja enviado somente por HTTPS. Deixe essa variável desativada no ambiente local HTTP. Os formulários usam tokens CSRF e a sessão autenticada dura até 8 horas.

### 3. Criar a primeira conta de administrador

Com o ambiente virtual ativado e o PostgreSQL rodando, execute:

```powershell
python -m flask --app app acesso criar-admin
```

Informe nome, e-mail e uma senha única de 8 a 128 caracteres, com minúscula, maiúscula, número e símbolo. O terminal pede a confirmação e oculta a senha enquanto você digita. O PostgreSQL armazena o hash da senha. A conta criada será usada na futura tela de login.

### 4. Iniciar o Flask

```powershell
python -m flask --app app run
```

Abra o [Call2Help](http://127.0.0.1:5000) no navegador. Para parar o servidor, pressione **Ctrl + C** no terminal.

## Estrutura do projeto

| Caminho | Conteúdo |
| --- | --- |
| `app.py` | Configuração do Flask e registro dos Blueprints |
| `chamados.py` | Rotas de chamados, atribuição, conversa e resolução |
| `acesso.py` | Login, saída e criação de contas internas |
| `solicitacoes.py` | Solicitação, aprovação e ativação de contas de clientes |
| `templates/` | Páginas HTML renderizadas pelo Jinja |
| `static/css/` | Estilos do portal divididos por área |
| `sql/` | Scripts para montar e atualizar o banco PostgreSQL |
| `requirements.txt` | Dependências Python do projeto |