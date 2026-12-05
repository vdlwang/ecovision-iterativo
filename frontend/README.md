# Frontend - EcoVision

Interface web em React 18 + Vite para monitorar e configurar a esteira. Conversa com o backend por WebSocket em `ws://localhost:8765` (veja [`backend/README.md`](../backend/README.md)). Visão geral no [README principal](../README.md).

## Comandos

```bash
npm install
npm run dev       # http://localhost:5173
npm run build     # gera build/
npm run preview   # serve o build
```

As dependências estão fixadas no `package.json` e no `package-lock.json`. Não há checagem de tipos: o Vite só transpila o TypeScript.

O código veio de um export do Figma. Os componentes importam pacotes com versão no nome (`lucide-react@0.487.0`, `sonner@2.0.3`...), e os aliases em `vite.config.ts` resolvem esses nomes. Mantenha os aliases ao adicionar ou atualizar pacotes. `src/index.css` é Tailwind já compilado.

O endereço do backend fica em `src/config.ts` (`BACKEND_WS_URL`, padrão `ws://localhost:8765`), usado por todos os painéis, que dividem uma única conexão. Para abrir a interface de outra máquina, troque o endereço ali e faça o backend escutar fora do `localhost` (hoje ele só aceita conexões locais, em `websockets.serve` do `ecovision_local_modf.py`).

## Uso da interface

**Login:** "Google" e "Modo Demo" são simulados. Ambos só gravam um marcador no `localStorage`.

**Monitor em Tempo Real:** vídeo da câmera com as caixas detectadas (a etiqueta começa pelo ID do objeto rastreado, `#id`), lista de detecções (o ícone vem do `material` que o backend manda, não do nome da classe), FPS (medido pelo backend a cada 1 s, não a média desde o início), botões para ligar e parar a esteira (ela começa parada: o backend não a liga sozinho), indicador de conexão com o backend e status do sistema: câmera e YOLO ativos quando chegaram frames nos últimos 3 s; ESP32 com a porta serial em uso, ou "Demo" quando o backend roda sem serial. O card **Captura (anotação)** liga e desliga a captura automática de quadros para a anotação (só enquanto o backend roda; ao reiniciar, volta a `captura.ativa`/`--capturar`), tem o botão **Capturar agora**, que grava o quadro atual (com um aviso do arquivo gravado), e mostra quantos quadros foram gravados nesta execução. Regras e pasta no [`backend/README.md`](../backend/README.md#captura-para-a-anotação-t4). O card **Foco da Câmera** mostra se o foco está automático ou fixo; **Travar** desliga o autofoco com a lente onde ele a deixou, **Automático** o religa, e o slider (0 a 250, a faixa da C920) põe o foco à mão. A mudança vale na hora e fica gravada no `config.json` (`camera.foco`); com vídeo ou URL como câmera, o card fica desabilitado. O card **Exposição da Câmera** funciona igual: **Travar** fixa a exposição e o ganho no nível em que o automático estava (o badge mostra os dois), **Automático** o religa, e o slider põe a exposição à mão (em 100 µs; só para nos valores que a C920 aceita: 5, 10, 20, 39, 78, 156, 312, 625, 1250, 2047) com o mesmo ganho; vai ao `camera.exposicao` e `camera.ganho`. Abaixo dele, o slider **Ganho** (0 a 255) põe o ganho à mão, só com a exposição manual: exposição curta (ex.: 39) evita o borrão do objeto andando, e o ganho clareia a imagem, com mais ruído. Com outro valor, a C920 ia a 156 enquanto o Monitor mostrava o pedido; por isso o slider e o Travar usam só a lista.

**Cancelas de Separação:** ângulo do servo para cada material (Plástico, Metal, Vidro, Papel). "Testar" move o servo para o ângulo escolhido, e "Salvar Configuração" grava `class_to_angle` em `backend/config.json`. Os ângulos passam a valer sem reiniciar o backend. Se o backend estiver desconectado, um aviso diz que nada foi salvo (antes, a interface dizia "salvo localmente" e gravava no navegador algo que ninguém lia); o mesmo vale para o painel Modelo.

**Configuração do Modelo:** modelo (os pesos TACO de `yolo_models/taco/`, com o `best.pt` como padrão; veja [`yolo_models/README.md`](../yolo_models/README.md)), confiança mínima, porta serial, baud rate e câmera (índice da webcam ou URL de stream, por exemplo `http://<ip>:8080/video` do app IP Webcam). "Salvar Configuração" grava no `backend/config.json`. A confiança passa a valer na hora; modelo, câmera, porta serial e baud rate só depois de **reiniciar o backend**. "Testar Conexão Serial" inverte o motor por 2 s e o devolve ao estado em que estava (com a esteira andando, ela para e volta a andar): serve só para conferir se o ESP32 responde. Como os botões do Monitor, exige a serial ativa. No Linux, cada webcam ocupa dois índices (o segundo é de metadados): use 0, 2, 4...

## Problemas conhecidos

Veja [Limitações conhecidas](../README.md#limitações-conhecidas) no README principal.

## Troubleshooting

**"Backend Offline":** confira se o backend está rodando e se a porta 8765 está livre (`python backend/test_connection.py`).

**Configurações só com o backend rodando:** os painéis Modelo e Cancelas leem e gravam o `backend/config.json` pelo backend. Offline, ficam desabilitados na barra lateral; se o backend cair com um deles aberto, a interface volta para o Monitor.

**Esteira só com o ESP32:** os botões Ligar/Parar do Monitor e "Testar Conexão Serial" ficam desabilitados com o backend offline ou em modo demo (sem porta serial). O backend tenta reabrir a porta a cada 5 s, e eles voltam sozinhos quando o ESP32 é reconectado.
