"""
Retreino (fine-tuning) de um YOLO sobre a base anotada (T12 do OBJETIVO.md).

Recebe o peso de partida e a saída do importar.py/anotar.py (o diretório com
anotacoes.sqlite). Antes de treinar, refaz do banco os arquivos que o
Ultralytics lê (labels/, treino.txt, teste.txt e data.yaml) e confere que as
duas listas têm imagens: sem imagem de teste revisada não há validação, e o
treino não roda, de propósito (decisão do saida.py).

O treino é o padrão do Ultralytics, com os poucos parâmetros abaixo. Os
resultados vão para <saida>/treinos/<nome>/ (weights/best.pt, gráficos e
args.yaml), mais treino.json com o peso de partida (e o SHA-256 dele), as
versões e quantas imagens havia em cada lista (RNF07).

Uso:
    python anotacao/treinar.py yolo_models/taco/best.pt anotacoes
    python anotacao/treinar.py yolo11s.pt anotacoes --epocas 150 --lote 8 --nome coco-s
"""

import argparse
import hashlib
import json
import platform
import sys
from datetime import datetime
from pathlib import Path

import saida as formato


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


def sha256(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def ler_argumentos(argv=None):
    parser = argparse.ArgumentParser(description="Retreina um YOLO sobre a base anotada.")
    parser.add_argument("modelo", type=Path, help="peso de partida (.pt), ex.: yolo_models/taco/best.pt")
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
                        help="pasta em <saida>/treinos/ (padrão: <modelo>-<data e hora>)")
    parser.add_argument("--semente", type=int, default=0, help="semente (padrão: 0)")
    args = parser.parse_args(argv)
    if not args.modelo.is_file():
        parser.error(f"{args.modelo} não existe")
    if not formato.existe(args.saida):
        parser.error(f"{formato.caminho_banco(args.saida)} não existe: importe e anote antes")
    if args.epocas < 1 or args.lado < 32 or args.lado % 32:
        parser.error("--epocas tem de ser positivo, e --lado, múltiplo de 32")
    args.nome = args.nome or f"{args.modelo.stem}-{datetime.now():%Y%m%d-%H%M%S}"
    return args


def main(argv=None):
    args = ler_argumentos(argv)
    formato.exportar(args.saida)       # o banco vale: refaz labels/, listas e data.yaml
    n = conferir_listas(args.saida)
    print(f"Base: {n['treino']} imagem(ns) de treino, {n['teste']} de teste (validação)")

    import torch
    import ultralytics
    from ultralytics import YOLO

    modelo = YOLO(str(args.modelo))
    aviso = diferencas_classes(modelo.names, formato.nomes_classes(args.saida))
    if aviso:
        print(f"Aviso: {aviso}")

    projeto = (args.saida / "treinos").resolve()
    destino = projeto / args.nome
    if destino.exists():
        raise ValueError(f"{destino} já existe; escolha outro --nome")
    destino.mkdir(parents=True)
    registro = {
        "modelo": str(args.modelo), "modelo_sha256": sha256(args.modelo),
        "saida": str(args.saida.resolve()), "imagens": n,
        "parametros": {k: getattr(args, k) for k in
                       ("epocas", "paciencia", "lado", "lote", "dispositivo", "semente")},
        "versoes": {"ultralytics": ultralytics.__version__, "torch": torch.__version__,
                    "python": platform.python_version()},
        "inicio": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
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


if __name__ == "__main__":
    try:
        main()
    except ValueError as erro:
        sys.exit(f"Erro: {erro}")
