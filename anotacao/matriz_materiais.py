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

Com --legado, a base são as validações das fotos da equipe (legado/database,
os 4 cenários, 88 imagens, com as correções de vidro do avaliar.py): fora da
esteira, com muitas latas (59) e vidros (94), que a base da esteira ainda tem
pouco. Mede se um treino perdeu o que o peso de partida sabia; o best.pt da
equipe treinou nessas cenas, então ele sai favorecido ali.

    python anotacao/matriz_materiais.py <treino> --legado --comparar \
        yolo_models/taco/yolov8s.pt yolo_models/taco/best.pt anotacao/anotacoes/treinos/<outro>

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
POR_LINHA = 3   # painéis por linha da figura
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


def verdade_teste(saida):
    """{imagem: objetos} do teste.txt, com os rótulos de labels/ (já exportados)."""
    saida = Path(saida)
    nomes = formato.nomes_classes(saida)
    imagens = [saida / linha.strip() for linha in
               (saida / "teste.txt").read_text(encoding="utf-8").splitlines() if linha.strip()]
    return {i: ler_rotulos(saida / "labels" / f"{i.stem}.txt", nomes) for i in imagens}


def verdade_legado(datasets=None, correcoes=None):
    """
    {imagem: objetos} das validações das fotos da equipe (legado/database, os 4
    cenários), com as correções de correcoes_rotulos.yaml (o vidro), como o
    avaliar.py as lê.
    """
    import yaml
    import avaliar as aval
    datasets = aval.DATASETS_PADRAO if datasets is None else datasets
    correcoes = aval.carregar_correcoes(aval.CORRECOES_PADRAO if correcoes is None
                                        else correcoes)
    verdade = {}
    for validacao in map(Path, datasets):
        with open(validacao.parent / "data.yaml", encoding="utf-8") as f:
            nomes = yaml.safe_load(f)["names"]
        nomes = [nomes[i] for i in sorted(nomes)] if isinstance(nomes, dict) else list(nomes)
        for imagem in sorted(p for p in (validacao / "images").iterdir()
                             if p.suffix.lower() in aval.EXTENSOES_IMAGEM):
            rotulo = validacao / "labels" / f"{imagem.stem}.txt"
            if not rotulo.exists():
                verdade[imagem] = []
                continue
            objetos, _ = aval.ler_verdade(rotulo, nomes, nomes, correcoes.get(rotulo.resolve()))
            verdade[imagem] = [(material(nomes[c]), caixa) for c, caixa in objetos
                               if material(nomes[c]) is not None]
    if not verdade:
        raise ValueError("nenhuma imagem nas validações de legado/database")
    return verdade


def confianca_backend(config=CONFIG_BACKEND):
    """A confiança do config.json do backend, ou a padrão dele."""
    try:
        return float(json.loads(Path(config).read_text(encoding="utf-8"))["confidence"])
    except (OSError, ValueError, KeyError, TypeError):
        return CONFIANCA_PADRAO


def prever(peso, imagens, confianca, lado=LADO, dispositivo=None):
    """
    {imagem: [(material, caixa normalizada)]} do peso nas imagens. Libera a
    GPU ao fim: com vários modelos seguidos, a de 4 GB enchia.
    """
    import gc
    import torch
    from ultralytics import YOLO
    modelo = YOLO(str(peso))
    previstas = {}
    try:
        for imagem in imagens:
            [resultado] = modelo.predict(str(imagem), conf=confianca, imgsz=lado,
                                         device=dispositivo, verbose=False)
            caixas = resultado.boxes
            lista = []
            for cls, xyxyn in zip(caixas.cls.tolist(), caixas.xyxyn.tolist()):
                m = material(resultado.names[int(cls)])
                if m is not None:
                    lista.append((m, tuple(xyxyn)))
            previstas[imagem] = lista
    finally:
        del modelo
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    return previstas


def avaliar(peso, verdade, confianca, dispositivo=None):
    """Contagem de (real, previsto) do peso nas imagens de verdade {imagem: objetos}."""
    previstas = prever(peso, list(verdade), confianca, dispositivo=dispositivo)
    pares = []
    for imagem, objetos in verdade.items():
        pares += casar(objetos, previstas[imagem])
    return contar(pares)


def por_material(contagem):
    """{material: (certos, objetos)}: os 4 materiais sempre, "outro" se aparece."""
    materiais = [m for m in eixos(contagem)[0] if m != NADA]
    return {m: (contagem.get((m, m), 0),
                sum(n for (r, _), n in contagem.items() if r == m)) for m in materiais}


