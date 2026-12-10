"""Benchmark local reproduzível do AG distribuído."""

import argparse
import csv
import json
import math
import os
import statistics
import subprocess
import sys
import threading
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import config

relogio = getattr(time, config.RELOGIO_BENCHMARK)


CAMPOS_EXECUCAO = (
    "nos",
    "repeticao",
    "semente",
    "geracoes",
    "fitness_alvo",
    "duracao_s",
    "melhor_fitness",
    "fitness_tempo_comum",
    "tempo_comum_s",
    "tempo_alvo_s",
    "avaliacoes",
    "rpc_tentativas",
    "rpc_falhas",
    "rpc_bytes_enviados",
    "rpc_bytes_recebidos",
    "rpc_tempo_acumulado_s",
    "status",
    "erro",
)

CAMPOS_RESUMO = (
    "nos",
    "execucoes_validas",
    "falhas",
    "duracao_media_s",
    "duracao_desvio_s",
    "fitness_medio",
    "fitness_desvio",
    "fitness_tempo_comum_medio",
    "fitness_tempo_comum_desvio",
    "execucoes_com_alvo",
    "tempo_alvo_medio_s",
    "tempo_alvo_desvio_s",
    "avaliacoes_media",
    "avaliacoes_desvio",
    "rpc_tentativas_media",
    "rpc_tentativas_desvio",
    "rpc_falhas_media",
    "rpc_falhas_desvio",
    "rpc_bytes_enviados_media",
    "rpc_bytes_enviados_desvio",
    "rpc_bytes_recebidos_media",
    "rpc_bytes_recebidos_desvio",
    "rpc_tempo_acumulado_medio_s",
    "rpc_tempo_acumulado_desvio_s",
)

RAIZ_PROJETO = Path(__file__).resolve().parent.parent
MARCADOR_CONCLUSAO = "AG concluído"


@dataclass(frozen=True)
class ConfiguracaoExecucao:
    nos: int
    repeticao: int
    semente: int
    geracoes: int
    porta_base: int
    timeout_s: float
    destino: Path
    atraso: float = 0.0
    fitness_alvo: float = 0.8
    python: Path = Path(sys.executable)


def montar_peers(ids: list[int], porta_base: int) -> str:
    """Monta a lista ``id:host:porta`` usada pela CLI dos nós."""
    return ",".join(
        f"{id_no}:localhost:{porta_base + id_no - 1}"
        for id_no in sorted(ids)
    )


def montar_comando_no(configuracao: ConfiguracaoExecucao, id_no: int) -> list[str]:
    """Monta a chamada de um nó sem depender de recursos específicos do shell."""
    ids = list(range(1, configuracao.nos + 1))
    return [
        str(configuracao.python),
        str(RAIZ_PROJETO / "src" / "no.py"),
        "--id", str(id_no),
        "--port", str(configuracao.porta_base + id_no - 1),
        "--peers", montar_peers(ids, configuracao.porta_base),
        "--geracoes", str(configuracao.geracoes),
        "--atraso", str(configuracao.atraso),
        "--semente", str(configuracao.semente),
        "--aguardar-lider",
        "--fitness-alvo", str(configuracao.fitness_alvo),
    ]


def _desvio_amostral(valores: list[float]) -> float:
    return statistics.stdev(valores) if len(valores) > 1 else 0.0


