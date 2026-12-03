"""
Retreino (fine-tuning) de um YOLO sobre a base anotada (T12 do OBJETIVO.md).

Recebe o peso de partida e a saída do importar.py/anotar.py (o diretório com
anotacoes.sqlite). O peso é um arquivo .pt ou o nome de um peso oficial de
detecção da Ultralytics (yolo11s.pt, yolov8s.pt, yolo26s.pt...), pré-treinado
no COCO: este é baixado uma vez para yolo_models/coco/ (fora do git), à parte
de yolo_models/taco/, que tem arquivos de mesmo nome treinados no TACO. Um
caminho que existe vale antes do nome. Antes de treinar, refaz do banco os arquivos que o
Ultralytics lê (labels/, treino.txt, teste.txt e data.yaml) e confere que as
duas listas têm imagens: sem imagem de teste revisada não há validação, e o
treino não roda, de propósito (decisão do saida.py).

O treino é o padrão do Ultralytics, com os poucos parâmetros abaixo. Os
resultados vão para <saida>/treinos/<nome>/ (weights/best.pt, gráficos e
args.yaml), mais treino.json com o peso de partida (e o SHA-256 dele), as
versões e quantas imagens havia em cada lista (RNF07). Ao fim, gera a matriz
de confusão por material no teste (matriz_materiais.py), do novo e do peso
de partida.
Guarda também a base usada, porque a saída é refeita do banco a cada
exportação: treino.txt e teste.txt, os rótulos em rotulos.zip e o SHA-256
de cada imagem e de cada rótulo em base.json.

Uso:
    python anotacao/treinar.py yolo_models/taco/best.pt anotacoes
    python anotacao/treinar.py yolo11s.pt anotacoes      # baixa o yolo11s do COCO
"""

import argparse
import hashlib
import json
import platform
import sys
from datetime import datetime
from pathlib import Path

import saida as formato

DIR_COCO = Path(__file__).resolve().parents[1] / "yolo_models" / "coco"


def nome_oficial(texto):
    """True se texto é só o nome de um peso oficial de detecção da Ultralytics."""
    from ultralytics.utils.downloads import GITHUB_ASSETS_NAMES
    return (Path(texto).name == texto and texto in GITHUB_ASSETS_NAMES
            and texto.startswith("yolo") and not texto.startswith("yolo_nas"))


def resolver_modelo(texto, dir_coco=DIR_COCO):
    """
    (caminho do peso, oficial): o arquivo, se existe; senão, um peso oficial
    pelo nome, em dir_coco (baixado se ainda não está lá). ValueError se nenhum.
    """
    if Path(texto).is_file():
        return Path(texto), False
    if not nome_oficial(texto):
        raise ValueError(f"{texto} não existe, nem é o nome de um peso oficial de detecção da "
                         "Ultralytics (ex.: yolo11s.pt)")
    destino = Path(dir_coco) / texto
    if not destino.is_file():
        from ultralytics.utils.downloads import attempt_download_asset
        print(f"Baixando {texto} (COCO, Ultralytics) para {destino}")
        attempt_download_asset(destino)
        if not destino.is_file():
            raise ValueError(f"não consegui baixar {texto}")
    return destino, True


def contar(lista):
    """Linhas não vazias de uma lista do data.yaml (0 se não existe)."""
    if not lista.exists():
        return 0
    return sum(1 for linha in lista.read_text(encoding="utf-8").splitlines() if linha.strip())


def conferir_listas(saida):
    """{treino, teste}: quantas imagens; ValueError se alguma está vazia."""
    n = {conjunto: contar(Path(saida) / f"{conjunto}.txt") for conjunto in ("treino", "teste")}
    if not n["treino"]:
        raise ValueError("treino.txt vazio: nenhuma imagem de treino aprovada pelo voto ou "
                         "revisada (rode o votar.py e revise no revisar.py)")
    if not n["teste"]:
        raise ValueError("teste.txt vazio: revise ao menos uma imagem de teste no revisar.py; "
                         "a base de teste é a validação do treino")
    return n