def resolver_peso(caminho):
    """(título, .pt): uma pasta de treino vira o weights/best.pt dela."""
    caminho = Path(caminho)
    if caminho.is_dir():
        return caminho.name, caminho / "weights" / "best.pt"
    if caminho.parent.name == "weights":
        return caminho.parent.parent.name, caminho
    return caminho.name, caminho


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
    colunas_fig = min(POR_LINHA, len(paineis))
    linhas_fig = -(-len(paineis) // colunas_fig)
    altura = 7 * linhas_fig + 1.2
    figura, eixos_mpl = plt.subplots(linhas_fig, colunas_fig, squeeze=False,
                                     figsize=(8 * colunas_fig, altura))
    for ax in eixos_mpl.flat[len(paineis):]:
        ax.set_visible(False)
    for ax, (titulo, contagem) in zip(eixos_mpl.flat, paineis):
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
    figura.text(0.01, 0.01, rodape, fontsize=10, color="dimgray", va="bottom")
    # reserva ~0,8 polegada embaixo para o rodapé e ~0,5 em cima para o título
    figura.tight_layout(rect=(0, 0.8 / altura, 1, 1 - 0.5 / altura))
    figura.savefig(destino, dpi=120)
    plt.close(figura)
    return destino


BASES = {
    "teste": ("matriz_confusao_materiais.png", "matriz_materiais.json"),
    "legado": ("matriz_confusao_materiais_legado.png", "matriz_materiais_legado.json"),
}


def gerar(treino, saida, confianca=None, comparar=None, dispositivo=None, base="teste"):
    """
    Grava a figura e o json (BASES[base]) em treino/, do best.pt do treino e
    dos pesos de comparação (comparar: .pt ou pastas de treino; padrão: o de
    partida, se ainda existe). base "teste": o teste.txt atual, refeito do
    banco; "legado": as validações das fotos da equipe. Devolve o dicionário
    gravado no json.
    """
    treino, saida = Path(treino), Path(saida)
    novo = treino / "weights" / "best.pt"
    if not novo.is_file():
        raise ValueError(f"{novo} não existe: o treino terminou?")
    if base == "teste":
        formato.exportar(saida)
        verdade = verdade_teste(saida)
        if not verdade:
            raise ValueError("teste.txt vazio: nada para avaliar")
        descricao = f"Base de teste: {len(verdade)} imagens"
    else:
        verdade = verdade_legado()
        descricao = (f"Fotos da equipe (legado/, 4 cenários, fora da esteira): {len(verdade)} "
                     "imagens, vidro corrigido; o best.pt da equipe treinou nessas cenas")
    confianca = confianca_backend() if confianca is None else confianca

    modelos = []
    if comparar:
        modelos += [resolver_peso(c) for c in comparar]
    else:
        partida = peso_de_partida(treino, saida)
        if partida is not None:
            modelos.append((f"Peso de partida ({resolver_peso(partida)[0]})", partida))
        else:
            print("Aviso: o peso de partida não foi achado; a matriz tem só o treino novo "
                  "(passe --comparar)")
    for _, peso in modelos:
        if not Path(peso).is_file():
            raise ValueError(f"{peso} não existe")
    modelos.append((f"Treino novo ({treino.name})", novo))
    paineis = [(titulo, avaliar(peso, verdade, confianca, dispositivo))
               for titulo, peso in modelos]
    vazias = sum(1 for objetos in verdade.values() if not objetos)

    rodape = (f"{descricao}. Confiança ≥ {confianca:g} (a do backend), caixas casadas por "
              f"IoU ≥ {IOU_CASAR:g}. Contorno tracejado = acerto.\n"
              f"Real {NADA}: detecção onde não há objeto anotado. Previsto {NADA}: objeto anotado "
              f"que o modelo não detectou. {NADA} × {NADA}: imagem sem objeto e sem detecção "
              "(conta imagens, não caixas).")
    figura, arquivo_json = BASES[base]
    desenhar(paineis, treino / figura, rodape, vazias)
    registro = {
        "gerado_em": datetime.now().astimezone().isoformat(timespec="seconds"),
        "base": base, "imagens": len(verdade), "confianca": confianca, "iou": IOU_CASAR,
        "modelos": [{"titulo": titulo, "peso": str(peso), **resumo(c, vazias),
                     "por_material": {m: {"certos": a, "objetos": n}
                                      for m, (a, n) in por_material(c).items()},
                     "matriz": [{"real": r, "previsto": p, "n": n}
                                for (r, p), n in sorted(c.items())]}
                    for (titulo, peso), (_, c) in zip(modelos, paineis)],
    }
    (treino / arquivo_json).write_text(
        json.dumps(registro, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    largura = max(len(m["titulo"]) for m in registro["modelos"])
    for m in registro["modelos"]:
        materiais = "  ".join(f"{NOMES.get(k, k)} {v['certos']}/{v['objetos']}"
                              for k, v in m["por_material"].items())
        print(f"{m['titulo']:<{largura}}  {m['certos']}/{m['objetos']} com o material certo"
              f"  ({materiais})")
    print(f"Matriz: {treino / figura}")
    return registro


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Matriz de confusão por material de um treino, no teste.txt atual "
                    "ou, com --legado, nas fotos da equipe.")
    parser.add_argument("treino", type=Path, help="pasta do treino (<saida>/treinos/<nome>)")
    parser.add_argument("--saida", type=Path,
                        help="diretório da anotação (padrão: o avô da pasta do treino)")
    parser.add_argument("--confianca", type=float,
                        help="confiança mínima (padrão: a do backend/config.json)")
    parser.add_argument("--comparar", type=Path, nargs="+",
                        help="pesos (.pt) ou pastas de treino para pôr ao lado (padrão: o "
                             "de partida, do treino.json)")
    parser.add_argument("--legado", action="store_true",
                        help="avalia nas validações das fotos da equipe (legado/database, "
                             "4 cenários, fora da esteira) em vez do teste.txt; grava "
                             "matriz_confusao_materiais_legado.png e matriz_materiais_legado.json")
    parser.add_argument("--dispositivo", default=None, help="0 ou cpu (padrão: a GPU, se houver)")
    args = parser.parse_args(argv)
    saida = args.saida or args.treino.resolve().parent.parent
    if not formato.existe(saida):
        parser.error(f"{formato.caminho_banco(saida)} não existe; passe --saida")
    for caminho in args.comparar or []:
        if not resolver_peso(caminho)[1].is_file():
            parser.error(f"{caminho} não é um .pt nem uma pasta de treino com weights/best.pt")
    gerar(args.treino, saida, args.confianca, args.comparar, args.dispositivo,
          "legado" if args.legado else "teste")


if __name__ == "__main__":
    try:
        main()
    except ValueError as erro:
        sys.exit(f"Erro: {erro}")
