from functools import wraps

from flask import abort, g, redirect, request, session, url_for
from psycopg.rows import dict_row

from banco import banco


PERFIS = ("administrador", "cliente", "gestor", "tecnico", "logistica")
CONTA_ATIVA = "u.ativa AND (u.perfil <> 'cliente' OR e.arquivada_em IS NULL)"


def carregar_usuario():
    if request.endpoint == "static":
        return
    id_usuario = session.get("user_id")
    if id_usuario is None:
        return
    with banco(row_factory=dict_row) as db:
        usuario = db.execute(
            f"""SELECT u.id, u.perfil, u.nome, u.empresa_id, u.sessao_versao,
                       (u.foto_arquivo IS NOT NULL OR u.foto_perfil IS NOT NULL) AS tem_foto
                FROM usuarios u LEFT JOIN empresas e ON e.id = u.empresa_id
                WHERE u.id = %s AND {CONTA_ATIVA}""", (id_usuario,),
        ).fetchone()
    if usuario is None or usuario["sessao_versao"] != session.get("sessao_versao"):
        session.clear()
        return redirect(url_for("acesso.login"), code=303)
    g.usuario = usuario


def identidade():
    usuario = g.get("usuario")
    return (usuario["id"], usuario["perfil"]) if usuario else (None, None)


def verificar_perfil(*perfis):
    _, perfil = identidade()
    if perfil is None:
        return redirect(url_for("acesso.login"), code=303)
    if perfil not in perfis:
        abort(403)


def exige_perfil(*perfis):
    def decorar(funcao):
        @wraps(funcao)
        def protegida(*args, **kwargs):
            resposta = verificar_perfil(*perfis)
            if resposta is not None:
                return resposta
            return funcao(*args, **kwargs)
        return protegida
    return decorar
