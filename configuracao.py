from os import link
from pathlib import Path
from secrets import token_hex
from tempfile import NamedTemporaryFile


def chave_local(arquivo):
    if not arquivo:
        return token_hex(32)
    caminho = Path(arquivo)
    caminho.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not caminho.exists():
        with NamedTemporaryFile(dir=caminho.parent, mode="w", encoding="utf-8", delete=False) as temporario:
            origem = Path(temporario.name)
            try:
                temporario.write(token_hex(32))
                temporario.close()
                link(origem, caminho)
            except FileExistsError:
                pass
            finally:
                temporario.close()
                origem.unlink(missing_ok=True)

    chave = caminho.read_text(encoding="utf-8").strip()
    if not chave:
        raise RuntimeError("O arquivo de chave de desenvolvimento está vazio.")
    return chave
