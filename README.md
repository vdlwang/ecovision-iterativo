# EcoVision - Sistema Inteligente de Reciclagem

Esteira de triagem de resíduos guiada por visão computacional. Uma webcam filma a esteira, um modelo YOLOv8 identifica o material de cada objeto (plástico, metal, vidro ou papel) e um ESP32 move um servo que desvia o objeto para a saída correta.

<!-- IMAGEM (destaque): foto ou GIF da esteira montada em funcionamento, com um objeto sendo desviado pelo servo. Sugestão: docs/img/esteira.jpg ou docs/img/esteira.gif (GIF curto, < 5 MB). -->

> **Origem:** o EcoVision (também chamado CyberReciclagem) foi o TCC de Engenharia de Computação da Poli-USP (2025) de **Vitor Santos** e **Nathan Santos**. Este repositório dá continuidade ao projeto a partir da versão final do TCC (`vitor-scosta/Ecovision@d6f5181`), com correções e novas funcionalidades. A versão preliminar (`vitor-scosta/tcc-testes`) fica em [`legado/`](https://github.com/vdlwang/ecovision-iterativo/tree/main/legado). O histórico de ambas foi preservado, e o que mudou desde a tese está no [CHANGELOG](CHANGELOG.md).

**Código:** [github.com/vdlwang/ecovision-iterativo](https://github.com/vdlwang/ecovision-iterativo)

## Como funciona

O backend lê a câmera, roda o YOLO e rastreia cada objeto. Quando o centro de um objeto cruza uma faixa horizontal do quadro (ROI), o backend envia ao ESP32 o ângulo configurado para aquele material, e o servo desvia o objeto. Ao mesmo tempo, transmite os quadros e as detecções por WebSocket para a interface web, onde se acompanha a esteira e se ajustam ângulos, confiança e câmera.

![Arquitetura do backend: threads de câmera, YOLO e serial, servidor WebSocket e captura de quadros](docs/diagrams/backend-arquitetura.png)

<!-- IMAGEM: captura de tela do painel Monitor no navegador, com o vídeo da esteira, as caixas de detecção e os cartões de foco/exposição. Sugestão: docs/img/monitor.png. -->

| Parte | Função | Documentação |
|-------|--------|--------------|
| [`backend/`](https://github.com/vdlwang/ecovision-iterativo/tree/main/backend) | Python: câmera, YOLO, rastreamento, WebSocket e serial | [backend](backend/README.md) |
| [`frontend/`](https://github.com/vdlwang/ecovision-iterativo/tree/main/frontend) | Interface web (React + Vite) | [frontend](frontend/README.md) |
| [`firmware/`](https://github.com/vdlwang/ecovision-iterativo/tree/main/firmware) | ESP32 (PlatformIO): servo e motores da esteira | [firmware](firmware/README.md) |
| [`yolo_models/`](https://github.com/vdlwang/ecovision-iterativo/tree/main/yolo_models) | Pesos do YOLOv8 (TACO e ajustes finos da equipe) | [modelos](yolo_models/README.md) |
| [`anotacao/`](https://github.com/vdlwang/ecovision-iterativo/tree/main/anotacao) | Anotação assistida das imagens da esteira e retreino | [anotação](anotacao/README.md) |
| [`docs/diagrams/`](https://github.com/vdlwang/ecovision-iterativo/tree/main/docs/diagrams) | Diagramas (draw.io e PlantUML) | |
| [`legado/`](https://github.com/vdlwang/ecovision-iterativo/tree/main/legado) | Versão preliminar do TCC: scripts, fotos, middleware, maquete | [legado](legado/README.md) |

<!-- IMAGEM: foto da eletrônica montada (ESP32, ponte H L298N, servo MG996R), de preferência com as ligações visíveis. Sugestão: docs/img/eletronica.jpg. Alternativa: esquema de ligação (Fritzing ou draw.io) com os pinos de firmware/README.md. -->

## Próximos passos: melhorar o detector com as imagens da esteira

O modelo atual foi ajustado com poucas fotos da equipe. O objetivo deste repositório é fechar o ciclo: capturar imagens da própria esteira, anotá-las com três modelos de famílias diferentes, aceitar só o que os três concordam (voto 3oo3), revisar o resto à mão e usar a base resultante para retreinar e avaliar o YOLO. O plano completo e o estado de cada tarefa estão em [OBJETIVO](OBJETIVO.md).

![Ciclo de captura, anotação por voto, revisão humana, treino e avaliação do YOLO](docs/diagrams/diagrama_v3.png)

<!-- IMAGEM: exemplo de anotação, a mesma imagem da esteira com as caixas dos três anotadores lado a lado e o resultado do voto. Pode ser gerada com anotacao/visualizar.py. Sugestão: docs/img/voto.png. -->

## Requisitos

- **Python 3.12+** (as versões fixadas em `backend/requirements.txt` foram testadas com o 3.14)
- **Node.js 18+** e npm
- **PlatformIO** (CLI ou extensão do VS Code), para gravar o firmware
- **Hardware:** webcam (testado com a Logitech C920), ESP32 DevKit, servo MG996R, ponte H L298N e os motores DC da esteira

## Instalação

```bash
git clone https://github.com/vdlwang/ecovision-iterativo.git
cd ecovision-iterativo

# Backend e anotação: um venv só, na raiz
python -m venv .venv
source .venv/bin/activate         # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt          # + -r anotacao/requirements.txt para a anotação
pip cache purge                   # opcional: o torch com CUDA deixa ~3 GB no cache do pip

# Frontend
cd frontend && npm install && cd ..

# Firmware (com o ESP32 conectado)
cd firmware && pio run -t upload && cd ..
```

## Execução

Ajuste `serial_port` em `backend/config.json` (`COM8` por padrão; no Linux, algo como `/dev/ttyUSB0`). O arquivo não é versionado: é criado com os valores padrão na primeira execução do backend. Os demais campos estão na [documentação do backend](backend/README.md).

```bash
./run.sh                                  # Windows: run.bat
```

Ou manualmente, em dois terminais:

```bash
python backend/ecovision_local_modf.py    # backend: WebSocket em ws://localhost:8765
cd frontend && npm run dev                # interface em http://localhost:5173
```

Sem a porta serial disponível, o backend continua em modo demonstração (detecta e transmite, mas não aciona nada) e tenta reabri-la a cada 5 s.

Para testar só a comunicação com o ESP32: `python backend/testes_serial.py`.

## Limitações conhecidas

- **O acionamento não acompanha a posição do objeto:** a esteira não para, e o servo fica 5 s em posição. Cada objeto é rastreado e dispara uma vez ao cruzar a faixa, mas os que cruzam nesse intervalo não são separados (o log avisa).
- **Exposição automática por padrão:** a esteira tem luz fixa (luminária USB sobre ela), mas a câmera abre com exposição, ganho e balanço de branco automáticos, e a imagem muda com o que passa na esteira. Trave a exposição pelo Monitor (fica no `config.json`): a captura por objeto novo depende dela. Falta refazer a calibração da câmera com a luz ([plano de captura](backend/PLANO-CAPTURA.md), 6b).
- **O login é simulado:** não há autenticação real.

Problemas fora do código (dados do ajuste fino, montagem, tamanho do repositório) estão em [PROBLEMAS](PROBLEMAS.md).

## Licença

MIT, conforme declarado pelos autores originais.