def resumir_execucoes(linhas: list[dict]) -> list[dict]:
    """Agrupa execuções por número de nós e resume apenas as bem-sucedidas."""
    grupos = defaultdict(list)
    for linha in linhas:
        grupos[int(linha["nos"])].append(linha)

    resumo = []
    for numero_nos in sorted(grupos):
        grupo = grupos[numero_nos]
        validas = [linha for linha in grupo if linha["status"] == "ok"]
        duracoes = [float(linha["duracao_s"]) for linha in validas]
        fitness = [float(linha["melhor_fitness"]) for linha in validas]
        def valores(campo):
            return [float(linha[campo]) for linha in validas if linha.get(campo) is not None]

        fitness_comum = valores("fitness_tempo_comum")
        tempos_alvo = valores("tempo_alvo_s")
        avaliacoes = valores("avaliacoes")
        rpc_tentativas = valores("rpc_tentativas")
        rpc_falhas = valores("rpc_falhas")
        rpc_bytes_enviados = valores("rpc_bytes_enviados")
        rpc_bytes_recebidos = valores("rpc_bytes_recebidos")
        rpc_tempo = valores("rpc_tempo_acumulado_s")
        item_resumo = {
            "nos": numero_nos,
            "execucoes_validas": len(validas),
            "falhas": len(grupo) - len(validas),
            "duracao_media_s": statistics.mean(duracoes) if duracoes else None,
            "duracao_desvio_s": _desvio_amostral(duracoes) if duracoes else None,
            "fitness_medio": statistics.mean(fitness) if fitness else None,
            "fitness_desvio": _desvio_amostral(fitness) if fitness else None,
        }
        if any(campo in linha for linha in grupo for campo in (
                "fitness_tempo_comum", "tempo_alvo_s", "avaliacoes", "rpc_tentativas")):
            item_resumo.update({
                "fitness_tempo_comum_medio": statistics.mean(fitness_comum) if fitness_comum else None,
                "fitness_tempo_comum_desvio": _desvio_amostral(fitness_comum),
                "execucoes_com_alvo": len(tempos_alvo),
                "tempo_alvo_medio_s": statistics.mean(tempos_alvo) if tempos_alvo else None,
                "tempo_alvo_desvio_s": _desvio_amostral(tempos_alvo),
                "avaliacoes_media": statistics.mean(avaliacoes) if avaliacoes else None,
                "avaliacoes_desvio": _desvio_amostral(avaliacoes),
                "rpc_tentativas_media": statistics.mean(rpc_tentativas) if rpc_tentativas else None,
                "rpc_tentativas_desvio": _desvio_amostral(rpc_tentativas),
                "rpc_falhas_media": statistics.mean(rpc_falhas) if rpc_falhas else None,
                "rpc_falhas_desvio": _desvio_amostral(rpc_falhas),
                "rpc_bytes_enviados_media": statistics.mean(rpc_bytes_enviados) if rpc_bytes_enviados else None,
                "rpc_bytes_enviados_desvio": _desvio_amostral(rpc_bytes_enviados),
                "rpc_bytes_recebidos_media": statistics.mean(rpc_bytes_recebidos) if rpc_bytes_recebidos else None,
                "rpc_bytes_recebidos_desvio": _desvio_amostral(rpc_bytes_recebidos),
                "rpc_tempo_acumulado_medio_s": statistics.mean(rpc_tempo) if rpc_tempo else None,
                "rpc_tempo_acumulado_desvio_s": _desvio_amostral(rpc_tempo),
            })
        resumo.append(item_resumo)
    return resumo


def _salvar_csv(caminho: Path, linhas: list[dict], campos: tuple[str, ...]) -> None:
    with caminho.open("w", encoding="utf-8", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=campos, extrasaction="ignore")
        escritor.writeheader()
        escritor.writerows(linhas)


def salvar_resumos(linhas: list[dict], destino: Path) -> None:
    """Salva execuções brutas e estatísticas agregadas em formatos tabulares."""
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    resumo = resumir_execucoes(linhas)
    campos_execucao = CAMPOS_EXECUCAO
    metricas_presentes = any("avaliacoes" in linha for linha in linhas)
    if not metricas_presentes:
        campos_execucao = tuple(campo for campo in CAMPOS_EXECUCAO if campo not in {
            "fitness_alvo", "fitness_tempo_comum", "tempo_comum_s", "tempo_alvo_s",
            "avaliacoes", "rpc_tentativas", "rpc_falhas", "rpc_bytes_enviados",
            "rpc_bytes_recebidos", "rpc_tempo_acumulado_s",
        })
    _salvar_csv(destino / "execucoes.csv", linhas, campos_execucao)
    _salvar_csv(destino / "resumo.csv", resumo, CAMPOS_RESUMO)
    with (destino / "resumo.json").open("w", encoding="utf-8") as arquivo:
        json.dump(resumo, arquivo, ensure_ascii=False, indent=2)


