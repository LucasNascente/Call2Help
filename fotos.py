from io import BytesIO

from flask import abort, send_file
from PIL import Image, ImageOps

from arquivos import fonte


def preparar_foto(arquivo, *, tamanho=512):
    if not arquivo or not arquivo.filename:
        raise ValueError("Selecione uma foto.")
    dados = arquivo.stream.read(3 * 1024 * 1024 + 1)
    if len(dados) > 3 * 1024 * 1024:
        raise ValueError("A foto deve ter até 3 MB.")
    try:
        with Image.open(BytesIO(dados), formats=("JPEG", "PNG", "WEBP")) as imagem:
            if imagem.width * imagem.height > 16_000_000:
                raise ValueError("Escolha uma imagem de até 16 megapixels.")
            imagem.thumbnail((tamanho, tamanho))
            imagem = ImageOps.exif_transpose(imagem).convert("RGB")
            imagem.info.clear()
            saida = BytesIO()
            imagem.save(saida, "JPEG", quality=85)
            return saida.getvalue()
    except (OSError, Image.DecompressionBombError) as erro:
        raise ValueError("Escolha uma foto válida em JPG, PNG ou WebP.") from erro


def resposta_foto(linha):
    if not linha:
        abort(404)
    resposta = send_file(fonte(linha[1], linha[0]), mimetype="image/jpeg", conditional=False)
    resposta.cache_control.no_store = True
    return resposta
