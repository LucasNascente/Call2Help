from flask import request, url_for


ITENS_POR_PAGINA = 30


def pagina_atual(parametro="pagina"):
    return max(1, min(request.args.get(parametro, 1, type=int), 1_000_000))


def intervalo(pagina):
    return ITENS_POR_PAGINA + 1, (pagina - 1) * ITENS_POR_PAGINA


def paginar(linhas, pagina, parametro="pagina"):
    argumentos = dict(request.view_args or {})
    for chave in ("pagina", "pagina_reposicoes", "q", "prioridade", "categoria", "situacao"):
        if chave in request.args:
            argumentos[chave] = request.args[chave]
    anterior = url_for(request.endpoint, **{**argumentos, parametro: pagina - 1}) if pagina > 1 else None
    proxima = None
    if len(linhas) > ITENS_POR_PAGINA:
        proxima = url_for(request.endpoint, **{**argumentos, parametro: pagina + 1})
    return linhas[:ITENS_POR_PAGINA], {"anterior": anterior, "proxima": proxima, "pagina": pagina}