def _capturar_saida(processo, caminho: Path, concluido: threading.Event) -> None:
    with caminho.open("w", encoding="utf-8") as arquivo:
        for linha in processo.stdout:
            arquivo.write(linha)
            arquivo.flush()
            if MARCADOR_CONCLUSAO in linha:
                concluido.set()


def _encerrar_processos(processos: list) -> None:
    for processo in processos:
        if processo.poll() is None:
            processo.terminate()
    for processo in processos:
        try:
            processo.wait(timeout=5)
        except subprocess.TimeoutExpired:
            processo.kill()
            processo.wait(timeout=5)


def _ler_melhor_fitness(diretorio: Path, numero_nos: int) -> float:
    fitness_finais = []
    for id_no in range(1, numero_nos + 1):
        caminho = diretorio / f"benchmark_no_{id_no}.json"
        try:
            with caminho.open(encoding="utf-8") as arquivo:
                dados = json.load(arquivo)
            valor_bruto = dados["fitness"]
            if isinstance(valor_bruto, bool) or not isinstance(valor_bruto, (int, float)):
                raise ValueError("fitness inválido: deve ser um número")
            valor = float(valor_bruto)
            if not math.isfinite(valor):
                raise ValueError("fitness inválido: deve ser finito")
            if dados.get("id_no") != id_no:
                raise ValueError(f"id_no esperado={id_no}, recebido={dados.get('id_no')}")
            fitness_finais.append(valor)
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as erro:
            raise ValueError(f"resultado final do no={id_no} inválido: {erro}") from erro
    return max(fitness_finais)


def _ler_metricas_nos(diretorio: Path, numero_nos: int) -> dict:
    """Valida e agrega métricas instrumentadas em cada processo de nó."""
    metricas_nos = []
    for id_no in range(1, numero_nos + 1):
        caminho = diretorio / f"benchmark_metricas_no_{id_no}.json"
        try:
            with caminho.open(encoding="utf-8") as arquivo:
                dados = json.load(arquivo)
            if dados.get("id_no") != id_no:
                raise ValueError(f"id_no esperado={id_no}, recebido={dados.get('id_no')}")
            metricas_nos.append(dados)
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as erro:
            raise ValueError(f"métricas finais do no={id_no} inválidas: {erro}") from erro

    resultado = {}
    for campo in ("avaliacoes", "rpc_tentativas", "rpc_falhas",
                  "rpc_bytes_enviados", "rpc_bytes_recebidos"):
        resultado[campo] = sum(int(no[campo]) for no in metricas_nos)
    resultado["rpc_tempo_acumulado_s"] = round(
        sum(float(no["rpc_tempo_acumulado_s"]) for no in metricas_nos), 6)
    tempos_alvo = [float(no["tempo_alvo_s"]) for no in metricas_nos
                   if no.get("tempo_alvo_s") is not None]
    resultado["tempo_alvo_s"] = min(tempos_alvo) if tempos_alvo else None
    return resultado


def _fitness_ate_tempo(diretorio: Path, numero_nos: int, tempo_comum_s: float):
    """Maior fitness observado em qualquer ilha até o corte temporal comum."""
    melhores = []
    for id_no in range(1, numero_nos + 1):
        caminho = diretorio / f"benchmark_curva_no_{id_no}.csv"
        try:
            with caminho.open(encoding="utf-8", newline="") as arquivo:
                pontos = [linha for linha in csv.DictReader(arquivo)
                          if float(linha["tempo_s"]) <= tempo_comum_s]
            if pontos:
                melhores.append(max(float(linha["melhor_fitness"]) for linha in pontos))
        except (OSError, ValueError, KeyError, csv.Error) as erro:
            raise ValueError(f"curva de desempenho do no={id_no} inválida: {erro}") from erro
    return max(melhores) if melhores else None


