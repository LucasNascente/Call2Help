# Call2Help

Projeto de portfólio para atendimento de chamados de TI, manutenção de equipamentos e serviços de campo. A versão atual permite abrir chamados, listar os registros e consultar seus detalhes. Os dados são gravados no PostgreSQL.

## Como rodar no Windows

Com o Python 3.12 instalado, abra o PowerShell na pasta do projeto e execute:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

No pgAdmin, crie um banco chamado `call2help`. Abra o **Query Tool** desse banco e execute o conteúdo de `sql/schema.sql` uma vez para criar a tabela `chamados`. Em seguida, execute `sql/002_impacto_chamados.sql` e `sql/003_solicitacoes_acesso.sql` , nessa ordem, uma vez em cada banco novo.

Na mesma pasta do `app.py`, crie um arquivo `.env` com esta configuração:

```dotenv
PGHOST=localhost
PGPORT=5432
PGDATABASE=call2help
PGUSER=postgres
PGPASSWORD='SUA_SENHA_AQUI'
```

Preencha a senha apenas no `.env` local. Se o banco já existir com outro nome, como `call2hellp`, use esse nome em `PGDATABASE`. Os chamados gravados ficam no PostgreSQL de cada máquina.

Com o PostgreSQL rodando, inicie o Flask:

```powershell
python -m flask --app app run
```

Abra [Call2Help](http://127.0.0.1:5000) no navegador.