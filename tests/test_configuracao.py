import pytest

from app import criar_app


def test_chave_local_persiste_entre_instancias(tmp_path):
    config = {"PRODUCAO": False, "SECRET_KEY": "", "ARQUIVO_CHAVE": tmp_path / "config" / "chave"}
    primeira = criar_app(config)
    segunda = criar_app(config)
    assert primeira.secret_key == segunda.secret_key == config["ARQUIVO_CHAVE"].read_text()


def test_producao_exige_chave_explicita(tmp_path):
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        criar_app({"PRODUCAO": True, "SECRET_KEY": "", "ARQUIVO_CHAVE": tmp_path / "chave"})
    assert not (tmp_path / "chave").exists()