def _ler_curva(caminho: Path) -> list[tuple[float, float]]:
    with caminho.open(encoding="utf-8", newline="") as arquivo:
        return sorted((float(linha["tempo_s"]), float(linha["melhor_fitness"]))
                      for linha in csv.DictReader(arquivo))


def _melhor_ate(pontos: list[tuple[float, float]], instante: float):
    valores = [fitness for tempo, fitness in pontos if tempo <= instante]
    return max(valores) if valores else None


def curva_media(destino: Path, linhas: list[dict], tempos: list[float]) -> dict:
    """Média, entre repetições válidas, do melhor fitness de todas as ilhas até cada instante.

    Um instante só recebe valor quando todas as repetições já registraram algum ponto,
    para que a média não misture amostras de tamanhos diferentes.
    """
    curvas = {}
    grupos = defaultdict(list)
    for linha in linhas:
        if linha["status"] == "ok":
            grupos[int(linha["nos"])].append(int(linha["repeticao"]))
    for numero_nos, repeticoes in sorted(grupos.items()):
        execucoes = []
        for repeticao in repeticoes:
            diretorio = (Path(destino) / f"nos-{numero_nos}"
                         / f"repeticao-{repeticao:02d}" / "resultados")
            pontos = []
            for id_no in range(1, numero_nos + 1):
                caminho = diretorio / f"benchmark_curva_no_{id_no}.csv"
                if caminho.exists():
                    pontos.extend(_ler_curva(caminho))
            execucoes.append(pontos)
        medias = []
        for instante in tempos:
            valores = [_melhor_ate(pontos, instante) for pontos in execucoes]
            medias.append(None if any(valor is None for valor in valores)
                          else statistics.mean(valores))
        curvas[numero_nos] = medias
    return curvas


