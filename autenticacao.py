from functools import wraps
from hashlib import sha256
from secrets import token_urlsafe

from flask import abort, current_app, g, redirect, request, session, url_for
from psycopg.rows import dict_row

from banco import banco


PERFIS = ("administrador", "cliente", "gestor", "tecnico", "logistica")
CONTA_ATIVA = "u.ativa AND (u.perfil <> 'cliente' OR e.arquivada_em IS NULL)"


def abrir_sessao(usuario):
    token = token_urlsafe(32)
    digest = sha256(token.encode()).digest()
    with banco() as db:
        criada = db.execute(
            """INSERT INTO sessoes (token_hash, usuario_id, versao, expira_em)
               SELECT %s, u.id, u.sessao_versao, CURRENT_TIMESTAMP + %s
               FROM usuarios u LEFT JOIN empresas e ON e.id=u.empresa_id
               WHERE u.id=%s AND u.sessao_versao=%s AND """ + CONTA_ATIVA + " RETURNING usuario_id",
            (digest, current_app.permanent_session_lifetime, usuario["id"], usuario["sessao_versao"]),
        ).fetchone()
        if not criada:
            return False
        if "sessao_hash" in g:
            db.execute("DELETE FROM sessoes WHERE token_hash=%s", (g.sessao_hash,))
        db.execute(
            """DELETE FROM sessoes WHERE token_hash IN (
                   SELECT token_hash FROM sessoes WHERE expira_em<=CURRENT_TIMESTAMP
                   ORDER BY expira_em LIMIT 100 FOR UPDATE SKIP LOCKED
               )"""
        )
    session.clear()
    session.permanent = True
    session["sessao_id"] = token
    return True


def encerrar_sessao():
    if "sessao_hash" in g:
        with banco() as db:
            db.execute("DELETE FROM sessoes WHERE token_hash=%s", (g.sessao_hash,))
    session.clear()


def carregar_usuario():
    if request.endpoint == "static":
        return
    token = session.get("sessao_id")
    if token is None:
        if "user_id" in session:
            session.clear()
        return
    digest = sha256(token.encode()).digest()
    with banco(row_factory=dict_row) as db:
        usuario = db.execute(
            f"""SELECT u.id, u.perfil, u.nome, u.empresa_id, u.sessao_versao,
                       (u.foto_arquivo IS NOT NULL OR u.foto_perfil IS NOT NULL) AS tem_foto
                FROM sessoes s
                JOIN usuarios u ON u.id=s.usuario_id AND u.sessao_versao=s.versao
                LEFT JOIN empresas e ON e.id=u.empresa_id
                WHERE s.token_hash=%s AND s.expira_em>CURRENT_TIMESTAMP AND {CONTA_ATIVA}""",
            (digest,),
        ).fetchone()
    if usuario is None:
        session.clear()
        if request.endpoint != "acesso.login":
            return redirect(url_for("acesso.login"), code=303)
        return
    g.usuario = usuario
    g.sessao_hash = digest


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
