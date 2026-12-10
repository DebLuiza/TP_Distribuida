"""Constantes e parâmetros do problema, do AG e do sistema distribuído."""

import os

LARGURA = 100.0
BASE = (50.0, 50.0)
NUM_POIS = 40
SEMENTE_POIS = 42
NUM_SENSORES = 10
RAIO = 15.0

PESO_COBERTURA = 1.0
PESO_ENERGIA = 0.3
PESO_SOBREPOSICAO = 0.2

TAMANHO_POPULACAO = 50
NUM_GERACOES = 200
TAMANHO_TORNEIO = 3
TAXA_CRUZAMENTO = 0.8
SIGMA_MUTACAO = 5.0
PROB_MUTACAO = 0.05
NUM_ELITE = 2
# pausa entre gerações para a execução ser observável na demonstração
ATRASO_GERACAO = 0.25

INTERVALO_MIGRACAO = 10
NUM_MIGRANTES = 5
TAMANHO_POOL_GLOBAL = 20

INTERVALO_LEITURA = 3.0
TEMP_MIN = 20.0
TEMP_MAX = 40.0

INTERVALO_HEARTBEAT = 2.0
HEARTBEATS_PERDIDOS = 3
TIMEOUT_LIDER = INTERVALO_HEARTBEAT * HEARTBEATS_PERDIDOS
TIMEOUT_RESPOSTA_ELEICAO = 2.0
TIMEOUT_COORDENADOR = 6.0
ATRASO_ELEICAO_INICIAL = 1.0

TIMEOUT_RPC = 2.0
# esperas antes de cada uma das 3 retentativas
BACKOFF_RETRY = (0.5, 1.0, 2.0)

# relógio compartilhado entre processos no benchmark; time.monotonic no
# Windows tem resolução de ~15,6 ms, perf_counter (QPC) tem ~100 ns
RELOGIO_BENCHMARK = "perf_counter"

RAIZ_PROJETO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR_RESULTADOS = os.environ.get(
    "SENSORES_RESULTADOS_DIR",
    os.path.join(RAIZ_PROJETO, "resultados"),
)
ARQ_MELHOR_GLOBAL = os.path.join(DIR_RESULTADOS, "melhor_global.json")
ARQ_HISTORICO = os.path.join(DIR_RESULTADOS, "historico.csv")
ARQ_LEITURAS = os.path.join(DIR_RESULTADOS, "leituras.log")
ARQ_SOLUCAO = os.path.join(DIR_RESULTADOS, "solucao.png")
