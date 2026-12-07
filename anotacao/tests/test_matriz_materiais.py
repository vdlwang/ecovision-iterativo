"""Testes da matriz de confusão por material (matriz_materiais.py), sem rodar modelo."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import matriz_materiais as mm  # noqa: E402

P, M, V, PA, O = "plastic", "metal", "glass", "paper", "other"


def test_material_como_o_backend():
    assert mm.material("Drink can") == M
    assert mm.material("Clear plastic bottle") == P
    assert mm.material("Shoe") == O
    assert mm.material("Background") is None


def test_casar_um_para_um_pelo_maior_iou():
    lata = (0.1, 0.1, 0.4, 0.4)
    garrafa = (0.6, 0.6, 0.9, 0.9)
    reais = [(M, lata), (P, garrafa), (PA, (0.0, 0.8, 0.1, 0.9))]
    previstas = [(P, (0.14, 0.1, 0.4, 0.4)),     # na lata, material errado
                 (M, (0.1, 0.11, 0.4, 0.4)),     # outra na lata: IoU maior, casa ela
                 (P, garrafa),
                 (V, (0.45, 0.0, 0.55, 0.1))]    # onde não há objeto
    pares = mm.casar(reais, previstas)
    assert sorted(pares) == sorted([(M, M), (P, P), (PA, mm.NADA),
                                    (mm.NADA, P), (mm.NADA, V)])
    # imagem vazia: sem previsão é acerto (nada × nada); com previsão, falso positivo
    assert mm.casar([], []) == [(mm.NADA, mm.NADA)]
    assert mm.casar([], [(M, (0.1, 0.1, 0.2, 0.2))]) == [(mm.NADA, M)]


def test_eixos_e_resumo():
    contagem = mm.contar([(M, M), (P, M), (P, M), (PA, mm.NADA), (mm.NADA, P)])
    assert contagem[(P, M)] == 2
    linhas, colunas = mm.eixos(contagem)
    assert linhas == [P, M, V, PA, mm.NADA] and colunas[-1] == mm.NADA
    assert O in mm.eixos(contagem, {(O, P): 1})[0]
    assert mm.resumo(contagem) == {"objetos": 4, "certos": 1, "vazias": 0, "vazias_certas": 0}
    # nada × nada não é objeto nem acerto de material: conta só nas vazias
    contagem[(mm.NADA, mm.NADA)] = 2
    assert mm.resumo(contagem, vazias=3) == {"objetos": 4, "certos": 1, "vazias": 3,
                                             "vazias_certas": 2}


def test_ler_rotulos(tmp_path):
    rotulo = tmp_path / "a.txt"
    rotulo.write_text("1 0.5 0.5 0.2 0.4\n\n2 0.1 0.1 0.1 0.1\n")
    nomes = {0: "Clear plastic bottle", 1: "Drink can", 2: "Background"}
    [(material, caixa)] = mm.ler_rotulos(rotulo, nomes)
    assert material == M and caixa == pytest.approx((0.4, 0.3, 0.6, 0.7))
    assert mm.ler_rotulos(tmp_path / "nao.txt", nomes) == []


def test_confianca_backend(tmp_path):
    config = tmp_path / "config.json"
    assert mm.confianca_backend(config) == mm.CONFIANCA_PADRAO
    config.write_text(json.dumps({"confidence": 0.3}))
    assert mm.confianca_backend(config) == 0.3


def test_gerar_com_previsao_falsa(tmp_path, monkeypatch):
    pytest.importorskip("matplotlib")
    import saida as formato
    from PIL import Image
    saida = tmp_path / "anotacoes"
    (saida / "images").mkdir(parents=True)
    Image.new("RGB", (40, 20)).save(saida / "images" / "t.jpg")
    formato.preparar(saida, ["Drink can", "Clear plastic bottle"])
    treino = saida / "treinos" / "novo"
    (treino / "weights").mkdir(parents=True)
    (treino / "weights" / "best.pt").write_bytes(b"x")
    partida = tmp_path / "partida.pt"
    partida.write_bytes(b"x")
    (treino / "treino.json").write_text(json.dumps({"modelo": str(partida)}))
    lata = (0.1, 0.1, 0.4, 0.4)
    # o teste.txt e os rótulos viriam do banco; aqui, à mão, depois do exportar
    monkeypatch.setattr(formato, "exportar", lambda s: None)
    (saida / "teste.txt").write_text("./images/t.jpg\n")
    (saida / "labels").mkdir(exist_ok=True)
    (saida / "labels" / "t.txt").write_text("0 0.25 0.25 0.3 0.3\n")
    previsoes = {str(partida): [], str(treino / "weights" / "best.pt"): [(M, lata)]}
    monkeypatch.setattr(mm, "prever", lambda peso, imagens, *a, **k:
                        {i: previsoes[str(peso)] for i in imagens})
    registro = mm.gerar(treino, saida, confianca=0.3)
    assert [(m["certos"], m["objetos"]) for m in registro["modelos"]] == [(0, 1), (1, 1)]
    assert (treino / "matriz_confusao_materiais.png").exists()
    assert (treino / "matriz_confusao_materiais.pdf").exists()
    assert json.loads((treino / "matriz_materiais.json").read_text())["confianca"] == 0.3
    with pytest.raises(ValueError, match="best.pt"):
        mm.gerar(saida / "treinos" / "outro", saida)


def test_verdade_legado_com_correcoes(tmp_path):
    validacao = tmp_path / "tcc-x" / "YOLO_dataset" / "validation"
    (validacao / "images").mkdir(parents=True)
    (validacao / "labels").mkdir()
    (validacao.parent / "data.yaml").write_text(
        "names:\n- Drink can\n- Glass bottle\n- Glass jar\n- Background\n")
    for nome in ("a", "b"):
        (validacao / "images" / f"{nome}.jpg").write_bytes(b"x")
    (validacao / "labels" / "a.txt").write_text(
        "0 0.5 0.5 0.2 0.2\n1 0.2 0.2 0.1 0.1\n3 0.8 0.8 0.1 0.1\n")
    correcoes = tmp_path / "correcoes.yaml"
    correcoes.write_text(f"correcoes:\n  {validacao / 'labels' / 'a.txt'}:\n"
                         "    - {linha: 2, de: Glass bottle, para: Glass jar}\n")
    verdade = mm.verdade_legado([validacao], correcoes)
    a, b = sorted(verdade)
    assert [m for m, _ in verdade[a]] == [M, V]       # Background fica de fora
    assert verdade[b] == []                            # sem .txt: sem objeto
    errada = tmp_path / "errada.yaml"
    errada.write_text(f"correcoes:\n  {validacao / 'labels' / 'a.txt'}:\n"
                      "    - {linha: 1, de: Glass bottle, para: Glass jar}\n")
    with pytest.raises(ValueError, match="esperava"):
        mm.verdade_legado([validacao], errada)


def test_resolver_peso(tmp_path):
    (tmp_path / "t1" / "weights").mkdir(parents=True)
    assert mm.resolver_peso(tmp_path / "t1") == ("t1", tmp_path / "t1" / "weights" / "best.pt")
    assert mm.resolver_peso(tmp_path / "t1" / "weights" / "best.pt")[0] == "t1"
    assert mm.resolver_peso(tmp_path / "yolov8s.pt")[0] == "yolov8s.pt"


def test_gerar_legado_com_varios_pesos(tmp_path, monkeypatch):
    pytest.importorskip("matplotlib")
    import saida as formato
    saida = tmp_path / "anotacoes"
    (saida / "images").mkdir(parents=True)
    formato.preparar(saida, ["Drink can"])
    treino = saida / "treinos" / "novo"
    (treino / "weights").mkdir(parents=True)
    (treino / "weights" / "best.pt").write_bytes(b"x")
    outro = saida / "treinos" / "outro"
    (outro / "weights").mkdir(parents=True)
    (outro / "weights" / "best.pt").write_bytes(b"x")
    taco = tmp_path / "yolov8s.pt"
    taco.write_bytes(b"x")
    lata = (0.1, 0.1, 0.4, 0.4)
    img = tmp_path / "l.jpg"
    monkeypatch.setattr(mm, "verdade_legado", lambda: {img: [(M, lata)]})
    monkeypatch.setattr(formato, "exportar", lambda s: pytest.fail("legado não exporta"))
    acertam = {str(taco), str(treino / "weights" / "best.pt")}
    monkeypatch.setattr(mm, "prever", lambda peso, imagens, *a, **k:
                        {i: [(M, lata)] if str(peso) in acertam else [] for i in imagens})
    registro = mm.gerar(treino, saida, 0.3, [taco, outro], base="legado")
    assert [(m["titulo"], m["certos"]) for m in registro["modelos"]] == [
        ("yolov8s.pt", 1), ("outro", 0), ("Treino novo (novo)", 1)]
    assert registro["modelos"][0]["por_material"][M] == {"certos": 1, "objetos": 1}
    assert registro["modelos"][0]["por_material"][V] == {"certos": 0, "objetos": 0}
    assert (treino / "matriz_confusao_materiais_legado.png").exists()
    assert (treino / "matriz_confusao_materiais_legado.pdf").exists()
    assert json.loads((treino / "matriz_materiais_legado.json").read_text())["base"] == "legado"
    assert not (treino / "matriz_materiais.json").exists()