def gerar_grafico_curvas(curvas: dict, tempos: list[float], destino: Path,
                         tempo_comum_s=None) -> None:
    """Desenha o melhor fitness médio ao longo do tempo para cada número de nós."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figura, eixo = plt.subplots(figsize=(7, 4))
    for numero_nos, medias in sorted(curvas.items()):
        pares = [(t, m) for t, m in zip(tempos, medias) if m is not None]
        if pares:
            eixo.plot([t for t, _ in pares], [m for _, m in pares],
                      label=f"{numero_nos} nó(s)")
    if tempo_comum_s is not None:
        eixo.axvline(tempo_comum_s, color="gray", linestyle="--", linewidth=1,
                     label=f"corte comum ({tempo_comum_s:g} s)")
    if not curvas:
        eixo.text(0.5, 0.5, "Sem execuções válidas", ha="center", va="center",
                  transform=eixo.transAxes)
    eixo.set(title="Melhor fitness ao longo do tempo (média das repetições)",
             xlabel="Tempo desde o início do cenário (s)", ylabel="Fitness")
    eixo.grid(alpha=0.3)
    if eixo.get_legend_handles_labels()[0]:
        eixo.legend()
    figura.tight_layout()
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    figura.savefig(destino, dpi=150)
    plt.close(figura)


def _metricas_vazias() -> dict:
    return {
        "fitness_tempo_comum": None,
        "tempo_comum_s": None,
        "tempo_alvo_s": None,
        "avaliacoes": None,
        "rpc_tentativas": None,
        "rpc_falhas": None,
        "rpc_bytes_enviados": None,
        "rpc_bytes_recebidos": None,
        "rpc_tempo_acumulado_s": None,
    }


def executar_cenario(configuracao: ConfiguracaoExecucao, iniciador=subprocess.Popen) -> dict:
    """Executa uma repetição e sempre devolve uma linha, inclusive após falha."""
    diretorio = (
        Path(configuracao.destino)
        / f"nos-{configuracao.nos}"
        / f"repeticao-{configuracao.repeticao:02d}"
    )
    if diretorio.exists():
        return {
            "nos": configuracao.nos,
            "repeticao": configuracao.repeticao,
            "semente": configuracao.semente,
            "geracoes": configuracao.geracoes,
            "fitness_alvo": configuracao.fitness_alvo,
            "duracao_s": 0.0,
            "melhor_fitness": None,
            **_metricas_vazias(),
            "status": "erro",
            "erro": f"diretório de repetição já existe: {diretorio}",
        }
    resultados = diretorio / "resultados"
    resultados.mkdir(parents=True, exist_ok=True)

    processos = []
    threads = []
    concluidos = []
    barreira_enviada = False
    caminho_barreira = resultados / "benchmark_barreira_metricas"
    inicio = relogio()
    fim_medicao = None
    status = "erro"
    mensagem_erro = ""
    melhor_fitness = None
    metricas = _metricas_vazias()

    ambiente = os.environ.copy()
    ambiente["SENSORES_RESULTADOS_DIR"] = str(resultados.resolve())
    ambiente["SENSORES_BENCHMARK_START"] = str(inicio)
    ambiente["SENSORES_FITNESS_ALVO"] = str(configuracao.fitness_alvo)
    ambiente["SENSORES_BENCHMARK_BARRIER"] = str(caminho_barreira.resolve())
    ambiente["SENSORES_BENCHMARK_BARRIER_TIMEOUT"] = str(configuracao.timeout_s)
    ambiente["PYTHONUNBUFFERED"] = "1"
    ambiente["PYTHONUTF8"] = "1"
    ambiente["PYTHONIOENCODING"] = "utf-8"

    try:
        for id_no in range(1, configuracao.nos + 1):
            processo = iniciador(
                montar_comando_no(configuracao, id_no),
                cwd=str(RAIZ_PROJETO),
                env=ambiente,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            processos.append(processo)
            concluido = threading.Event()
            concluidos.append(concluido)
            thread = threading.Thread(
                target=_capturar_saida,
                args=(processo, diretorio / f"no-{id_no}.log", concluido),
                daemon=True,
            )
            thread.start()
            threads.append(thread)

        limite = inicio + configuracao.timeout_s
        while True:
            agora = relogio()
            if agora >= limite:
                status = "timeout"
                mensagem_erro = f"cenário excedeu timeout de {configuracao.timeout_s}s"
                fim_medicao = agora
                melhor_fitness = None
                break

            for id_no, (processo, concluido) in enumerate(
                    zip(processos, concluidos), start=1):
                codigo = processo.poll()
                if codigo is not None:
                    raise RuntimeError(f"no={id_no} encerrou com código {codigo}")

            if all(evento.is_set() for evento in concluidos):
                if not barreira_enviada:
                    # valida o resultado final antes de liberar a coleta de m\u00e9tricas
                    melhor_fitness = _ler_melhor_fitness(resultados, configuracao.nos)
                    caminho_barreira.write_text("coletar metricas", encoding="utf-8")
                    barreira_enviada = True
                arquivos_metricas = [
                    resultados / f"benchmark_metricas_no_{id_no}.json"
                    for id_no in range(1, configuracao.nos + 1)
                ]
                if not all(caminho.exists() for caminho in arquivos_metricas):
                    time.sleep(0.01)
                    continue
                metricas.update(_ler_metricas_nos(resultados, configuracao.nos))
                fim_medicao = relogio()
                if fim_medicao >= limite:
                    status = "timeout"
                    mensagem_erro = f"cenário excedeu timeout de {configuracao.timeout_s}s"
                    melhor_fitness = None
                else:
                    for id_no, processo in enumerate(processos, start=1):
                        codigo = processo.poll()
                        if codigo is not None:
                            raise RuntimeError(f"no={id_no} encerrou com código {codigo}")
                    status = "ok"
                break
            time.sleep(min(0.01, max(0.0, limite - relogio())))
    except Exception as erro:
        mensagem_erro = str(erro)
        fim_medicao = relogio()
    finally:
        _encerrar_processos(processos)
        for thread in threads:
            thread.join(timeout=1)

    if fim_medicao is None:
        fim_medicao = relogio()

    return {
        "nos": configuracao.nos,
        "repeticao": configuracao.repeticao,
        "semente": configuracao.semente,
        "geracoes": configuracao.geracoes,
        "fitness_alvo": configuracao.fitness_alvo,
        "duracao_s": round(fim_medicao - inicio, 6),
        "melhor_fitness": melhor_fitness,
        **metricas,
        "status": status,
        "erro": mensagem_erro,
    }


def gerar_grafico(resumo: list[dict], destino: Path) -> None:
    """Gera um gráfico compacto de tempo e qualidade para o relatório."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    validos = [linha for linha in resumo if linha["execucoes_validas"] > 0]
    figura, eixos = plt.subplots(2, 3, figsize=(14, 8))
    eixos = eixos.flatten()
    if validos:
        nos = [linha["nos"] for linha in validos]
        eixos[0].errorbar(
            nos,
            [linha["duracao_media_s"] for linha in validos],
            yerr=[linha["duracao_desvio_s"] for linha in validos],
            marker="o",
            capsize=4,
        )
        eixos[1].errorbar(
            nos,
            [linha["fitness_medio"] for linha in validos],
            yerr=[linha["fitness_desvio"] for linha in validos],
            marker="o",
            capsize=4,
        )
        series = (
            ("fitness_tempo_comum_medio", "fitness_tempo_comum_desvio", "Fitness no tempo comum", "Fitness"),
            ("tempo_alvo_medio_s", "tempo_alvo_desvio_s", "Tempo até o alvo", "Segundos"),
            ("avaliacoes_media", "avaliacoes_desvio", "Avaliações de fitness", "Avaliações"),
            ("rpc_tempo_acumulado_medio_s", None, "Tempo acumulado em RPC", "Segundos"),
        )
        for eixo, (campo, campo_desvio, titulo, unidade) in zip(eixos[2:], series):
            linhas_metrica = [linha for linha in validos if linha.get(campo) is not None]
            if linhas_metrica:
                desvios = ([linha[campo_desvio] for linha in linhas_metrica]
                           if campo_desvio else None)
                eixo.errorbar(
                    [linha["nos"] for linha in linhas_metrica],
                    [linha[campo] for linha in linhas_metrica],
                    yerr=desvios,
                    marker="o",
                    capsize=4,
                )
            eixo.set(title=titulo, xlabel="Número de nós", ylabel=unidade)
    else:
        for eixo in eixos:
            eixo.text(0.5, 0.5, "Sem execuções válidas", ha="center", va="center")
    eixos[0].set(title="Duração fim a fim", xlabel="Número de nós", ylabel="Segundos")
    eixos[1].set(title="Qualidade da solução", xlabel="Número de nós", ylabel="Fitness")
    for eixo in eixos:
        eixo.grid(alpha=0.3)
        if validos:
            eixo.set_xticks([linha["nos"] for linha in validos])
    figura.tight_layout()
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    figura.savefig(destino, dpi=150)
    plt.close(figura)


