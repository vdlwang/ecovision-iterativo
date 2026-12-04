"""Ajudas dos testes: toda revisão parte de um voto, então as imagens são votadas antes."""

from PIL import Image, ImageDraw

import saida as formato
import votar

LIMIARES = {"confianca": 0.2, "confianca_classe": 0.35}
DUPLA = ("v1", "v2")


def votar_imagens(saida, nomes, caixas=(), anotadores=DUPLA, parametros=LIMIARES):
    """
    Grava a mesma proposta (caixas: [(classe, confianca, caixa)]) de cada
    anotador em cada imagem e vota; devolve {nome: id do voto vigente}.
    """
    for nome in nomes:
        for anotador in anotadores:
            formato.nova_proposta(saida, anotador, nome, list(caixas), parametros)
    votar.votar(saida, list(anotadores))
    return {n: formato.ler_voto(saida, n)["id"] for n in nomes}


def pedido(saida, nome, acao="salvar", caixas=(), tempo=0):
    """Pedido de revisão sobre o voto vigente da imagem, como a página envia."""
    return {"acao": acao, "voto_id": formato.ler_voto(saida, nome)["id"],
            "caixas": list(caixas), "tempo_ativo_s": tempo}


def do_voto(saida, nome, indice, id_classe):
    """Caixa final que é a caixa indice do voto vigente, com a classe dada."""
    caixa = formato.ler_voto(saida, nome)["caixas"][indice]["caixa"]
    return {"id": id_classe, "caixa": caixa, "origem": "voto", "indice": indice}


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
