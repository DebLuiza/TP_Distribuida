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


CAMPOS_EXECUCAO = (
    "nos",
    "repeticao",
    "semente",
    "geracoes",
    "duracao_s",
    "melhor_fitness",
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
        resumo.append({
            "nos": numero_nos,
            "execucoes_validas": len(validas),
            "falhas": len(grupo) - len(validas),
            "duracao_media_s": statistics.mean(duracoes) if duracoes else None,
            "duracao_desvio_s": _desvio_amostral(duracoes) if duracoes else None,
            "fitness_medio": statistics.mean(fitness) if fitness else None,
            "fitness_desvio": _desvio_amostral(fitness) if fitness else None,
        })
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
    _salvar_csv(destino / "execucoes.csv", linhas, CAMPOS_EXECUCAO)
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
            "duracao_s": 0.0,
            "melhor_fitness": None,
            "status": "erro",
            "erro": f"diretório de repetição já existe: {diretorio}",
        }
    resultados = diretorio / "resultados"
    resultados.mkdir(parents=True, exist_ok=True)

    processos = []
    threads = []
    concluidos = []
    inicio = time.monotonic()
    fim_medicao = None
    status = "erro"
    mensagem_erro = ""
    melhor_fitness = None

    ambiente = os.environ.copy()
    ambiente["SENSORES_RESULTADOS_DIR"] = str(resultados.resolve())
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
            agora = time.monotonic()
            if agora >= limite:
                status = "timeout"
                mensagem_erro = f"cenário excedeu timeout de {configuracao.timeout_s}s"
                fim_medicao = agora
                break

            for id_no, (processo, concluido) in enumerate(
                    zip(processos, concluidos), start=1):
                codigo = processo.poll()
                if codigo is not None:
                    raise RuntimeError(f"no={id_no} encerrou com código {codigo}")

            if all(evento.is_set() for evento in concluidos):
                melhor_fitness = _ler_melhor_fitness(resultados, configuracao.nos)
                fim_medicao = time.monotonic()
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
            time.sleep(min(0.01, max(0.0, limite - time.monotonic())))
    except Exception as erro:
        mensagem_erro = str(erro)
        fim_medicao = time.monotonic()
    finally:
        _encerrar_processos(processos)
        for thread in threads:
            thread.join(timeout=1)

    if fim_medicao is None:
        fim_medicao = time.monotonic()

    return {
        "nos": configuracao.nos,
        "repeticao": configuracao.repeticao,
        "semente": configuracao.semente,
        "geracoes": configuracao.geracoes,
        "duracao_s": round(fim_medicao - inicio, 6),
        "melhor_fitness": melhor_fitness,
        "status": status,
        "erro": mensagem_erro,
    }


def gerar_grafico(resumo: list[dict], destino: Path) -> None:
    """Gera um gráfico compacto de tempo e qualidade para o relatório."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    validos = [linha for linha in resumo if linha["execucoes_validas"] > 0]
    figura, eixos = plt.subplots(1, 2, figsize=(10, 4))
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
            )
            linha = executor(configuracao)
            linhas.append(linha)
            salvar_resumos(linhas, destino)
            print(
                f"nós={numero_nos} repetição={repeticao}: {linha['status']} "
                f"({linha['duracao_s']:.3f}s, fitness={linha['melhor_fitness']})",
                flush=True,
            )
    resumo = resumir_execucoes(linhas)
    gerar_grafico(resumo, destino / "desempenho.png")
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
