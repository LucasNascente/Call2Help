from unicodedata import category

REGRA_SENHA = "Use de 8 a 128 caracteres, com minúscula, maiúscula, número e símbolo."


def senha_valida(valor):
    return (
        8 <= len(valor) <= 128
        and any(c.islower() for c in valor)
        and any(c.isupper() for c in valor)
        and any(c.isdecimal() for c in valor)
        and any(category(c)[0] in {"P", "S"} for c in valor)
    )
