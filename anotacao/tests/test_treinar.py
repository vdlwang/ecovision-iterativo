"""Testes do treinar.py, sem treinar (as conferências antes do Ultralytics)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import treinar  # noqa: E402
from test_revisar import montar  # noqa: E402


def test_conferir_listas(tmp_path):
    (tmp_path / "treino.txt").write_text("./images/a.jpg\n\n./images/b.jpg\n")
    with pytest.raises(ValueError, match="teste.txt vazio"):
        treinar.conferir_listas(tmp_path)
    (tmp_path / "teste.txt").write_text("./images/t.jpg\n")
    assert treinar.conferir_listas(tmp_path) == {"treino": 2, "teste": 1}
    (tmp_path / "treino.txt").write_text("")
    with pytest.raises(ValueError, match="treino.txt vazio"):
        treinar.conferir_listas(tmp_path)


def test_diferencas_classes():
    base = {0: "Garrafa", 1: "Lata"}
    assert treinar.diferencas_classes({0: "Garrafa", 1: "Lata"}, base) is None
    assert "3 classes" in treinar.diferencas_classes({0: "a", 1: "b", 2: "c"}, base)
    assert "id 1" in treinar.diferencas_classes({0: "Garrafa", 1: "Pote"}, base)


def test_argumentos(tmp_path):
    saida = montar(tmp_path / "saida")
    peso = tmp_path / "p.pt"
    peso.write_bytes(b"x")
    args = treinar.ler_argumentos([str(peso), str(saida)])
    assert args.epocas == 100 and args.nome.startswith("p-")
    for argv in ([str(tmp_path / "nao.pt"), str(saida)], [str(peso), str(tmp_path)],
                 [str(peso), str(saida), "--lado", "100"]):
        with pytest.raises(SystemExit):
            treinar.ler_argumentos(argv)


def test_main_recusa_sem_teste_revisado(tmp_path):
    saida = montar(tmp_path / "saida")
    peso = tmp_path / "p.pt"
    peso.write_bytes(b"x")
    with pytest.raises(ValueError, match="teste.txt vazio"):
        treinar.main([str(peso), str(saida)])
    assert not (saida / "treinos").exists()
