import csv
import importlib
import io
import json
import threading
import time
from pathlib import Path

import pytest

import config
import benchmark
from benchmark import (
    ConfiguracaoExecucao,
    executar_benchmark,
    executar_cenario,
    gerar_grafico,
    ler_argumentos,
    montar_comando_no,
    montar_peers,
    curva_media,
    resumir_execucoes,
    salvar_resumos,
)


def test_montar_peers_ordena_ids_e_incrementa_portas():
    assert montar_peers([3, 1, 2], 50051) == (
        "1:localhost:50051,2:localhost:50052,3:localhost:50053"
    )


def test_resumir_execucoes_calcula_media_e_desvio_amostral_por_numero_de_nos():
    linhas = [
        {"nos": 1, "status": "ok", "duracao_s": 10.0, "melhor_fitness": 0.5},
        {"nos": 1, "status": "ok", "duracao_s": 14.0, "melhor_fitness": 0.7},
        {"nos": 2, "status": "ok", "duracao_s": 8.0, "melhor_fitness": 0.8},
    ]

    resumo = resumir_execucoes(linhas)

    assert resumo == [
        {
            "nos": 1,
            "execucoes_validas": 2,
            "falhas": 0,
            "duracao_media_s": pytest.approx(12.0),
            "duracao_desvio_s": pytest.approx(2.8284271247461903),
            "fitness_medio": pytest.approx(0.6),
            "fitness_desvio": pytest.approx(0.14142135623730948),
        },
        {
            "nos": 2,
            "execucoes_validas": 1,
            "falhas": 0,
            "duracao_media_s": pytest.approx(8.0),
            "duracao_desvio_s": 0.0,
            "fitness_medio": pytest.approx(0.8),
            "fitness_desvio": 0.0,
        },
    ]


def test_resumir_execucoes_contabiliza_falhas_sem_inclui_las_nas_estatisticas():
    linhas = [
        {"nos": 3, "status": "ok", "duracao_s": 9.0, "melhor_fitness": 0.75},
        {"nos": 3, "status": "timeout", "duracao_s": 60.0, "melhor_fitness": None},
        {"nos": 3, "status": "erro", "duracao_s": 1.0, "melhor_fitness": None},
    ]

    assert resumir_execucoes(linhas) == [
        {
            "nos": 3,
            "execucoes_validas": 1,
            "falhas": 2,
            "duracao_media_s": 9.0,
            "duracao_desvio_s": 0.0,
            "fitness_medio": 0.75,
            "fitness_desvio": 0.0,
        }
    ]


def test_salvar_resumos_cria_csvs_e_json_reproduziveis(tmp_path):
    linhas = [
        {
            "nos": 1,
            "repeticao": 1,
            "semente": 42,
            "geracoes": 100,
            "duracao_s": 3.5,
            "melhor_fitness": 0.8,
            "status": "ok",
            "erro": "",
        }
    ]

    salvar_resumos(linhas, tmp_path)

    with (tmp_path / "execucoes.csv").open(encoding="utf-8", newline="") as arquivo:
        assert list(csv.DictReader(arquivo)) == [
            {
                "nos": "1",
                "repeticao": "1",
                "semente": "42",
                "geracoes": "100",
                "duracao_s": "3.5",
                "melhor_fitness": "0.8",
                "status": "ok",
                "erro": "",
            }
        ]

    with (tmp_path / "resumo.csv").open(encoding="utf-8", newline="") as arquivo:
        resumo_csv = list(csv.DictReader(arquivo))
    assert resumo_csv[0]["nos"] == "1"
    assert resumo_csv[0]["execucoes_validas"] == "1"
    assert resumo_csv[0]["duracao_desvio_s"] == "0.0"

    with (tmp_path / "resumo.json").open(encoding="utf-8") as arquivo:
        resumo_json = json.load(arquivo)
    assert resumo_json == [
        {
            "nos": 1,
            "execucoes_validas": 1,
            "falhas": 0,
            "duracao_media_s": 3.5,
            "duracao_desvio_s": 0.0,
            "fitness_medio": 0.8,
            "fitness_desvio": 0.0,
        }
    ]


