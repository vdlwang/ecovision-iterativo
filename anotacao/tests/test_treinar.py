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
    assert args.epocas == 100 and args.nome is None
    assert treinar.ler_argumentos(["yolo11s.pt", str(saida)]).modelo == "yolo11s.pt"
    for argv in ([str(tmp_path / "nao.pt"), str(saida)], ["sam_b.pt", str(saida)],
                 ["pasta/yolo11s.pt", str(saida)], [str(peso), str(tmp_path)],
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


def test_resolver_modelo(tmp_path, monkeypatch):
    peso = tmp_path / "yolo11s.pt"
    peso.write_bytes(b"x")
    assert treinar.resolver_modelo(str(peso)) == (peso, False)
    # nome oficial já baixado: não baixa de novo
    coco = tmp_path / "coco"
    coco.mkdir()
    (coco / "yolov8s.pt").write_bytes(b"x")
    import ultralytics.utils.downloads as downloads
    monkeypatch.setattr(downloads, "attempt_download_asset",
                        lambda destino: pytest.fail("não devia baixar"))
    assert treinar.resolver_modelo("yolov8s.pt", coco) == (coco / "yolov8s.pt", True)
    with pytest.raises(ValueError, match="nem é o nome"):
        treinar.resolver_modelo("yolo_nas_s.pt", coco)


def test_fotografar_base(tmp_path):
    import json
    import zipfile
    saida = tmp_path / "saida"
    (saida / "images").mkdir(parents=True)
    (saida / "labels").mkdir()
    for nome in ("a.jpg", "b.jpg", "t.jpg"):
        (saida / "images" / nome).write_bytes(nome.encode())
    (saida / "treino.txt").write_text("./images/a.jpg\n./images/b.jpg\n")
    (saida / "teste.txt").write_text("./images/t.jpg\n")
    (saida / "labels" / "a.txt").write_text("0 0.5 0.5 0.2 0.2\n")
    (saida / "labels" / "t.txt").write_text("")          # revisada sem objeto
    destino = tmp_path / "treino"
    destino.mkdir()
    resumo = treinar.fotografar_base(destino, saida)
    assert resumo["treino"] == 2 and resumo["teste"] == 1
    assert (destino / "treino.txt").read_text() == "./images/a.jpg\n./images/b.jpg\n"
    with zipfile.ZipFile(destino / "rotulos.zip") as zip_:
        assert sorted(zip_.namelist()) == ["labels/a.txt", "labels/t.txt"]
        assert zip_.read("labels/a.txt") == b"0 0.5 0.5 0.2 0.2\n"
    base = json.loads((destino / "base.json").read_text())
    a, b = base["imagens"]["treino"]
    assert a["sha256"] == treinar.sha256(saida / "images" / "a.jpg") and "rotulo_sha256" in a
    assert "rotulo_sha256" not in b
    # a base fica como estava, mesmo se a saída mudar depois
    (saida / "labels" / "a.txt").write_text("1 0.5 0.5 0.2 0.2\n")
    with zipfile.ZipFile(destino / "rotulos.zip") as zip_:
        assert zip_.read("labels/a.txt") == b"0 0.5 0.5 0.2 0.2\n"
    # o mesmo conteúdo dá o mesmo zip (datas fixas)
    outro = tmp_path / "outro"
    outro.mkdir()
    (saida / "labels" / "a.txt").write_text("0 0.5 0.5 0.2 0.2\n")
    assert treinar.fotografar_base(outro, saida)["rotulos_zip_sha256"] == resumo["rotulos_zip_sha256"]
