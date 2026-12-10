# sensores-ag — AG distribuído em ilhas para posicionamento de sensores

Trabalho prático de Computação Distribuída (Entregas 1 e 2).

Cada nó roda um Algoritmo Genético (modelo de ilhas) que posiciona 10 sensores em uma área 100x100, e ao mesmo tempo funciona como um sensor que envia leituras simuladas ao líder. O líder é eleito pelo algoritmo **Bully**. Ele consolida as migrações, guarda o melhor indivíduo global e registra as leituras ordenadas pelo **relógio de Lamport**. Toda a comunicação usa **gRPC**.

## Estrutura

```
sensores-ag/
  proto/sensores.proto   serviço NoService (EnviarLeitura, Heartbeat, Migrar, Eleicao, Coordenador)
  src/no.py              main: servidor gRPC, papel de líder e threads (sensor, AG, leituras)
  src/ag.py              população, torneio, cruzamento aritmético, mutação gaussiana, elitismo
  src/fitness.py         POIs (seed 42), estação base e função fitness
  src/lamport.py         relógio lógico e logs no formato [no=<id>][lamport=<ts>] <evento>
  src/eleicao.py         Bully + detector de falha por heartbeat
  src/cliente.py         chamadas gRPC com timeout de 2 s e retry com backoff
  src/config.py          parâmetros do problema, do AG e do sistema
  src/plot.py            desenha a melhor solução em resultados/solucao.png
  src/benchmark.py       compara execuções locais com 1, 2 e 3 nós
  tests/                 testes de fitness, Lamport, AG, nós e benchmark (pytest)
```

## Instalação

Requer Python 3.11+.