def nova_configuracao(tmp_path, **alteracoes):
    valores = {
        "nos": 2,
        "repeticao": 1,
        "semente": 42,
        "geracoes": 100,
        "porta_base": 51000,
        "timeout_s": 1.0,
        "destino": tmp_path,
        "atraso": 0.0,
        "python": Path("python-teste"),
    }
    valores.update(alteracoes)
    return ConfiguracaoExecucao(**valores)


def test_montar_comando_no_configura_cenario_reproduzivel(tmp_path):
    configuracao = nova_configuracao(tmp_path)

    comando = montar_comando_no(configuracao, id_no=2)

    assert comando[0] == "python-teste"
    assert comando[1].endswith("src\\no.py") or comando[1].endswith("src/no.py")
    assert comando[comando.index("--id") + 1] == "2"
    assert comando[comando.index("--port") + 1] == "51001"
    assert comando[comando.index("--peers") + 1] == (
        "1:localhost:51000,2:localhost:51001"
    )
    assert comando[comando.index("--geracoes") + 1] == "100"
    assert comando[comando.index("--semente") + 1] == "42"
    assert comando[comando.index("--atraso") + 1] == "0.0"
    assert "--aguardar-lider" in comando


def test_config_respeita_diretorio_de_resultados_do_ambiente(monkeypatch, tmp_path):
    destino = tmp_path / "resultados-isolados"
    monkeypatch.setenv("SENSORES_RESULTADOS_DIR", str(destino))
    try:
        modulo = importlib.reload(config)
        assert Path(modulo.DIR_RESULTADOS) == destino
        assert Path(modulo.ARQ_MELHOR_GLOBAL) == destino / "melhor_global.json"
    finally:
        monkeypatch.delenv("SENSORES_RESULTADOS_DIR", raising=False)
        importlib.reload(config)


class ProcessoFalso:
    def __init__(self, saida="", codigo=None):
        self.stdout = io.StringIO(saida)
        self.codigo = codigo
        self.terminado = False
        self.morto = False

    def poll(self):
        return self.codigo

    def terminate(self):
        self.terminado = True
        self.codigo = 0

    def wait(self, timeout=None):
        return self.codigo

    def kill(self):
        self.morto = True
        self.codigo = -9


def escrever_resultado_no(resultados, id_no, fitness):
    (resultados / f"benchmark_no_{id_no}.json").write_text(
        json.dumps({"id_no": id_no, "geracao": 100, "fitness": fitness}),
        encoding="utf-8",
    )
    (resultados / f"benchmark_metricas_no_{id_no}.json").write_text(
        json.dumps({
            "id_no": id_no,
            "avaliacoes": 100,
            "tempo_alvo_s": None,
            "rpc_tentativas": 0,
            "rpc_falhas": 0,
            "rpc_bytes_enviados": 0,
            "rpc_bytes_recebidos": 0,
            "rpc_tempo_acumulado_s": 0.0,
        }),
        encoding="utf-8",
    )
    (resultados / f"benchmark_curva_no_{id_no}.csv").write_text(
        "geracao,tempo_s,melhor_fitness,avaliacoes\n"
        f"100,0.5,{fitness},100\n",
        encoding="utf-8",
    )


def test_executar_cenario_isola_resultados_preserva_logs_e_limpa_processos(tmp_path):
    processos = []

    def iniciar(comando, **opcoes):
        resultados = Path(opcoes["env"]["SENSORES_RESULTADOS_DIR"])
        resultados.mkdir(parents=True, exist_ok=True)
        id_no = int(comando[comando.index("--id") + 1])
        escrever_resultado_no(resultados, id_no, 0.92 - id_no / 100)
        (resultados / "melhor_global.json").write_text(
            json.dumps({"fitness": 0.91, "individuo": [1.0, 2.0], "geracao": 100}),
            encoding="utf-8",
        )
        processo = ProcessoFalso("AG concluído (100 gerações)\n")
        processos.append(processo)
        return processo

    configuracao = nova_configuracao(tmp_path)
    resultado = executar_cenario(configuracao, iniciador=iniciar)

    assert resultado["status"] == "ok"
    assert resultado["melhor_fitness"] == pytest.approx(0.91)
    assert resultado["nos"] == 2
    assert resultado["repeticao"] == 1
    assert all(processo.terminado for processo in processos)
    diretorio = tmp_path / "nos-2" / "repeticao-01"
    assert (diretorio / "no-1.log").read_text(encoding="utf-8") == (
        "AG concluído (100 gerações)\n"
    )
    assert (diretorio / "no-2.log").exists()


