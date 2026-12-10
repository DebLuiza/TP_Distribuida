# Benchmark de Desempenho Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Criar um benchmark local reproduzível que compare o AG com 1, 2 e 3 nós e gere artefatos utilizáveis na segunda entrega.

**Architecture:** `src/benchmark.py` orquestra processos de `src/no.py`, isola resultados por execução e consolida métricas. Uma opção opt-in faz o AG aguardar a eleição no modo benchmark; a execução normal permanece inalterada.

**Tech Stack:** Python 3.11+, subprocess, threading, csv/json, statistics, matplotlib, pytest.

**Spec:** `docs/superpowers/specs/2026-12-10-benchmark-desempenho-design.md`

## Global Constraints

- Não adicionar dependências.
- Preservar o comportamento padrão de `src/no.py`.
- Suportar Windows/PowerShell e não introduzir comandos exclusivos de shell no orquestrador.
- Separar cada repetição em seu próprio diretório.
- Encerrar todos os subprocessos após sucesso, falha ou timeout.

## Review Focus

- Timeout de um cenário deve gerar uma linha com erro e encerrar todos os nós.
- Falha de um subprocesso deve preservar logs e permitir que as repetições seguintes continuem.
- Configuração de portas deve evitar colisão entre cenários sequenciais.
- Fitness ausente ou JSON inválido deve ser relatado, não convertido silenciosamente em sucesso.
- Um único valor deve produzir desvio padrão zero.

---

### Task 1: Primitivas de configuração e consolidação

**Files:**
- Create: `src/benchmark.py`
- Create: `tests/test_benchmark.py`

**Interfaces:**
- Produces: `montar_peers(ids: list[int], porta_base: int) -> str`
- Produces: `resumir_execucoes(linhas: list[dict]) -> list[dict]`
- Produces: `salvar_resumos(linhas: list[dict], destino: Path) -> None`

- [ ] **Step 1: Escrever testes falhos para peers, média/desvio, falhas ignoradas nas estatísticas e arquivos de resumo.**
- [ ] **Step 2: Executar `python -m pytest tests/test_benchmark.py -q` e confirmar falha por módulo ausente.**
- [ ] **Step 3: Implementar as funções puras e a escrita determinística de CSV/JSON.**
- [ ] **Step 4: Executar `python -m pytest tests/test_benchmark.py -q` e confirmar sucesso.**

### Task 2: Inicialização segura do AG para benchmark

**Files:**
- Modify: `src/no.py`
- Test: `tests/test_no.py`

**Interfaces:**
- Produces: argumento `--aguardar-lider` desativado por padrão.
- Produces: `aguardar_lider(bully, evento_parar, timeout: float) -> bool`.

- [ ] **Step 1: Escrever testes falhos para líder já disponível, líder que aparece depois e timeout.**
- [ ] **Step 2: Executar `python -m pytest tests/test_no.py -q` e confirmar as falhas esperadas.**
- [ ] **Step 3: Implementar a espera limitada e usá-la somente quando `--aguardar-lider` estiver ativo.**
- [ ] **Step 4: Executar `python -m pytest tests/test_no.py -q` e confirmar sucesso.**

### Task 3: Orquestração dos cenários

**Files:**
- Modify: `src/benchmark.py`
- Modify: `src/config.py`
- Modify: `tests/test_benchmark.py`

**Interfaces:**
- Consumes: `montar_peers`, `resumir_execucoes`, `salvar_resumos`.
- Produces: `executar_cenario(configuracao: ConfiguracaoExecucao) -> dict`.
- Produces: CLI com `--nos`, `--repeticoes`, `--geracoes`, `--semente`, `--porta-base`, `--timeout` e `--saida`.

- [ ] **Step 1: Escrever testes falhos para comandos, diretórios isolados, leitura do melhor global, timeout e limpeza de processos.**
- [ ] **Step 2: Executar `python -m pytest tests/test_benchmark.py -q` e confirmar falhas.**
- [ ] **Step 3: Permitir `SENSORES_RESULTADOS_DIR` em `config.py`, preservando o diretório padrão.**
- [ ] **Step 4: Implementar subprocessos, captura de logs, detecção de conclusão, timeout e encerramento garantido.**
- [ ] **Step 5: Implementar repetições, resumo e gráfico `desempenho.png`.**
- [ ] **Step 6: Executar `python -m pytest tests/test_benchmark.py -q` e confirmar sucesso.**

### Task 4: Documentação e verificação integrada

**Files:**
- Modify: `README.md`
- Modify: `tests/test_benchmark.py` se o teste integrado revelar uma lacuna.

**Interfaces:**
- Consumes: CLI de `src/benchmark.py`.
- Produces: instruções reproduzíveis e explicação correta das métricas.

- [ ] **Step 1: Executar um smoke test com 1 nó, 1 repetição e poucas gerações.**
- [ ] **Step 2: Corrigir apenas problemas revelados pelo smoke test e repeti-lo.**
- [ ] **Step 3: Documentar comando completo de 1/2/3 nós, artefatos e limites da comparação.**
- [ ] **Step 4: Executar `python -m pytest -q` e confirmar toda a suíte verde.**
- [ ] **Step 5: Verificar `git diff --check` e revisar o diff contra o design.**
