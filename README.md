# Call2Help

Projeto de portfólio para atendimento de chamados de TI, manutenção de equipamentos e serviços de campo. A versão atual exibe uma página inicial em Flask.

## Como rodar no Windows

Com o Python 3.12 instalado, abra o PowerShell na pasta do projeto e execute:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m flask --app app run
```

Abra [http://127.0.0.1:5000](http://127.0.0.1:5000) no navegador.