def test_executar_cenario_registra_timeout_e_limpa_processos(tmp_path):
    processos = []

    def iniciar(comando, **opcoes):
        processo = ProcessoFalso()
        processos.append(processo)
        return processo

    configuracao = nova_configuracao(tmp_path, timeout_s=0.01)
    resultado = executar_cenario(configuracao, iniciador=iniciar)

    assert resultado["status"] == "timeout"
    assert "0.01" in resultado["erro"]
    assert all(processo.terminado for processo in processos)


def test_executar_cenario_registra_saida_antecipada_do_no(tmp_path):
    def iniciar(comando, **opcoes):
        return ProcessoFalso(codigo=2)

    resultado = executar_cenario(nova_configuracao(tmp_path), iniciador=iniciar)

    assert resultado["status"] == "erro"
    assert "código 2" in resultado["erro"]


def test_executar_cenario_rejeita_melhor_global_invalido(tmp_path):
    def iniciar(comando, **opcoes):
        resultados = Path(opcoes["env"]["SENSORES_RESULTADOS_DIR"])
        resultados.mkdir(parents=True, exist_ok=True)
        (resultados / "benchmark_no_1.json").write_text("{inválido", encoding="utf-8")
        (resultados / "melhor_global.json").write_text("{inválido", encoding="utf-8")
        return ProcessoFalso("AG concluído\n")

    resultado = executar_cenario(nova_configuracao(tmp_path), iniciador=iniciar)

    assert resultado["status"] == "erro"
    assert "resultado final do no=1 inválido" in resultado["erro"]


def test_executar_cenario_usa_maior_fitness_final_das_ilhas(tmp_path):
    fitness_por_no = {1: 0.71, 2: 0.93}

    def iniciar(comando, **opcoes):
        resultados = Path(opcoes["env"]["SENSORES_RESULTADOS_DIR"])
        resultados.mkdir(parents=True, exist_ok=True)
        id_no = int(comando[comando.index("--id") + 1])
        escrever_resultado_no(resultados, id_no, fitness_por_no[id_no])
        (resultados / "melhor_global.json").write_text(
            json.dumps({"fitness": 0.5}), encoding="utf-8"
        )
        return ProcessoFalso("AG concluído\n")

    resultado = executar_cenario(nova_configuracao(tmp_path), iniciador=iniciar)

    assert resultado["status"] == "ok"
    assert resultado["melhor_fitness"] == pytest.approx(0.93)


def test_executar_cenario_aplica_deadline_ao_confirmar_resultados(monkeypatch, tmp_path):
    def leitura_lenta(*args, **kwargs):
        time.sleep(0.03)
        return 0.8

    monkeypatch.setattr(benchmark, "_ler_melhor_fitness", leitura_lenta)

    resultado = executar_cenario(
        nova_configuracao(tmp_path, timeout_s=0.01),
        iniciador=lambda comando, **opcoes: ProcessoFalso("AG concluído\n"),
    )

    assert resultado["status"] == "timeout"
    assert resultado["duracao_s"] < 0.05
    assert resultado["melhor_fitness"] is None


class ProcessoQueFalhaDepoisDoMarcador(ProcessoFalso):
    def __init__(self):
        self.saida_consumida = threading.Event()
        super().__init__()

    @property
    def stdout(self):
        def linhas():
            yield "AG concluído\n"
            self.saida_consumida.set()
        return linhas()

    @stdout.setter
    def stdout(self, valor):
        pass

    def poll(self):
        self.saida_consumida.wait(timeout=0.5)
        return 2


def test_executar_cenario_rejeita_no_que_cai_apos_marcador_de_conclusao(tmp_path):
    def iniciar(comando, **opcoes):
        resultados = Path(opcoes["env"]["SENSORES_RESULTADOS_DIR"])
        resultados.mkdir(parents=True, exist_ok=True)
        escrever_resultado_no(resultados, 1, 0.8)
        (resultados / "melhor_global.json").write_text(
            json.dumps({"fitness": 0.8}), encoding="utf-8"
        )
        return ProcessoQueFalhaDepoisDoMarcador()

    resultado = executar_cenario(
        nova_configuracao(tmp_path, nos=1),
        iniciador=iniciar,
    )

    assert resultado["status"] == "erro"
    assert "código 2" in resultado["erro"]


