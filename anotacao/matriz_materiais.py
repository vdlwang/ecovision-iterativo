"""
Matriz de confusão por material de um treino (T12): o que importa para a
esteira é o material, que decide o servo, e não a classe TACO.

Roda o best.pt do treino e o peso de partida (do treino.json) nas imagens de
teste.txt, como o backend: na confiança do backend (config.json) e com o
mapeamento de classe para material do backend (backend/deteccao.py). Casa
cada caixa prevista com um objeto anotado por IoU (as maiores primeiro, uma
para uma, independentemente da classe) e conta (material real, material
previsto). "nada" é o mesmo nos dois eixos: linha nada = caixa prevista onde
não há objeto (ou uma a mais no mesmo objeto); coluna nada = objeto que o
modelo não detectou; a célula nada × nada conta as imagens sem objeto em que
o modelo não detectou nada (por imagem, já que ali não há caixa a contar).

Grava em <treino>/ a figura matriz_confusao_materiais.png (os dois modelos
lado a lado) e os números em matriz_materiais.json. O treinar.py chama isto
ao fim de cada treino; para um treino já feito:

    python anotacao/matriz_materiais.py anotacao/anotacoes/treinos/best-20261203-190003

A base é o teste.txt atual (refeito do banco antes), não a do momento do
treino: assim dois treinos se comparam no mesmo teste. Lembre que a melhor
época foi escolhida olhando esse teste: os números saem otimistas.
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import saida as formato

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend"))
import deteccao  # noqa: E402  (o mapeamento classe -> material do backend)

CONFIG_BACKEND = RAIZ / "backend" / "config.json"
CONFIANCA_PADRAO = 0.35   # a do CONFIG_PADRAO do backend, sem config.json
IOU_CASAR = 0.45
LADO = 640
NAO_OBJETO = {"background"}   # classes que não são objeto: a caixa é ignorada

MATERIAIS = [deteccao.PLASTIC, deteccao.METAL, deteccao.GLASS, deteccao.PAPER]
NOMES = {deteccao.PLASTIC: "plástico", deteccao.METAL: "metal", deteccao.GLASS: "vidro",
         deteccao.PAPER: "papel", deteccao.OTHER: "outro"}
NADA = "nada"   # linha: caixa sem objeto; coluna: objeto não detectado; os dois: imagem vazia certa


def material(nome_classe):
    """Material da classe como o backend o vê, ou None se não é objeto (Background)."""
    if nome_classe.strip().lower() in NAO_OBJETO:
        return None
    return deteccao.map_taco_to_material(nome_classe)


def iou(a, b):
    """IoU de duas caixas (x1, y1, x2, y2)."""
    largura = min(a[2], b[2]) - max(a[0], b[0])
    altura = min(a[3], b[3]) - max(a[1], b[1])
    if largura <= 0 or altura <= 0:
        return 0.0
    inter = largura * altura
    uniao = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / uniao if uniao > 0 else 0.0


def casar(reais, previstas, limiar=IOU_CASAR):
    """
    Pares (material real, material previsto) de uma imagem; reais e previstas
    são [(material, caixa)]. Casamento guloso pelo maior IoU, uma para uma, sem
    olhar o material; quem sobra vira (real, NADA) ou (NADA, previsto). Imagem
    sem objeto e sem previsão: um (NADA, NADA).
    """
    if not reais and not previstas:
        return [(NADA, NADA)]
    candidatos = sorted(((iou(r[1], p[1]), i, j) for i, r in enumerate(reais)
                         for j, p in enumerate(previstas)), reverse=True)
    usados_r, usados_p, pares = set(), set(), []
    for valor, i, j in candidatos:
        if valor < limiar:
            break
        if i in usados_r or j in usados_p:
            continue
        usados_r.add(i)
        usados_p.add(j)
        pares.append((reais[i][0], previstas[j][0]))
    pares += [(r[0], NADA) for i, r in enumerate(reais) if i not in usados_r]
    pares += [(NADA, p[0]) for j, p in enumerate(previstas) if j not in usados_p]
    return pares


def contar(pares):
    """{(real, previsto): n}."""
    contagem = {}
    for par in pares:
        contagem[par] = contagem.get(par, 0) + 1
    return contagem


def eixos(*contagens):
    """(linhas, colunas): os 4 materiais, "outro" só se aparece, e nada."""
    vistos = {m for c in contagens for par in c for m in par}
    materiais = MATERIAIS + ([deteccao.OTHER] if deteccao.OTHER in vistos else [])
    return materiais + [NADA], materiais + [NADA]


def resumo(contagem, vazias=0):
    """
    {objetos, certos, vazias, vazias_certas}: objetos anotados e quantos
    saíram com o material certo; imagens sem objeto e quantas ficaram sem
    detecção.
    """
    objetos = sum(n for (r, _), n in contagem.items() if r != NADA)
    certos = sum(n for (r, p), n in contagem.items() if r == p != NADA)
    return {"objetos": objetos, "certos": certos, "vazias": vazias,
            "vazias_certas": contagem.get((NADA, NADA), 0)}


def ler_rotulos(caminho, nomes):
    """[(material, caixa x1 y1 x2 y2 normalizada)] de um .txt YOLO (sem arquivo: nenhum)."""
    if not caminho.exists():
        return []
    objetos = []
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        if not linha.strip():
            continue
        classe, cx, cy, w, h = linha.split()[:5]
        cx, cy, w, h = map(float, (cx, cy, w, h))
        m = material(nomes[int(classe)])
        if m is not None:
            objetos.append((m, (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)))
    return objetos


def imagens_teste(saida):
    """[(imagem, rótulo)] do teste.txt."""
    saida = Path(saida)
    imagens = [saida / linha.strip() for linha in
               (saida / "teste.txt").read_text(encoding="utf-8").splitlines() if linha.strip()]
    return [(i, saida / "labels" / f"{i.stem}.txt") for i in imagens]


def confianca_backend(config=CONFIG_BACKEND):
    """A confiança do config.json do backend, ou a padrão dele."""
    try:
        return float(json.loads(Path(config).read_text(encoding="utf-8"))["confidence"])
    except (OSError, ValueError, KeyError, TypeError):
        return CONFIANCA_PADRAO


def prever(peso, imagens, confianca, lado=LADO, dispositivo=None):
    """{imagem: [(material, caixa normalizada)]} do peso nas imagens."""
    from ultralytics import YOLO
    modelo = YOLO(str(peso))
    previstas = {}
    for imagem, resultado in zip(imagens, modelo.predict(
            [str(i) for i in imagens], conf=confianca, imgsz=lado, device=dispositivo,
            stream=True, verbose=False)):
        caixas = resultado.boxes
        lista = []
        for cls, xyxyn in zip(caixas.cls.tolist(), caixas.xyxyn.tolist()):
            m = material(resultado.names[int(cls)])
            if m is not None:
                lista.append((m, tuple(xyxyn)))
        previstas[imagem] = lista
    return previstas


def avaliar(peso, pares_imagem, nomes, confianca, dispositivo=None):
    """Contagem de (real, previsto) do peso nas imagens de teste."""
    imagens = [i for i, _ in pares_imagem]
    previstas = prever(peso, imagens, confianca, dispositivo=dispositivo)
    pares = []
    for imagem, rotulo in pares_imagem:
        pares += casar(ler_rotulos(rotulo, nomes), previstas[imagem])
    return contar(pares)


def peso_de_partida(treino, saida):
    """O peso de partida do treino.json, procurado como foi dado e a partir de saida/..; ou None."""
    registro = json.loads((Path(treino) / "treino.json").read_text(encoding="utf-8"))
    caminho = Path(registro["modelo"])
    for candidato in (caminho, Path(saida).resolve().parent / caminho, RAIZ / caminho,
                      RAIZ / "anotacao" / caminho):
        if candidato.is_file():
            return candidato
    return None


def desenhar(paineis, destino, rodape, vazias=0):
    """
    paineis: [(título, contagem)]; grava a figura com uma matriz por painel.
    vazias: imagens sem objeto na base (para o título).
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    linhas, colunas = eixos(*(c for _, c in paineis))
    maximo = max([n for _, c in paineis for n in c.values()] or [1])
    figura, eixos_mpl = plt.subplots(1, len(paineis), figsize=(8 * len(paineis), 7.5),
                                     squeeze=False)
    for ax, (titulo, contagem) in zip(eixos_mpl[0], paineis):
        matriz = [[contagem.get((r, p), 0) for p in colunas] for r in linhas]
        ax.imshow(matriz, cmap="Blues", vmin=0, vmax=maximo)
        for i, linha in enumerate(matriz):
            for j, n in enumerate(linha):
                if n:
                    ax.text(j, i, str(n), ha="center", va="center", fontsize=14,
                            color="white" if n > maximo / 2 else "black")
        for k, m in enumerate(linhas):
            if m in colunas:   # contorno tracejado = acerto
                ax.add_patch(Rectangle((colunas.index(m) - 0.5, k - 0.5), 1, 1, fill=False,
                                       linestyle="--", edgecolor="gray"))
        ax.set_xticks(range(len(colunas)), [NOMES.get(c, c) for c in colunas])
        ax.set_yticks(range(len(linhas)), [NOMES.get(r, r) for r in linhas])
        ax.set_xlabel("Previsto")
        ax.set_ylabel("Real")
        r = resumo(contagem, vazias)
        texto = f"{r['certos']} de {r['objetos']} objetos com o material certo"
        if vazias:
            texto += f"; {r['vazias_certas']} de {vazias} imagens vazias sem detecção"
        ax.set_title(f"{titulo}\n{texto}", loc="left")
    figura.suptitle("Matriz de confusão por material", x=0.01, ha="left", fontsize=16)
    figura.text(0.01, 0.01, rodape, fontsize=10, color="dimgray")
    figura.tight_layout(rect=(0, 0.05, 1, 1))
    figura.savefig(destino, dpi=120)
    plt.close(figura)
    return destino


