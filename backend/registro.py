"""
Registro de execução: um arquivo JSONL por execução do backend, em
registros/<horário UTC de início>.jsonl, com uma linha por evento:

- "inicio": horário, configuração que pesa na decisão (confiança, faixa,
  ângulos, tempo do servo, rastreador);
- "modelo": a versão do modelo carregado (caminho, SHA-256, tamanho, data do
  arquivo e o que o checkpoint guarda: data, versão do Ultralytics, época);
- "camera": câmera (re)aberta; os IDs das trilhas recomeçam depois dela;
- "trilha": um objeto rastreado que terminou (deteccao.registro_da_trilha),
  com id, classe, material, confiança, horários e a decisão de acionamento;
- "confianca": o limiar mudou pelo Monitor.

Toda linha leva "horario" (ISO 8601 em UTC) e "evento"; os instantes da
trilha (inicio, fim, disparo) também vão em ISO. A gravação é síncrona e com
trava (a thread do YOLO e o handler do WebSocket escrevem): são poucas linhas
por segundo, uma por objeto.
"""

import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

log = logging.getLogger("ecovision")


def iso(instante):
    """Instante (s desde a época, de time.time()) em ISO 8601 UTC, com milissegundos."""
    return datetime.fromtimestamp(instante, timezone.utc).isoformat(timespec="milliseconds")


def sha256(caminho, bloco=1 << 20):
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        while dados := f.read(bloco):
            h.update(dados)
    return h.hexdigest()


def info_modelo(caminho_config, caminho, ckpt=None, nomes=None):
    """
    Versão do modelo: o caminho do config.json, o resolvido, SHA-256 (o que
    identifica o arquivo: o nome best.pt se repete entre fine-tunings),
    tamanho e data do arquivo, e do checkpoint (dict do Ultralytics) a data,
    a versão do Ultralytics e a época, quando houver.
    """
    caminho = Path(caminho)
    stat = caminho.stat()
    info = {
        "model_path": str(caminho_config),
        "arquivo": str(caminho.resolve()),
        "sha256": sha256(caminho),
        "bytes": stat.st_size,
        "modificado": iso(stat.st_mtime),
    }
    if isinstance(ckpt, dict):
        for chave in ("date", "version", "epoch"):
            if ckpt.get(chave) is not None:
                info[chave] = ckpt[chave]
    if nomes is not None:
        info["num_classes"] = len(nomes)
    return info


class RegistroExecucao:
    """Um arquivo JSONL por execução; aberto na primeira linha gravada."""

    def __init__(self, pasta, agora=None):
        agora = datetime.now(timezone.utc) if agora is None else agora
        self.arquivo = Path(pasta) / (agora.strftime("%Y%m%dT%H%M%SZ") + ".jsonl")
        self.trava = Lock()
        self.falhou = False

    def evento(self, evento, instante, **dados):
        """Grava uma linha {horario, evento, **dados}; uma falha de disco só é avisada uma vez."""
        linha = json.dumps({"horario": iso(instante), "evento": evento, **dados},
                           ensure_ascii=False)
        with self.trava:
            try:
                self.arquivo.parent.mkdir(parents=True, exist_ok=True)
                with open(self.arquivo, "a", encoding="utf-8") as f:
                    f.write(linha + "\n")
            except OSError as e:
                if not self.falhou:
                    log.error("Registro de execução: não foi possível gravar em %s (%s)",
                              self.arquivo, e)
                self.falhou = True

    def trilha(self, registro):
        """Uma trilha terminada (deteccao.registro_da_trilha), com os instantes em ISO."""
        dados = dict(registro)
        dados["inicio"] = iso(dados["inicio"])
        dados["fim"] = iso(dados["fim"])
        if dados.get("disparo"):
            dados["disparo"] = {**dados["disparo"], "instante": iso(dados["disparo"]["instante"])}
        self.evento("trilha", registro["fim"], **dados)
