"""Testes da região de interesse estimada das imagens (regiao.py), com esteiras sintéticas."""

import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import importar  # noqa: E402
import regiao  # noqa: E402
import saida as formato  # noqa: E402

np = pytest.importorskip("numpy")


def esteira(caminho, objeto=None, topo=0.10, base=0.88, iluminada=True):
    """Lona escura entre duas bordas claras (faixas de 3% da altura), com um objeto claro."""
    largura, altura = 400, 200
    imagem = Image.new("L", (largura, altura), 8)
    desenho = ImageDraw.Draw(imagem)
    desenho.rectangle([0, topo * altura, largura, base * altura], fill=20)
    if iluminada:   # mancha de luz na lona, mais clara que o resto mas não que a borda
        desenho.ellipse([100, 70, 300, 160], fill=45)
    for y in (topo - 0.03, base):
        desenho.rectangle([0, y * altura, largura, (y + 0.03) * altura], fill=150)
    if objeto is not None:
        desenho.rectangle([objeto, 80, objeto + 40, 120], fill=230)
    imagem.convert("RGB").save(caminho)
    return caminho


def test_estimar_faixa_pelo_perfil():
    perfil = [5] * 10 + [120] * 3 + [20] * 70 + [40] * 7 + [130] * 2 + [6] * 8
    y1, y2 = regiao.estimar_faixa(np.array(perfil, dtype=float))
    assert (y1, y2) == (13 / 100, 90 / 100)
    with pytest.raises(ValueError, match="borda"):
        regiao.estimar_faixa(np.array([5] * 50 + [120] * 3 + [20] * 47, dtype=float))


def test_estimar_nas_imagens_apaga_os_objetos(tmp_path):
    # o objeto muda de lugar em cada imagem: a mediana fica só com a esteira
    caminhos = [esteira(tmp_path / f"{i}.jpg", objeto=40 + 70 * i) for i in range(5)]
    # a compressão borra a borda numa linha; o arredondamento é para fora
    assert regiao.estimar(caminhos) == pytest.approx([0.0, 0.1, 1.0, 0.88], abs=0.011)
    com_margem = regiao.estimar(caminhos, margem=0.02)
    assert com_margem == pytest.approx([0.0, 0.08, 1.0, 0.9], abs=0.011)


def test_tamanhos_diferentes_recusados(tmp_path):
    a = esteira(tmp_path / "a.jpg")
    Image.new("RGB", (300, 300)).save(tmp_path / "b.jpg")
    with pytest.raises(ValueError, match="tamanhos"):
        regiao.mediana([a, tmp_path / "b.jpg"])


def test_cli_grava_no_lote_sem_mexer_no_resto(tmp_path, capsys):
    fotos = tmp_path / "fotos"
    fotos.mkdir()
    for i in range(4):
        esteira(fotos / f"{i}.jpg", objeto=50 + 80 * i)
    saida = tmp_path / "saida"
    importar.importar(saida, importar.listar_arquivos([fotos]), "l2", ["Lata"], "treino",
                      janela=0)
    formato.nova_proposta(saida, "v1", "l2_0.jpg", [("Lata", 0.9, (0.1, 0.4, 0.2, 0.6))],
                          {"confianca": 0.2})
    # sem --gravar, só sugere
    regiao.main(["-o", str(saida), "--lote", "l2"])
    assert formato.ler_lotes(saida)["l2"]["regiao"] is None
    estimada = [float(v) for v in capsys.readouterr().out.split("--regiao ")[1].split()[:4]]
    assert estimada == pytest.approx([0.0, 0.1, 1.0, 0.88], abs=0.011)
    assert (saida / "regiao-l2.jpg").exists()
    regiao.main(["-o", str(saida), "--lote", "l2", "--gravar"])
    assert formato.ler_lotes(saida)["l2"]["regiao"] == estimada
    assert "4 imagem(ns) pendente(s)" in capsys.readouterr().out
    # a proposta gravada não muda
    assert len(formato.ler_proposta(saida, "v1", "l2_0.jpg")["caixas"]) == 1
    # à mão, e de volta à imagem inteira pela função
    regiao.main(["-o", str(saida), "--lote", "l2", "--regiao", "0", "0.2", "1", "0.8",
                 "--gravar"])
    assert formato.ler_lotes(saida)["l2"]["regiao"] == [0.0, 0.2, 1.0, 0.8]
    formato.definir_regiao(saida, "l2", None)
    assert formato.ler_lotes(saida)["l2"]["regiao"] is None
    with pytest.raises(ValueError, match="não existe"):
        formato.definir_regiao(saida, "l9", None)
    with pytest.raises(ValueError, match="l9"):
        regiao.main(["-o", str(saida), "--lote", "l9"])


def test_cli_opcoes_invalidas(tmp_path):
    with pytest.raises(SystemExit):
        regiao.main([])                                  # nada a estimar
    with pytest.raises(SystemExit):
        regiao.main([str(tmp_path), "--gravar"])         # gravar sem lote
    with pytest.raises(ValueError, match="inválida"):
        esteira(tmp_path / "a.jpg")
        regiao.main([str(tmp_path / "a.jpg"), "--regiao", "0", "0.9", "1", "0.1",
                     "--previa", str(tmp_path / "p.jpg")])