def gerar(treino, saida, confianca=None, comparar=None, dispositivo=None):
    """
    Grava matriz_confusao_materiais.png e matriz_materiais.json em treino/,
    do best.pt do treino e do peso de comparação (padrão: o de partida, se
    ainda existe). Devolve o dicionário gravado no json.
    """
    treino, saida = Path(treino), Path(saida)
    novo = treino / "weights" / "best.pt"
    if not novo.is_file():
        raise ValueError(f"{novo} não existe: o treino terminou?")
    formato.exportar(saida)
    pares_imagem = imagens_teste(saida)
    if not pares_imagem:
        raise ValueError("teste.txt vazio: nada para avaliar")
    nomes = formato.nomes_classes(saida)
    confianca = confianca_backend() if confianca is None else confianca
    comparar = Path(comparar) if comparar else peso_de_partida(treino, saida)

    modelos = []
    if comparar is not None:
        rotulo = (comparar.parent.parent.name if comparar.parent.name == "weights"
                  else comparar.name)
        modelos.append((f"Peso de partida ({rotulo})", comparar))
    modelos.append((f"Treino novo ({treino.name})", novo))
    paineis = [(titulo, avaliar(peso, pares_imagem, nomes, confianca, dispositivo))
               for titulo, peso in modelos]
    vazias = sum(1 for _, rotulo in pares_imagem if not ler_rotulos(rotulo, nomes))

    rodape = (f"Base de teste: {len(pares_imagem)} imagens. Confiança ≥ {confianca:g} (a do "
              f"backend), caixas casadas por IoU ≥ {IOU_CASAR:g}. Contorno tracejado = acerto.\n"
              f"Real {NADA}: detecção onde não há objeto anotado. Previsto {NADA}: objeto anotado "
              f"que o modelo não detectou. {NADA} × {NADA}: imagem sem objeto e sem detecção "
              "(conta imagens, não caixas).")
    desenhar(paineis, treino / "matriz_confusao_materiais.png", rodape, vazias)
    registro = {
        "gerado_em": datetime.now().astimezone().isoformat(timespec="seconds"),
        "imagens_teste": len(pares_imagem), "confianca": confianca, "iou": IOU_CASAR,
        "modelos": [{"titulo": titulo, "peso": str(peso), **resumo(c, vazias),
                     "matriz": [{"real": r, "previsto": p, "n": n}
                                for (r, p), n in sorted(c.items())]}
                    for (titulo, peso), (_, c) in zip(modelos, paineis)],
    }
    (treino / "matriz_materiais.json").write_text(
        json.dumps(registro, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if comparar is None:
        print("Aviso: o peso de partida não foi achado; a matriz tem só o treino novo "
              "(passe --comparar)")
    for m in registro["modelos"]:
        print(f"{m['titulo']}: {m['certos']} de {m['objetos']} objetos com o material certo")
    print(f"Matriz: {treino / 'matriz_confusao_materiais.png'}")
    return registro


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Matriz de confusão por material de um treino, no teste.txt atual.")
    parser.add_argument("treino", type=Path, help="pasta do treino (<saida>/treinos/<nome>)")
    parser.add_argument("--saida", type=Path,
                        help="diretório da anotação (padrão: o avô da pasta do treino)")
    parser.add_argument("--confianca", type=float,
                        help="confiança mínima (padrão: a do backend/config.json)")
    parser.add_argument("--comparar", type=Path,
                        help="peso para pôr ao lado (padrão: o de partida, do treino.json)")
    parser.add_argument("--dispositivo", default=None, help="0 ou cpu (padrão: a GPU, se houver)")
    args = parser.parse_args(argv)
    saida = args.saida or args.treino.resolve().parent.parent
    if not formato.existe(saida):
        parser.error(f"{formato.caminho_banco(saida)} não existe; passe --saida")
    if args.comparar is not None and not args.comparar.is_file():
        parser.error(f"{args.comparar} não existe")
    gerar(args.treino, saida, args.confianca, args.comparar, args.dispositivo)


if __name__ == "__main__":
    try:
        main()
    except ValueError as erro:
        sys.exit(f"Erro: {erro}")