```bash
cd sensores-ag
python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows (PowerShell)
.venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

### Geração dos stubs gRPC

```bash
python -m grpc_tools.protoc -I proto --python_out=src --grpc_python_out=src proto/sensores.proto
```

Isso gera `src/sensores_pb2.py` e `src/sensores_pb2_grpc.py`. Se você esquecer esse passo, o nó gera os stubs sozinho na primeira execução.

### Testes

```bash
python -m pytest -q
```

## Análise de desempenho (Entrega 2)

O benchmark executa cada nó como um processo local, espera a eleição e usa as mesmas sementes e o mesmo número de gerações em todos os cenários. Ele compara 1, 2 e 3 nós; a execução com 1 nó é a linha de base em uma única máquina. Comando do experimento registrado em `evidencias/benchmark/`:

```bash
python src/benchmark.py --nos 1,2,3 --repeticoes 10 --geracoes 200 --semente 42 --fitness-alvo 0.82 --tempo-comum 1.5 --saida benchmark_resultados/experimento-final
```

Se as portas a partir de 50051 estiverem ocupadas, use `--porta-base 55051`. O timeout de cada repetição é 120 s (`--timeout`). Para um teste rápido antes do experimento completo:

```bash
python src/benchmark.py --nos 1 --repeticoes 1 --geracoes 20 --porta-base 55051 --timeout 30 --saida benchmark_resultados/smoke
```

### Métricas

- **Duração fim a fim:** do início dos processos até todos os nós concluírem, incluindo cerca de 1 s de eleição inicial. Medida com `time.perf_counter`, porque `time.monotonic` no Windows tem resolução de ~15,6 ms.
- **Melhor fitness final:** maior fitness entre as ilhas ao fim das gerações.
- **Fitness no mesmo tempo:** maior fitness entre as ilhas até o corte `--tempo-comum`, contado desde o início do cenário. Sem a opção, o corte é a menor duração válida; isso cai no fim de todas as execuções e não diferencia os cenários, por isso o corte deve ficar dentro da janela de evolução (veja `curvas.png`).
- **Tempo até o fitness-alvo:** primeiro instante em que alguma ilha atinge `--fitness-alvo`. A média considera só as repetições que atingiram o alvo; `execucoes_com_alvo` informa quantas foram.
- **Avaliações de fitness:** todas as chamadas da função fitness, incluindo a reavaliação dos indivíduos migrados.
- **Overhead de comunicação:** tentativas e falhas de RPC, bytes protobuf enviados/recebidos (payload serializado, sem framing do transporte) e tempo acumulado dentro das chamadas. O tempo acumulado soma chamadas concorrentes de vários nós.

### Artefatos

Cada repetição fica isolada em `benchmark_resultados/<experimento>/nos-<N>/repeticao-<R>/`, com logs dos nós, curva por geração e métricas por nó. Use um diretório novo a cada experimento: o programa recusa saídas não vazias para não apagar resultados anteriores. A raiz do experimento contém:

- `execucoes.csv`: uma linha por repetição;
- `resumo.csv` e `resumo.json`: médias e desvios-padrão amostrais por número de nós;
- `desempenho.png`: duração, fitness final, fitness no tempo comum, tempo até o alvo, avaliações e tempo de RPC;
- `curvas.png`: melhor fitness médio ao longo do tempo para cada número de nós.

`benchmark_resultados/` não é versionado; os arquivos agregados do experimento final foram copiados para `evidencias/benchmark/`.

### Resultados obtidos

AMD Ryzen 7 5700X3D (8 núcleos/16 threads), 32 GB de RAM, Windows 11, Python 3.12.10, todos os nós em localhost. 10 repetições por cenário (sementes 42 a 51), 200 gerações, população de 50 por ilha, alvo 0,82 e corte comum de 1,5 s. Média ± desvio-padrão:

| Nós | Duração (s) | Fitness final | Fitness em 1,5 s | Atingiram 0,82 | Avaliações | RPCs | Bytes (env.+rec.) | Tempo em RPC (s) |
|---|---|---|---|---|---|---|---|---|
| 1 | 2,677 ± 0,035 | 0,798 ± 0,044 | 0,756 ± 0,038 | 3/10 | 9.750 | 0 | 0 | 0,000 |
| 2 | 2,704 ± 0,021 | 0,807 ± 0,034 | 0,771 ± 0,018 | 3/10 | 19.500 | 24 | 35.284 | 0,217 |
| 3 | 2,741 ± 0,013 | 0,819 ± 0,033 | 0,780 ± 0,025 | 5/10 | 29.250 | 50 | 70.567 | 0,367 |

Nenhuma RPC falhou. Leitura dos resultados:

- O fitness final e o fitness em 1,5 s crescem com o número de nós, mas as diferenças ficam dentro de um desvio-padrão; com 10 repetições, é uma tendência, não um ganho estatisticamente comprovado.
- A duração cresce cerca de 2,4% de 1 para 3 nós. Esse é o custo da distribuição em localhost: três processos, migrações a cada 10 gerações e coleta final.
- O sistema não é *speedup* de uma mesma carga: cada ilha roda uma população completa, então 3 nós fazem 3 vezes mais avaliações no mesmo tempo. O ganho buscado é qualidade da solução no mesmo tempo de parede.
- Cerca de 1 s de cada execução é a espera pela eleição; a evolução ocorre entre ~1,3 s e ~2 s e o fitness estabiliza depois disso (`curvas.png`).
- Os números valem para uma única máquina. Em duas máquinas, a latência real da rede deve aumentar o tempo em RPC.

## Execução: 3 nós em localhost (portas 50051–50053)

Abra três terminais, todos dentro de `sensores-ag/` com o venv ativo:

```bash
# terminal 1 (--limpar apaga resultados/ de execuções anteriores)
python src/no.py --id 1 --port 50051 --peers 1:localhost:50051,2:localhost:50052,3:localhost:50053 --limpar

# terminal 2
python src/no.py --id 2 --port 50052 --peers 1:localhost:50051,2:localhost:50052,3:localhost:50053

# terminal 3
python src/no.py --id 3 --port 50053 --peers 1:localhost:50051,2:localhost:50052,3:localhost:50053
```

A lista `--peers` pode ser igual em todos os nós, porque cada nó ignora a própria entrada.

Opções extras:

| Opção | Padrão | Descrição |
|---|---|---|
| `--host` | `[::]` | endereço de escuta (todas as interfaces) |
| `--geracoes` | 200 | número de gerações do AG |
| `--atraso` | 0.25 | pausa entre gerações em segundos (200 gerações ≈ 50 s, para dar tempo de observar a demonstração) |
| `--semente` | aleatória | semente do AG (somada ao id do nó) |
| `--limpar` | — | apaga `resultados/` antes de iniciar |

## Execução: 2 máquinas na rede local

Exemplo com a máquina A em `192.168.0.10` e a máquina B em `192.168.0.11`. Use os IPs reais (`ipconfig` no Windows, `ip addr` no Linux) e libere a porta 50051 no firewall das duas máquinas.

```bash
# máquina A (192.168.0.10)
python src/no.py --id 1 --port 50051 --peers 1:192.168.0.10:50051,2:192.168.0.11:50051 --limpar