def diferencas_classes(nomes_modelo, nomes_dados):
    """
    Texto do aviso se as classes do modelo não são as do data.yaml, ou None.
    Com outras classes o Ultralytics refaz a última camada: o treino roda,
    mas a cabeça de classificação parte do zero.
    """
    modelo = {int(i): n for i, n in dict(nomes_modelo).items()}
    if modelo == nomes_dados:
        return None
    if len(modelo) != len(nomes_dados):
        return (f"o modelo tem {len(modelo)} classes e a base, {len(nomes_dados)}: "
                "a camada de classes é refeita e parte do zero")
    trocadas = [i for i in nomes_dados if modelo.get(i) != nomes_dados[i]]
    return (f"{len(trocadas)} classe(s) com outro nome ou outro id no modelo (ex.: id "
            f"{trocadas[0]}: {modelo.get(trocadas[0])!r} no modelo, {nomes_dados[trocadas[0]]!r} "
            "na base): os ids da base valem, e o que o modelo sabia dessas classes se perde")


LISTAS_BASE = ("treino", "teste")


def ler_lista(arquivo):
    """Nomes das imagens de uma lista do data.yaml (./images/<nome> por linha)."""
    if not Path(arquivo).exists():
        return []
    return [Path(linha.strip()).name for linha in
            Path(arquivo).read_text(encoding="utf-8").splitlines() if linha.strip()]


def gravar_base(destino, saida, listas, extra=None):
    """
    Grava em destino/ a base de um treino, para ele se explicar sozinho
    depois (a saída é refeita do banco a cada exportação): treino.txt e
    teste.txt como o Ultralytics os leu, os rótulos em rotulos.zip
    (labels/<stem>.txt) e base.json com o SHA-256 de cada imagem e de cada
    rótulo. listas: {conjunto: [(nome da imagem, texto do rótulo ou None)]}.
    Devolve o resumo {conjunto: n, rotulos_sha256} que vai para o treino.json.
    """
    import zipfile
    destino, saida = Path(destino), Path(saida)
    registro = {"imagens": {}, **(extra or {})}
    with zipfile.ZipFile(destino / "rotulos.zip", "w", zipfile.ZIP_DEFLATED) as zip_:
        for conjunto, itens in listas.items():
            (destino / f"{conjunto}.txt").write_text(
                "".join(f"./images/{nome}\n" for nome, _ in itens), encoding="utf-8")
            registro["imagens"][conjunto] = []
            for nome, rotulo in itens:
                imagem = saida / "images" / nome
                item = {"imagem": nome,
                        "sha256": sha256(imagem) if imagem.is_file() else None}
                if rotulo is not None:
                    info = zipfile.ZipInfo(f"labels/{Path(nome).stem}.txt", (2026, 1, 1, 0, 0, 0))
                    zip_.writestr(info, rotulo)
                    item["rotulo_sha256"] = hashlib.sha256(rotulo.encode("utf-8")).hexdigest()
                registro["imagens"][conjunto].append(item)
    (destino / "base.json").write_text(json.dumps(registro, indent=2, ensure_ascii=False) + "\n",
                                       encoding="utf-8")
    return {**{c: len(i) for c, i in listas.items()},
            "rotulos_zip_sha256": sha256(destino / "rotulos.zip")}


def fotografar_base(destino, saida):
    """gravar_base com as listas e os rótulos exportados agora em saida/."""
    saida = Path(saida)
    listas = {}
    for conjunto in LISTAS_BASE:
        itens = []
        for nome in ler_lista(saida / f"{conjunto}.txt"):
            rotulo = saida / "labels" / f"{Path(nome).stem}.txt"
            itens.append((nome, rotulo.read_text(encoding="utf-8") if rotulo.exists() else None))
        listas[conjunto] = itens
    return gravar_base(destino, saida, listas)


