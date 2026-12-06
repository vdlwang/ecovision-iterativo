"""
Lógica de detecção sem dependências de hardware nem do YOLO: mapeamento
TACO -> material, filtro das caixas e decisão de disparar o servo.
Testada em backend/tests/.

O disparo é por objeto (T15): o YOLO roda com rastreamento (ByteTrack), cada
caixa traz o ID da trilha, e DisparosPorTrilha dispara o servo uma vez por
trilha, quando o centro dela está na faixa de acionamento ou a atravessou
desde o quadro anterior, com o material votado ao longo da trilha. A faixa
fica no eixo em que a esteira corre no quadro (`roi_eixo`): "y", faixa
horizontal `roi_y_min`..`roi_y_max` (fração da altura, como na tese), ou "x",
faixa vertical `roi_x_min`..`roi_x_max` (fração da largura).

Cada trilha que termina (esquecida ou com a câmera fechada) vira
um registro em `encerradas` (registro_da_trilha), com a decisão tomada sobre
ela; o backend o grava no registro de execução (registro.py).
"""

# Trilha não vista há mais que isto é esquecida (s)
ESQUECER_TRILHA_S = 5.0
# Um ID novo que aparece até REIDENTIFICAR_S depois de uma trilha disparada
# sumir, sobrepondo a última caixa dela (IoU >= IOU_REIDENTIFICAR), é tido
# como o mesmo objeto (o rastreador o perdeu e o achou de novo com outro ID)
REIDENTIFICAR_S = 1.0
IOU_REIDENTIFICAR = 0.3

# ==== Mapeamento TACO -> material genérico ====
PLASTIC = "plastic"
METAL   = "metal"
GLASS   = "glass"
PAPER   = "paper"
OTHER   = "other"  # opcional

# Dicionário: nome da classe TACO (lowercase) -> grupo de material
taco_to_material = {
    # --- Metal ---
    "aluminium foil": METAL,
    "battery": METAL,
    "aluminium blister pack": METAL,
    "metal bottle cap": METAL,
    "food can": METAL,
    "aerosol": METAL,
    "drink can": METAL,
    "metal lid": METAL,
    "scrap metal": METAL,
    "pop tab": METAL,

    # --- Glass ---
    "glass bottle": GLASS,
    "broken glass": GLASS,
    "glass cup": GLASS,
    "glass jar": GLASS,

    # --- Paper / papel ---
    "toilet tube": PAPER,
    "other carton": PAPER,
    "egg carton": PAPER,
    "drink carton": PAPER,          # Tetrapak: aqui tratado como papel
    "corrugated carton": PAPER,
    "meal carton": PAPER,
    "pizza box": PAPER,
    "paper cup": PAPER,
    "magazine paper": PAPER,
    "tissues": PAPER,
    "wrapping paper": PAPER,
    "normal paper": PAPER,
    "paper bag": PAPER,
    "plastified paper bag": PAPER,
    "paper straw": PAPER,

    # --- Plastic / plástico ---
    "other plastic bottle": PLASTIC,
    "clear plastic bottle": PLASTIC,
    "plastic bottle cap": PLASTIC,
    "disposable plastic cup": PLASTIC,
    "foam cup": PLASTIC,             # isopor
    "other plastic cup": PLASTIC,
    "plastic lid": PLASTIC,
    "other plastic": PLASTIC,
    "plastic film": PLASTIC,
    "six pack rings": PLASTIC,
    "garbage bag": PLASTIC,
    "other plastic wrapper": PLASTIC,
    "single-use carrier bag": PLASTIC,
    "polypropylene bag": PLASTIC,
    "crisp packet": PLASTIC,         # embalagem metalizada
    "spread tub": PLASTIC,
    "tupperware": PLASTIC,
    "disposable food container": PLASTIC,
    "foam food container": PLASTIC,
    "other plastic container": PLASTIC,
    "plastic gloves": PLASTIC,
    "plastic utensils": PLASTIC,
    "squeezable tube": PLASTIC,
    "plastic straw": PLASTIC,
    "styrofoam piece": PLASTIC,
    "rope & strings": PLASTIC,       # assumindo corda sintética

    # --- Outros / não mapeados nos 4 grupos ---
    "food waste": OTHER,
    "shoe": OTHER,
    "unlabeled litter": OTHER,
    "cigarette": OTHER,
    "carded blister pack": OTHER,    # cartão + bolha plástica: material misto
}

def map_taco_to_material(class_name: str) -> str:
    """
    Recebe o nome da classe TACO (como vem do YOLO) e
    devolve 'plastic', 'metal', 'glass', 'paper' ou 'other'.
    """
    key = class_name.strip().lower()
    return taco_to_material.get(key, OTHER)

