from hmac import compare_digest
from io import BytesIO
import re
from secrets import token_urlsafe

import psycopg
from flask import Blueprint, Response, abort, flash, redirect, render_template, request, session, url_for
from PIL import Image, ImageOps
from psycopg.rows import dict_row
from werkzeug.security import check_password_hash, generate_password_hash

from senhas import REGRA_SENHA, senha_valida


perfil = Blueprint("perfil", __name__)
CHAVES = {"administrador": "admin_id", "gestor": "gestor_id", "tecnico": "tecnico_id", "cliente": "cliente_id"}


def identidade():
    for papel, chave in CHAVES.items():
        if session.get(chave) is not None:
            return session[chave], papel
    return None, None


@perfil.before_app_request
def abrir_perfil_autenticado():
    # Os atalhos existentes para início e login também abrem o perfil real.
    if request.method == "GET" and request.endpoint in {"inicio", "acesso.login"}:
        if not request.args.get("visual") and identidade()[0] is not None:
            return redirect(url_for("perfil.conta"))


def preparar_foto():
    arquivo = request.files.get("foto")
    if not arquivo or not arquivo.filename:
        raise ValueError("Selecione uma foto.")
    dados = arquivo.stream.read(3 * 1024 * 1024 + 1)
    if len(dados) > 3 * 1024 * 1024:
        raise ValueError("A foto deve ter até 3 MB.")
    try:
        with Image.open(BytesIO(dados), formats=("JPEG", "PNG", "WEBP")) as imagem:
            if imagem.width * imagem.height > 16_000_000:
                raise ValueError("Escolha uma imagem de até 16 megapixels.")
            imagem.thumbnail((512, 512))
            imagem = ImageOps.exif_transpose(imagem).convert("RGB")
            imagem.info.clear()
            saida = BytesIO()
            imagem.save(saida, "JPEG", quality=85)
            return saida.getvalue()
    except (OSError, Image.DecompressionBombError) as erro:
        raise ValueError("Escolha uma foto válida em JPG, PNG ou WebP.") from erro


@perfil.get("/perfil/foto")
def foto():
    usuario_id, papel = identidade()
    if usuario_id is None:
        abort(403)
    with psycopg.connect() as conexao:
        linha = conexao.execute(
            "SELECT foto_perfil FROM usuarios WHERE id = %s AND perfil = %s", (usuario_id, papel)
        ).fetchone()
    if not linha or not linha[0]:
        abort(404)
    resposta = Response(bytes(linha[0]), mimetype="image/jpeg")
    resposta.cache_control.no_store = True
    return resposta


def atualizar(conexao, conta, acao):
    usuario_id = conta["id"]
    if acao == "dados":
        nome = request.form.get("nome", "").strip()
        telefone = request.form.get("telefone", "").strip()
        if not 1 <= len(nome) <= 120:
            raise ValueError("Informe um nome com até 120 caracteres.")
        if telefone and (len(telefone) > 30 or not re.fullmatch(r"[+()0-9 .-]+", telefone)
                         or not 8 <= len(re.sub(r"\D", "", telefone)) <= 15):
            raise ValueError("Informe um telefone com DDD, de 8 a 15 dígitos.")
        conexao.execute("UPDATE usuarios SET nome=%s, telefone=%s WHERE id=%s", (nome, telefone or None, usuario_id))
    elif acao == "foto":
        conexao.execute("UPDATE usuarios SET foto_perfil=%s WHERE id=%s", (preparar_foto(), usuario_id))
    elif acao in ("email", "senha"):
        if not check_password_hash(conta["senha_hash"], request.form.get("atual", "")):
            raise ValueError("A senha atual está incorreta.")
        if acao == "email":
            email = request.form.get("email", "").strip().lower()
            if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                raise ValueError("Informe um e-mail válido.")
            conexao.execute("UPDATE usuarios SET email=%s WHERE id=%s", (email, usuario_id))
        else:
            nova = request.form.get("nova", "")
            if not senha_valida(nova):
                raise ValueError(REGRA_SENHA)
            if nova != request.form.get("confirmacao"):
                raise ValueError("As senhas precisam ser iguais.")
            conexao.execute("UPDATE usuarios SET senha_hash=%s WHERE id=%s", (generate_password_hash(nova), usuario_id))
    else:
        abort(400)


@perfil.route("/perfil", methods=["GET", "POST"])
def conta():
    usuario_id, papel = identidade()
    if usuario_id is None:
        return redirect(url_for("acesso.login"), code=303)
    if "token_perfil" not in session:
        session["token_perfil"] = token_urlsafe(32)
    consulta = """
        SELECT u.id, u.nome, u.email, u.telefone, u.perfil, un.nome AS unidade,
               u.foto_perfil IS NOT NULL AS tem_foto, u.senha_hash
        FROM usuarios u LEFT JOIN unidades un ON un.id = u.unidade_id
        WHERE u.id = %s AND u.perfil = %s
    """
    if request.method == "POST":
        request.max_content_length = 3 * 1024 * 1024 + 65536
        if not compare_digest(session["token_perfil"].encode(), request.form.get("token", "").encode()):
            abort(403)
        consulta += " FOR UPDATE OF u"
    erro = ""
    acao = request.form.get("acao", "")
    with psycopg.connect(row_factory=dict_row) as conexao:
        usuario = conexao.execute(consulta, (usuario_id, papel)).fetchone()
        if not usuario:
            session.clear()
            return redirect(url_for("acesso.login"), code=303)
        if request.method == "POST":
            try:
                with conexao.transaction():
                    atualizar(conexao, usuario, acao)
            except ValueError as exc:
                erro = str(exc)
            except psycopg.errors.UniqueViolation:
                erro = "Este e-mail já está em uso."
            else:
                flash("Perfil atualizado.")
                return redirect(url_for("perfil.conta"), code=303)
    return render_template("minha_conta.html", usuario=usuario, erro=erro, acao=acao)