def _lista_nos(texto: str) -> list[int]:
    try:
        nos = [int(item.strip()) for item in texto.split(",") if item.strip()]
    except ValueError as erro:
        raise argparse.ArgumentTypeError("--nos deve conter inteiros separados por vírgula") from erro
    if not nos or any(numero <= 0 for numero in nos) or len(nos) != len(set(nos)):
        raise argparse.ArgumentTypeError("--nos deve conter inteiros positivos sem repetição")
    return nos


def ler_argumentos(argv=None):
    parser = argparse.ArgumentParser(description="Benchmark local do AG distribuído")
    parser.add_argument("--nos", type=_lista_nos, default=[1, 2, 3])
    parser.add_argument("--repeticoes", type=int, default=5)
    parser.add_argument("--geracoes", type=int, default=200)
    parser.add_argument("--semente", type=int, default=42)
    parser.add_argument("--porta-base", type=int, default=50051)
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--saida", type=Path, default=Path("benchmark_resultados"))
    parser.add_argument("--atraso", type=float, default=0.0)
    parser.add_argument("--tempo-comum", type=float, default=None,
                        help="corte, em segundos desde o início do cenário, para comparar "
                             "o fitness no mesmo tempo (padrão: menor duração válida)")
    parser.add_argument("--fitness-alvo", type=float, default=0.8,
                        help="fitness-alvo comum para medir tempo até alcançá-lo")
    return parser.parse_args(argv)