def deteccoes_do_quadro(names, cls_ids, confs, xyxy, conf_minima, ids=None):
    """
    Converte as caixas de um quadro do YOLO em detecções
    {class, material, confidence, bbox, id}, descartando as abaixo de
    conf_minima. id é o da trilha do rastreador (None sem rastreamento).
    """
    if ids is None:
        ids = [None] * len(confs)
    detections = []
    for cls_id, conf, (x1, y1, x2, y2), id_trilha in zip(cls_ids, confs, xyxy, ids):
        confidence = float(conf)
        if confidence < conf_minima:
            continue
        class_name = names[int(cls_id)].lower()
        detections.append({
            'class': class_name,
            'material': map_taco_to_material(class_name),
            'confidence': confidence,
            'bbox': [float(x1), float(y1), float(x2), float(y2)],
            'id': None if id_trilha is None else int(id_trilha),
        })
    return detections

def iou(a, b):
    """Interseção sobre união de duas caixas [x1, y1, x2, y2]."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    uniao = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / uniao if uniao > 0 else 0.0


def material_votado(votos):
    """Material com a maior soma de confiança na trilha, sem contar 'other'; None se só há 'other'."""
    validos = {m: v for m, v in votos.items() if m != OTHER}
    if not validos:
        return None
    return max(validos, key=validos.get)


EIXOS_FAIXA = ("x", "y")


def faixa_de_acionamento(config):
    """Eixo ("x" ou "y") e limites (frações) da faixa; sem roi_eixo, "y" (a tese)."""
    eixo = config.get('roi_eixo', 'y')
    if eixo not in EIXOS_FAIXA:
        raise ValueError(f"roi_eixo deve ser 'x' ou 'y', não {eixo!r}")
    return eixo, config[f'roi_{eixo}_min'], config[f'roi_{eixo}_max']


def posicao_no_eixo(bbox, largura, altura, eixo):
    """Centro da caixa no eixo da faixa, em fração da largura (x) ou da altura (y)."""
    x1, y1, x2, y2 = bbox
    if eixo == "x":
        return (x1 + x2) / 2.0 / largura
    return (y1 + y2) / 2.0 / altura


def cruzou_a_faixa(pos_anterior, pos, config):
    """
    O centro (fração, no eixo da faixa) está na faixa ou a atravessou desde o
    quadro anterior, em qualquer sentido: a 12 fps, um objeto rápido pode pular a faixa.
    """
    _, minimo, maximo = faixa_de_acionamento(config)
    baixo, alto = (pos, pos) if pos_anterior is None else sorted((pos_anterior, pos))
    return baixo <= maximo and alto >= minimo


class DisparosPorTrilha:
    """
    Decide o disparo do servo por objeto rastreado: uma vez por trilha, quando
    ela cruza a faixa de acionamento, com o material votado (soma das
    confianças por material em todos os quadros da trilha). Ocupado (servo
    em ação) não dispara: a trilha que cruza a faixa ocupada ainda dispara se
    estiver dentro dela quando o servo liberar (como antes do T15); se não,
    vai para `perdidas_ocupado` ao sair da faixa (ou ao ser esquecida, se
    sumir dentro dela), uma vez. Detecção sem ID é ignorada.
    """

    def __init__(self):
        self.trilhas = {}
        self.perdidas_ocupado = []  # IDs esquecidos que cruzaram a faixa com o servo ocupado
        self.encerradas = []  # registros das trilhas terminadas (registro_da_trilha), a gravar

    def reiniciar(self, agora):
        """Câmera reaberta: o rastreador recomeça os IDs."""
        self.encerrar_todas(agora)

    def encerrar_todas(self, agora):
        """Termina todas as trilhas (câmera fechada), registrando cada uma."""
        for id_trilha in list(self.trilhas):
            self._encerrar(id_trilha, agora)

    def _nova(self, id_trilha, bbox, agora):
        trilha = {"votos": {}, "disparada": False, "pos": None, "caixa": bbox,
                  "visto": agora, "cruzou_ocupado": False, "avisada": False, "herdou": None,
                  # Para o registro: classes (soma das confianças), quadros, disparo
                  "inicio": agora, "quadros": 0, "classes": {}, "conf_soma": 0.0,
                  "conf_max": 0.0, "cruzou": False, "disparo": None}
        # Mesmo objeto com ID novo: herda o disparo da trilha que sumiu
        for id_antigo, antiga in self.trilhas.items():
            if (antiga["disparada"] and antiga["visto"] < agora
                    and agora - antiga["visto"] <= REIDENTIFICAR_S
                    and iou(antiga["caixa"], bbox) >= IOU_REIDENTIFICAR):
                trilha["disparada"] = True
                trilha["herdou"] = id_antigo
                break
        self.trilhas[id_trilha] = trilha
        return trilha

    def quadro(self, deteccoes, largura, altura, config, agora, ocupado):
        """
        Atualiza as trilhas com as detecções do quadro e devolve o disparo
        ({id, material, angulo, votos}) ou None. No máximo um por quadro: o
        servo é um só, e o disparo deixa o sistema ocupado.
        """
        disparo = None
        eixo, _, _ = faixa_de_acionamento(config)
        for det in deteccoes:
            id_trilha = det.get('id')
            if id_trilha is None:
                continue
            trilha = self.trilhas.get(id_trilha) or self._nova(id_trilha, det['bbox'], agora)
            trilha["votos"][det['material']] = trilha["votos"].get(det['material'], 0.0) + det['confidence']
            trilha["classes"][det['class']] = trilha["classes"].get(det['class'], 0.0) + det['confidence']
            trilha["quadros"] += 1
            trilha["conf_soma"] += det['confidence']
            trilha["conf_max"] = max(trilha["conf_max"], det['confidence'])
            pos = posicao_no_eixo(det['bbox'], largura, altura, eixo)
            # Depois de cruzar com o servo ocupado, só dispara ainda dentro da
            # faixa (não pelo intervalo desde o quadro anterior, que já a tocava)
            cruzou = cruzou_a_faixa(None if trilha["cruzou_ocupado"] else trilha["pos"], pos, config)
            trilha.update(pos=pos, caixa=det['bbox'], visto=agora)
            if (trilha["cruzou_ocupado"] and not trilha["disparada"] and not trilha["avisada"]
                    and not cruzou_a_faixa(None, pos, config)):
                # Passou da faixa sem disparar: não será separado
                trilha["avisada"] = True
                self.perdidas_ocupado.append(id_trilha)
            if not cruzou or trilha["disparada"]:
                continue
            trilha["cruzou"] = True
            material = material_votado(trilha["votos"])
            angulo = config['class_to_angle'].get(material) if material else None
            if angulo is None:
                continue
            if ocupado or disparo is not None:
                trilha["cruzou_ocupado"] = True
                continue
            trilha["disparada"] = True
            disparo = {"id": id_trilha, "material": material, "angulo": angulo,
                       "votos": dict(trilha["votos"])}
            trilha["disparo"] = {"instante": agora, "material": material, "angulo": angulo}
        self._esquecer(agora)
        return disparo

    def _esquecer(self, agora):
        for id_trilha in [i for i, t in self.trilhas.items() if agora - t["visto"] > ESQUECER_TRILHA_S]:
            self._encerrar(id_trilha, agora)

    def _encerrar(self, id_trilha, agora):
        trilha = self.trilhas.pop(id_trilha)
        if trilha["cruzou_ocupado"] and not trilha["disparada"] and not trilha["avisada"]:
            self.perdidas_ocupado.append(id_trilha)
        self.encerradas.append(registro_da_trilha(id_trilha, trilha))


def decisao_da_trilha(trilha):
    """
    O que foi decidido sobre a trilha:
    - disparou: o servo foi acionado para ela;
    - reidentificada: ID novo do mesmo objeto, que herdou o disparo de outra trilha;
    - perdida_servo_ocupado: cruzou a faixa com o servo ocupado e não foi separada;
    - sem_material: cruzou a faixa, mas o material votado é other ou não tem ângulo;
    - nao_cruzou: não chegou à faixa (sumiu antes, ou foi vista só fora dela).
    """
    if trilha["disparo"] is not None:
        return "disparou"
    if trilha["herdou"] is not None:
        return "reidentificada"
    if trilha["cruzou_ocupado"]:
        return "perdida_servo_ocupado"
    if trilha["cruzou"]:
        return "sem_material"
    return "nao_cruzou"


def registro_da_trilha(id_trilha, trilha):
    """
    Registro de uma trilha terminada: id, classe e material votados (soma das
    confianças, como no disparo), confiança média e máxima, instantes (s desde
    a época, os de time.time()), decisão e, se disparou, material e ângulo enviados.
    """
    classe = max(trilha["classes"], key=trilha["classes"].get) if trilha["classes"] else None
    quadros = trilha["quadros"]
    return {
        "id": id_trilha,
        "classe": classe,
        "material": material_votado(trilha["votos"]) or OTHER,
        "confianca_media": round(trilha["conf_soma"] / quadros, 4) if quadros else None,
        "confianca_max": round(trilha["conf_max"], 4),
        "quadros": quadros,
        "inicio": trilha["inicio"],
        "fim": trilha["visto"],
        "decisao": decisao_da_trilha(trilha),
        "disparo": trilha["disparo"],
        "herdou": trilha["herdou"],
        "classes": {c: round(v, 4) for c, v in trilha["classes"].items()},
        "votos": {m: round(v, 4) for m, v in trilha["votos"].items()},
    }
