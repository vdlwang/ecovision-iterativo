"""
Região de interesse de um lote a partir das imagens (OBJETIVO.md, seção 5,
medida de 2026-12-03: só a região subiu a cobertura do Grounding DINO de 69%
para 90% no lote 2). Os anotadores descartam as caixas com o centro fora
dela; sem região, as bordas de madeira e as peças fora da lona competem com o
objeto pela caixa visível.

Como estima: a mediana de várias imagens do lote apaga os objetos (cada um
aparece em poucas) e deixa só a esteira; na mediana de cada linha, as bordas
de madeira são faixas estreitas e muito mais claras que a lona (mais de
FATOR_BORDA vezes a mediana do perfil), mesmo com a lona iluminada no meio.
A lona é o maior trecho entre duas dessas faixas. Na horizontal, a lona
atravessa o quadro: x vai de 0 a 1. Vale para esta montagem (lona escura
entre bordas claras); confira sempre a prévia, que desenha a região.

    python anotacao/regiao.py backend/capturas/20261203T030000Z/       # sugere, antes de importar
    python anotacao/regiao.py -o anotacoes --lote 2-treino 2-teste     # sugere, das importadas
    python anotacao/regiao.py -o anotacoes --lote 2-treino 2-teste --gravar
    python anotacao/regiao.py -o anotacoes --lote 2-treino --regiao 0 0.12 1 0.88 --gravar

Gravar a região de um lote já importado não mexe em propostas, votos nem
revisões: ela só vale para as anotações seguintes. As pendentes do lote
precisam ser anotadas de novo (anotar.py --sobrescrever) e votadas.
"""

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

import importar
import saida as formato

MAX_IMAGENS = 30      # as da mediana, espaçadas pelo lote
LADO = 320            # lado maior das imagens reduzidas para a mediana
FATOR_BORDA = 3.0     # linha de borda: mais clara que isso vezes a mediana do perfil