@pytest.mark.parametrize("fitness", [float("nan"), float("inf"), True])
def test_executar_cenario_rejeita_fitness_nao_finito_ou_booleano(tmp_path, fitness):
    def iniciar(comando, **opcoes):
        resultados = Path(opcoes["env"]["SENSORES_RESULTADOS_DIR"])
        resultados.mkdir(parents=True, exist_ok=True)
        escrever_resultado_no(resultados, 1, fitness)
        (resultados / "melhor_global.json").write_text(
            json.dumps({"fitness": fitness}), encoding="utf-8"
        )
        return ProcessoFalso("AG concluído\n")

    resultado = executar_cenario(
        nova_configuracao(tmp_path, nos=1), iniciador=iniciar
    )

    assert resultado["status"] == "erro"
    assert "fitness inválido" in resultado["erro"]


def test_executar_cenario_preserva_diretorio_de_repeticao_existente(tmp_path):
    diretorio = tmp_path / "nos-1" / "repeticao-01"
    diretorio.mkdir(parents=True)
    evidencia = diretorio / "evidencia.txt"
    evidencia.write_text("não apagar", encoding="utf-8")
    iniciou = False

    def iniciar(comando, **opcoes):
        nonlocal iniciou
        iniciou = True
        return ProcessoFalso()

    resultado = executar_cenario(
        nova_configuracao(tmp_path, nos=1), iniciador=iniciar
    )

    assert resultado["status"] == "erro"
    assert "já existe" in resultado["erro"]
    assert evidencia.read_text(encoding="utf-8") == "não apagar"
    assert not iniciou


def test_ler_argumentos_aceita_parametros_do_experimento(tmp_path):
    argumentos = ler_argumentos([
        "--nos", "1,3",
        "--repeticoes", "4",
        "--geracoes", "250",
        "--semente", "10",
        "--porta-base", "52000",
        "--timeout", "30",
        "--saida", str(tmp_path),
    ])

    assert argumentos.nos == [1, 3]
    assert argumentos.repeticoes == 4
    assert argumentos.geracoes == 250
    assert argumentos.semente == 10
    assert argumentos.porta_base == 52000
    assert argumentos.timeout == 30.0
    assert argumentos.saida == tmp_path


def test_executar_benchmark_percorre_cenarios_e_gera_artefatos(tmp_path):
    argumentos = ler_argumentos([
        "--nos", "1,2,3",
        "--repeticoes", "2",
        "--geracoes", "20",
        "--saida", str(tmp_path),
    ])
    recebidas = []

    def executor(configuracao):
        recebidas.append(configuracao)
        return {
            "nos": configuracao.nos,
            "repeticao": configuracao.repeticao,
            "semente": configuracao.semente,
            "geracoes": configuracao.geracoes,
            "duracao_s": float(10 - configuracao.nos),
            "melhor_fitness": 0.5 + configuracao.nos / 10,
            "status": "ok",
            "erro": "",
        }

    linhas = executar_benchmark(argumentos, executor=executor)

    assert [(c.nos, c.repeticao) for c in recebidas] == [
        (1, 1), (1, 2), (2, 1), (2, 2), (3, 1), (3, 2)
    ]
    assert len(linhas) == 6
    assert (tmp_path / "execucoes.csv").exists()
    assert (tmp_path / "resumo.csv").exists()
    assert (tmp_path / "resumo.json").exists()
    assert (tmp_path / "desempenho.png").stat().st_size > 0
    assert (tmp_path / "curvas.png").stat().st_size > 0


def test_executar_benchmark_recusa_destino_nao_vazio_sem_apagar_evidencias(tmp_path):
    evidencia = tmp_path / "execucoes-anteriores.csv"
    evidencia.write_text("dados importantes", encoding="utf-8")
    argumentos = ler_argumentos(["--nos", "1", "--saida", str(tmp_path)])
    executou = False

    def executor(configuracao):
        nonlocal executou
        executou = True

    with pytest.raises(FileExistsError, match="não está vazio"):
        executar_benchmark(argumentos, executor=executor)

    assert evidencia.read_text(encoding="utf-8") == "dados importantes"
    assert not executou


