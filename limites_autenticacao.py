from hashlib import sha256
from hmac import new as hmac_new
from secrets import token_urlsafe

import psycopg
from flask import current_app, render_template, request
from werkzeug.security import check_password_hash, generate_password_hash


LIMITE_CONTA = 5
LIMITE_ENDERECO = 40
JANELA_MINUTOS = 15
AVISO_LIMITE = "Muitas tentativas. Aguarde alguns minutos antes de tentar novamente."
HASH_RESERVA = generate_password_hash(token_urlsafe(32))


# Mantém as contagens de primeiro acesso já gravadas antes da separação das rotas.
ESCOPO_POR_ROTA = {"solicitacoes.identificar_pedido": "acesso.identificar_pedido"}


def resposta_limite(template, segundos, **contexto):
    return render_template(template, erro=AVISO_LIMITE, **contexto), 429, {
        "Retry-After": str(segundos),
        "Cache-Control": "no-store",
    }


def conferir_credencial(hash_salvo, senha):
    corresponde = check_password_hash(hash_salvo or HASH_RESERVA, senha)
    return bool(hash_salvo) and corresponde


def chave_limite(tipo, valor):
    segredo = current_app.secret_key
    if isinstance(segredo, str):
        segredo = segredo.encode("utf-8")
    escopo = ESCOPO_POR_ROTA.get(request.endpoint, request.endpoint)
    identificador = f"autenticacao:{escopo}:{tipo}:{valor}".encode("utf-8")
    return hmac_new(segredo, identificador, sha256).hexdigest()


# A reserva atômica evita que requisições concorrentes passem juntas do limite.
def reservar_tentativa(email):
    endereco = request.remote_addr or "indefinido"
    with psycopg.connect() as db:
        for tipo, valor, limite in (
            ("endereco", endereco, LIMITE_ENDERECO),
            ("conta", email, LIMITE_CONTA),
        ):
            quantidade, segundos = db.execute(
                """
                INSERT INTO tentativas_autenticacao (chave, quantidade, vence_em)
                VALUES (%s, 1, CURRENT_TIMESTAMP + %s * interval '1 minute')
                ON CONFLICT (chave) DO UPDATE SET
                    quantidade = CASE WHEN tentativas_autenticacao.vence_em <= CURRENT_TIMESTAMP THEN 1
                                      ELSE LEAST(tentativas_autenticacao.quantidade + 1, %s) END,
                    vence_em = CASE WHEN tentativas_autenticacao.vence_em <= CURRENT_TIMESTAMP THEN excluded.vence_em
                                    ELSE tentativas_autenticacao.vence_em END
                RETURNING quantidade, ceil(extract(epoch FROM vence_em - CURRENT_TIMESTAMP))::integer
                """, (chave_limite(tipo, valor), JANELA_MINUTOS, limite + 1),
            ).fetchone()
            if quantidade > limite:
                return max(1, segundos)

        # Aproveita as requisições permitidas para limpar chaves expiradas em pequenos lotes.
        db.execute(
            """
            DELETE FROM tentativas_autenticacao WHERE chave IN (
                SELECT chave FROM tentativas_autenticacao WHERE vence_em <= CURRENT_TIMESTAMP
                ORDER BY vence_em LIMIT 25 FOR UPDATE SKIP LOCKED
            )
            """
        )
    return None


def limpar_tentativas_da_conta(email):
    with psycopg.connect() as db:
        db.execute("DELETE FROM tentativas_autenticacao WHERE chave=%s", (chave_limite("conta", email),))