def sha256(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def ler_argumentos(argv=None):
    parser = argparse.ArgumentParser(description="Retreina um YOLO sobre a base anotada.")
    parser.add_argument("modelo", help="peso de partida: um .pt (ex.: yolo_models/taco/best.pt) ou "
                        "o nome de um peso oficial do COCO, baixado se preciso (ex.: yolo11s.pt)")
    parser.add_argument("saida", type=Path, help="diretório da anotação (com anotacoes.sqlite)")
    parser.add_argument("--epocas", type=int, default=100, help="épocas (padrão: 100)")
    parser.add_argument("--paciencia", type=int, default=30,
                        help="para depois de tantas épocas sem melhorar na validação (padrão: 30)")
    parser.add_argument("--lado", type=int, default=640, help="lado da imagem no treino (padrão: 640)")
    parser.add_argument("--lote", type=int, default=16,
                        help="imagens por lote; -1 escolhe pela memória da GPU (padrão: 16)")
    parser.add_argument("--dispositivo", default=None,
                        help="0, 0,1 ou cpu (padrão: a GPU, se houver)")
    parser.add_argument("--nome", default=None,
                        help="pasta em <saida>/treinos/ (padrão: <modelo>-<data e hora>, "
                        "com coco- antes num peso oficial)")
    parser.add_argument("--semente", type=int, default=0, help="semente (padrão: 0)")
    parser.add_argument("--sem-matriz", action="store_true",
                        help="não gera a matriz de confusão por material ao fim "
                             "(matriz_materiais.py)")
    args = parser.parse_args(argv)
    if not Path(args.modelo).is_file() and not nome_oficial(args.modelo):
        parser.error(f"{args.modelo} não existe, nem é o nome de um peso oficial da Ultralytics")
    if not formato.existe(args.saida):
        parser.error(f"{formato.caminho_banco(args.saida)} não existe: importe e anote antes")
    if args.epocas < 1 or args.lado < 32 or args.lado % 32:
        parser.error("--epocas tem de ser positivo, e --lado, múltiplo de 32")
    return args


def main(argv=None):
    args = ler_argumentos(argv)
    formato.exportar(args.saida)       # o banco vale: refaz labels/, listas e data.yaml
    n = conferir_listas(args.saida)
    print(f"Base: {n['treino']} imagem(ns) de treino, {n['teste']} de teste (validação)")

    import torch
    import ultralytics
    from ultralytics import YOLO

    caminho, oficial = resolver_modelo(args.modelo)
    args.nome = args.nome or (f"{'coco-' if oficial else ''}{caminho.stem}-"
                              f"{datetime.now():%Y%m%d-%H%M%S}")
    modelo = YOLO(str(caminho))
    aviso = diferencas_classes(modelo.names, formato.nomes_classes(args.saida))
    if aviso:
        print(f"Aviso: {aviso}")

    projeto = (args.saida / "treinos").resolve()
    destino = projeto / args.nome
    if destino.exists():
        raise ValueError(f"{destino} já existe; escolha outro --nome")
    destino.mkdir(parents=True)
    registro = {
        "modelo": str(caminho), "modelo_oficial": oficial, "modelo_sha256": sha256(caminho),
        "saida": str(args.saida.resolve()), "imagens": n,
        "parametros": {k: getattr(args, k) for k in
                       ("epocas", "paciencia", "lado", "lote", "dispositivo", "semente")},
        "versoes": {"ultralytics": ultralytics.__version__, "torch": torch.__version__,
                    "python": platform.python_version()},
        "inicio": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    registro["base"] = fotografar_base(destino, args.saida)
    (destino / "treino.json").write_text(json.dumps(registro, indent=2, ensure_ascii=False) + "\n",
                                         encoding="utf-8")

    modelo.train(data=str((args.saida / "data.yaml").resolve()), epochs=args.epocas,
                 patience=args.paciencia, imgsz=args.lado, batch=args.lote,
                 device=args.dispositivo, seed=args.semente, deterministic=True,
                 project=str(projeto), name=args.nome, exist_ok=True)

    registro["fim"] = datetime.now().astimezone().isoformat(timespec="seconds")
    (destino / "treino.json").write_text(json.dumps(registro, indent=2, ensure_ascii=False) + "\n",
                                         encoding="utf-8")
    print(f"Pesos: {destino / 'weights' / 'best.pt'}")
    if not args.sem_matriz:
        import matriz_materiais
        matriz_materiais.gerar(destino, args.saida, dispositivo=args.dispositivo)


if __name__ == "__main__":
    try:
        main()
    except ValueError as erro:
        sys.exit(f"Erro: {erro}")