def executar_benchmark(argumentos, executor=executar_cenario) -> list[dict]:
    """Executa a matriz de cenários e salva progresso após cada repetição."""
    destino = Path(argumentos.saida)
    if destino.exists() and any(destino.iterdir()):
        raise FileExistsError(f"diretório de saída não está vazio: {destino}")
    destino.mkdir(parents=True, exist_ok=True)
    linhas = []
    for numero_nos in argumentos.nos:
        for repeticao in range(1, argumentos.repeticoes + 1):
            configuracao = ConfiguracaoExecucao(
                nos=numero_nos,
                repeticao=repeticao,
                semente=argumentos.semente + repeticao - 1,
                geracoes=argumentos.geracoes,
                porta_base=argumentos.porta_base,
                timeout_s=argumentos.timeout,
                destino=destino,
                atraso=argumentos.atraso,
                fitness_alvo=argumentos.fitness_alvo,
            )
            linha = executor(configuracao)
            linhas.append(linha)
            salvar_resumos(linhas, destino)
            print(
                f"nós={numero_nos} repetição={repeticao}: {linha['status']} "
                f"({linha['duracao_s']:.3f}s, fitness={linha['melhor_fitness']})",
                flush=True,
            )
    duracoes_validas = [linha["duracao_s"] for linha in linhas
                        if linha["status"] == "ok"]
    tempo_comum_s = getattr(argumentos, "tempo_comum", None)
    if tempo_comum_s is None and duracoes_validas:
        tempo_comum_s = min(duracoes_validas)
    for linha in linhas:
        if linha["status"] != "ok" or tempo_comum_s is None:
            continue
        linha["tempo_comum_s"] = tempo_comum_s
        diretorio = (destino / f"nos-{linha['nos']}"
                     / f"repeticao-{linha['repeticao']:02d}" / "resultados")
        if diretorio.exists():
            linha["fitness_tempo_comum"] = _fitness_ate_tempo(
                diretorio, linha["nos"], tempo_comum_s)
    salvar_resumos(linhas, destino)
    resumo = resumir_execucoes(linhas)
    gerar_grafico(resumo, destino / "desempenho.png")
    duracao_maxima = max(duracoes_validas, default=0.0)
    tempos = [duracao_maxima * passo / 200 for passo in range(201)]
    gerar_grafico_curvas(curva_media(destino, linhas, tempos), tempos,
                         destino / "curvas.png", tempo_comum_s)
    return linhas


def main() -> int:
    argumentos = ler_argumentos()
    try:
        linhas = executar_benchmark(argumentos)
    except (OSError, ValueError) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return 2
    falhas = sum(linha["status"] != "ok" for linha in linhas)
    print(f"Artefatos salvos em {argumentos.saida.resolve()}")
    return 1 if falhas else 0


if __name__ == "__main__":
    raise SystemExit(main())