# máquina B (192.168.0.11)
python src/no.py --id 2 --port 50051 --peers 1:192.168.0.10:50051,2:192.168.0.11:50051 --limpar
```

Para incluir um terceiro nó, acrescente `3:<ip>:<porta>` ao `--peers` de todos os nós. Os arquivos de `resultados/` ficam na máquina do nó que for líder.

## Roteiro de demonstração

**(a) Subir os nós e observar a eleição.** Suba os 3 nós em localhost. Depois de cerca de 1 s, cada nó registra `INÍCIO DE ELEIÇÃO`. Os nós 1 e 2 recebem `OK` de ids maiores, e o nó 3 registra `NOVO COORDENADOR: este nó assumiu a liderança`. A partir daí, os workers registram `migração enviada`/`migração recebida` a cada 10 gerações e `leitura enviada` a cada 3 s. O líder registra `leitura recebida`, ordenada por `(ts_lamport, id_no)`, e o `melhor fitness global`.

**(b) Matar o líder com Ctrl+C.** No terminal do nó 3, pressione Ctrl+C. Em até 6 s (3 heartbeats perdidos), os outros nós registram `HEARTBEAT PERDIDO` e iniciam uma nova eleição. O nó 1 recebe `OK` do nó 2, e o nó 2 vira o novo coordenador. Também aparecem as retentativas (`nova tentativa em 0.5s / 1.0s / 2.0s`) e `no=3 marcado como SUSPEITO`. Se o nó 3 voltar a ser executado, ele vence a eleição de novo, porque tem o maior id.

**(c) Matar um worker.** Pressione Ctrl+C no nó 1. O líder marca `no=1 marcado como SUSPEITO` e o remove da lista ativa. O AG dos demais nós continua normalmente: as linhas `geração N: melhor fitness local` seguem aparecendo. Se a migração de algum nó falhar, ele registra `migração falhou; AG continua e tenta na próxima janela`.

**(d) Resultados.** Ao terminar suas 200 gerações, o líder imprime `MELHOR INDIVÍDUO GLOBAL` e gera a figura. Arquivos em `resultados/`:

- `historico.csv`: pares `(geracao, melhor_fitness_global)` em ordem cronológica
- `melhor_global.json`: `{fitness, individuo, geracao, timestamp}`, atualizado a cada melhoria
- `solucao.png`: área, POIs cobertos e descobertos, estação base e círculos dos sensores
- `leituras.log`: leituras registradas pelo líder

Para redesenhar a figura a partir do JSON:

```bash
python src/plot.py resultados/melhor_global.json
```

## Decisões de implementação

- **Fitness**: `1.0*cobertura - 0.3*energia - 0.2*sobreposição`. Os pesos ficam em `config.py` e também podem ser passados como parâmetros para `fitness()`.
- **Lamport**: o relógio é incrementado antes de cada envio, incluindo cada retentativa. No recebimento, vale `max(local, recebido) + 1`. Toda requisição e toda resposta carregam `id_no` e `ts_lamport`.
- **Retry**: toda chamada tem timeout de 2 s. Depois da primeira falha, o nó faz até 3 retentativas, com esperas de 0.5 s, 1 s e 2 s. Se todas falharem, o peer é marcado como suspeito: o líder o remove da lista ativa e, se o suspeito era o líder, o nó dispara uma eleição. Um suspeito volta à lista ativa assim que o líder recebe qualquer mensagem dele.
- **Eleicao**: a mensagem de eleição é enviada uma única vez, sem retry, porque o próprio Bully define a espera de 2 s pelo `OK`.
- **Heartbeats**: o líder envia heartbeats em paralelo, um por peer, para que um peer lento não atrase os demais.
- **Migração**: roda em outra thread, então o AG nunca fica bloqueado esperando a rede. Quando o próprio nó é o líder, a consolidação acontece localmente.
- **Troca de líder**: um novo líder carrega `melhor_global.json` do disco, se o arquivo existir, e continua a partir dele.