def mediana(caminhos, max_imagens=MAX_IMAGENS, lado=LADO):
    """Imagem mediana (tons de cinza, reduzida) de até max_imagens espaçadas."""
    import numpy as np
    if not caminhos:
        raise ValueError("nenhuma imagem para estimar a região")
    passo = max(1, len(caminhos) // max_imagens)
    pilha = []
    for caminho in list(caminhos)[::passo][:max_imagens]:
        with Image.open(caminho) as imagem:
            cinza = ImageOps.exif_transpose(imagem).convert("L")
            cinza.thumbnail((lado, lado))
            pilha.append(np.asarray(cinza, dtype=float))
    tamanhos = {a.shape for a in pilha}
    if len(tamanhos) > 1:
        raise ValueError("imagens de tamanhos diferentes: estime a região de cada câmera à parte")
    return np.median(np.stack(pilha), axis=0)


def faixas_claras(perfil, fator=FATOR_BORDA):
    """[(início, fim)] das sequências de linhas mais claras que fator × a mediana do perfil."""
    import numpy as np
    limite = fator * max(float(np.median(perfil)), 1.0)
    faixas, inicio = [], None
    for i, v in enumerate(perfil):
        if v > limite and inicio is None:
            inicio = i
        elif v <= limite and inicio is not None:
            faixas.append((inicio, i - 1))
            inicio = None
    if inicio is not None:
        faixas.append((inicio, len(perfil) - 1))
    return faixas


def estimar_faixa(perfil, fator=FATOR_BORDA):
    """
    (y1, y2) normalizados da lona num perfil de brilho por linha: o maior
    trecho entre duas faixas claras consecutivas, sem elas. ValueError se não
    há duas.
    """
    faixas = faixas_claras(perfil, fator)
    if len(faixas) < 2:
        raise ValueError(f"achei {len(faixas)} borda(s) clara(s), e não duas: a lona não está "
                         "entre bordas claras nestas imagens; passe --regiao à mão")
    (_, fim), (inicio, _) = max(zip(faixas, faixas[1:]), key=lambda p: p[1][0] - p[0][1])
    n = len(perfil)
    return (fim + 1) / n, inicio / n


def estimar(caminhos, margem=0.0, fator=FATOR_BORDA):
    """[x1, y1, x2, y2] da lona nas imagens, com a margem (fração) para fora, em 2 casas."""
    import math
    import numpy as np
    imagem = mediana(caminhos)
    y1, y2 = estimar_faixa(np.median(imagem, axis=1), fator)
    return [0.0, max(0.0, math.floor((y1 - margem) * 100) / 100),
            1.0, min(1.0, math.ceil((y2 + margem) * 100) / 100)]


def desenhar(caminho_imagem, regiao, destino):
    """Grava a imagem com a região desenhada (o que fica fora, escurecido)."""
    with Image.open(caminho_imagem) as imagem:
        previa = ImageOps.exif_transpose(imagem).convert("RGB")
    largura, altura = previa.size
    x1, y1, x2, y2 = (regiao[0] * largura, regiao[1] * altura,
                      regiao[2] * largura, regiao[3] * altura)
    sombra = Image.new("L", previa.size, 0)
    ImageDraw.Draw(sombra).rectangle([0, 0, largura, altura], fill=140)
    ImageDraw.Draw(sombra).rectangle([x1, y1, x2, y2], fill=0)
    previa.paste((0, 0, 0), mask=sombra)
    ImageDraw.Draw(previa).rectangle([x1, y1, x2 - 1, y2 - 1], outline=(255, 64, 64),
                                     width=max(2, round(min(largura, altura) / 200)))
    previa.save(destino, quality=90)
    return destino


def imagens_dos_lotes(saida, lotes):
    """Caminhos das imagens importadas dos lotes, em <saida>/images/."""
    existentes = formato.ler_lotes(saida)
    fora = [l for l in lotes if l not in existentes]
    if fora:
        raise ValueError(f"lotes que não estão em {saida}: {', '.join(fora)}")
    estado = formato.ler_estado(saida)
    return [Path(saida) / "images" / n for n, l in sorted(estado.items()) if l["lote"] in lotes]


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Estima a região de interesse (a lona) de um lote e, com --gravar, a grava.")
    parser.add_argument("entradas", nargs="*",
                        help="imagens ou pastas (ex.: uma sessão de backend/capturas/); sem "
                             "elas, as importadas dos lotes de --lote")
    parser.add_argument("-o", "--saida", type=Path, help="diretório de saída das anotações")
    parser.add_argument("--lote", nargs="+", help="lotes da saída (as imagens deles e, com "
                                                  "--gravar, onde gravar)")
    parser.add_argument("--regiao", type=float, nargs=4, metavar=("X1", "Y1", "X2", "Y2"),
                        help="região à mão, normalizada, em vez de estimar")
    parser.add_argument("--margem", type=float, default=0.0,
                        help="acrescenta essa fração da altura acima e abaixo (padrão: 0)")
    parser.add_argument("--previa", type=Path,
                        help="onde gravar a imagem com a região desenhada (padrão: "
                             "<saida>/regiao-<lote>.jpg, ou ./regiao.jpg)")
    parser.add_argument("--gravar", action="store_true",
                        help="grava a região nos lotes de --lote (só vale para as anotações "
                             "seguintes; propostas, votos e revisões não mudam)")
    args = parser.parse_args(argv)
    if (args.lote is None) != (args.saida is None):
        parser.error("-o e --lote vão juntos")
    if args.gravar and args.lote is None:
        parser.error("--gravar precisa de -o e --lote")
    if not args.entradas and args.lote is None:
        parser.error("passe imagens, ou -o e --lote")
    if not 0 <= args.margem < 0.5:
        parser.error("--margem entre 0 e 0,5")

    caminhos = (importar.listar_arquivos(args.entradas) if args.entradas
                else imagens_dos_lotes(args.saida, args.lote))
    if not caminhos:
        parser.error("nenhuma imagem")
    regiao = importar.validar_regiao(args.regiao or estimar(caminhos, args.margem))
    previa = args.previa or (args.saida / f"regiao-{args.lote[0]}.jpg" if args.saida
                             else Path("regiao.jpg"))
    desenhar(caminhos[len(caminhos) // 2], regiao, previa)
    texto = " ".join(f"{v:g}" for v in regiao)
    print(f"Região {'dada' if args.regiao else f'estimada em {len(caminhos)} imagem(ns)'}: "
          f"--regiao {texto}")
    print(f"Confira na prévia: {previa.resolve()}")
    if args.gravar:
        formato.copia_seguranca(args.saida)
        pendentes = sum(formato.definir_regiao(args.saida, lote, regiao) for lote in args.lote)
        print(f"Gravada em {', '.join(args.lote)}. Vale para as próximas anotações; "
              f"{pendentes} imagem(ns) pendente(s) nesses lotes. Para elas usarem a região: "
              "anotar.py --sobrescrever com cada anotador, e votar.py.")


if __name__ == "__main__":
    try:
        main()
    except ValueError as erro:
        sys.exit(f"Erro: {erro}")