def test_gerar_grafico_ignora_grupo_sem_execucao_valida(tmp_path):
    resumo = [{
        "nos": 1,
        "execucoes_validas": 0,
        "falhas": 1,
        "duracao_media_s": None,
        "duracao_desvio_s": None,
        "fitness_medio": None,
        "fitness_desvio": None,
    }]

    gerar_grafico(resumo, tmp_path / "vazio.png")

    assert (tmp_path / "vazio.png").stat().st_size > 0


def test_relogio_do_benchmark_tem_resolucao_submilissegundo():
    # time.monotonic no Windows tem resolução de ~15,6 ms e quantiza as durações
    info = time.get_clock_info(config.RELOGIO_BENCHMARK)
    assert info.monotonic
    assert info.resolution < 1e-3
    assert benchmark.relogio is getattr(time, config.RELOGIO_BENCHMARK)


def test_executar_cenario_descarta_fitness_quando_metricas_nao_chegam(tmp_path):
    def iniciar(comando, **opcoes):
        resultados = Path(opcoes["env"]["SENSORES_RESULTADOS_DIR"])
        resultados.mkdir(parents=True, exist_ok=True)
        id_no = int(comando[comando.index("--id") + 1])
        escrever_resultado_no(resultados, id_no, 0.9)
        (resultados / f"benchmark_metricas_no_{id_no}.json").unlink()
        return ProcessoFalso("AG concluído\n")

    resultado = executar_cenario(
        nova_configuracao(tmp_path, timeout_s=0.3), iniciador=iniciar)

    assert resultado["status"] == "timeout"
    assert resultado["melhor_fitness"] is None


def test_ler_argumentos_aceita_tempo_comum_opcional(tmp_path):
    assert ler_argumentos(["--saida", str(tmp_path)]).tempo_comum is None
    argumentos = ler_argumentos(["--saida", str(tmp_path), "--tempo-comum", "1.5"])
    assert argumentos.tempo_comum == 1.5


def escrever_curva(resultados, id_no, pontos):
    resultados.mkdir(parents=True, exist_ok=True)
    linhas = ["geracao,tempo_s,melhor_fitness,avaliacoes"]
    linhas += [f"{g},{tempo},{fitness},{g * 50}" for g, (tempo, fitness) in enumerate(pontos)]
    (resultados / f"benchmark_curva_no_{id_no}.csv").write_text(
        "\n".join(linhas) + "\n", encoding="utf-8")


def diretorio_resultados(destino, nos, repeticao):
    return destino / f"nos-{nos}" / f"repeticao-{repeticao:02d}" / "resultados"


def test_executar_benchmark_usa_tempo_comum_informado(tmp_path):
    argumentos = ler_argumentos([
        "--nos", "1", "--repeticoes", "1", "--saida", str(tmp_path),
        "--tempo-comum", "0.5",
    ])

    def executor(configuracao):
        escrever_curva(diretorio_resultados(tmp_path, 1, 1), 1, [(0.2, 0.6), (0.8, 0.9)])
        return {
            "nos": 1, "repeticao": 1, "semente": 42, "geracoes": 200,
            "duracao_s": 1.0, "melhor_fitness": 0.9, "status": "ok", "erro": "",
        }

    linha, = executar_benchmark(argumentos, executor=executor)

    assert linha["tempo_comum_s"] == 0.5
    assert linha["fitness_tempo_comum"] == pytest.approx(0.6)


def test_curva_media_combina_ilhas_e_repeticoes(tmp_path):
    escrever_curva(diretorio_resultados(tmp_path, 2, 1), 1, [(0.1, 0.5), (0.3, 0.7)])
    escrever_curva(diretorio_resultados(tmp_path, 2, 1), 2, [(0.2, 0.6)])
    escrever_curva(diretorio_resultados(tmp_path, 2, 2), 1, [(0.1, 0.4)])
    escrever_curva(diretorio_resultados(tmp_path, 2, 2), 2, [(0.1, 0.8)])
    linhas = [
        {"nos": 2, "repeticao": 1, "status": "ok"},
        {"nos": 2, "repeticao": 2, "status": "ok"},
        {"nos": 2, "repeticao": 3, "status": "timeout"},
    ]

    curvas = curva_media(tmp_path, linhas, [0.05, 0.15, 0.25, 0.35])

    assert curvas[2][0] is None
    assert curvas[2][1:] == pytest.approx([0.65, 0.7, 0.75])
