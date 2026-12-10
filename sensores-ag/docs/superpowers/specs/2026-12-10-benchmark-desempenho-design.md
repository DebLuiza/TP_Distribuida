# Benchmark de Desempenho — Design

## Intenção

Atender ao requisito adicional da segunda entrega que permite analisar o desempenho do sistema distribuído em comparação com a execução em uma única máquina, com o menor impacto possível sobre a implementação existente.

## Objetivos

- Executar automaticamente cenários com 1, 2 e 3 nós locais.
- Repetir cada cenário com sementes controladas.
- Medir duracao fim a fim, fitness final, fitness no mesmo corte temporal, tempo ate um fitness-alvo, avaliacoes de fitness e custo de comunicacao.
- Produzir curvas por no, dados brutos por execucao, resumo CSV/JSON e graficos para o relatorio.
- Manter inalterado o comportamento padrão de `src/no.py`.
- Documentar como reproduzir e interpretar o experimento.

## Não objetivos

- Orquestrar automaticamente computadores diferentes.
- Implementar réplicas ou 2PC.
- Alegar speedup linear: cada ilha executa uma população completa, portanto mais nós também significam mais trabalho total.
- Substituir os testes manuais de tolerância a falhas.

## Restrições

- Python 3.11+ e dependências já presentes no projeto.
- Execução compatível com Windows/PowerShell, sem impedir Linux/macOS.
- Nenhuma nova dependência.
- Resultados de benchmark separados dos resultados normais.
- Processos sempre encerrados mesmo após timeout ou erro.

## Abordagens consideradas

1. **Medição manual:** menor quantidade de código, mas pouca repetibilidade e maior chance de erro humano.
2. **Orquestrador local automatizado (escolhida):** pequena extensão, repetições controladas e artefatos prontos para o relatório.
3. **Orquestração automática em várias máquinas:** mede a rede real, mas exige implantação remota, sincronização e coleta distribuída fora do escopo mínimo.

## Arquitetura escolhida

Um novo `src/benchmark.py` iniciará `src/no.py` como subprocessos, um por nó, usando portas locais e um diretório de resultados exclusivo por execução. O nó ganhará uma opção exclusiva de benchmark para aguardar a eleição antes de iniciar o AG; sem essa opção, seu funcionamento continuará igual.

O orquestrador inicia `src/no.py` como subprocessos locais, um por no, usa portas e diretorios isolados por repeticao e encerra os processos ao concluir ou falhar. Cada no registra curva de fitness, avaliacoes e metricas de RPC. O resumo calcula fitness no mesmo tempo usando a menor duracao valida do experimento como corte; tambem calcula o primeiro tempo em que alguma ilha atinge o fitness-alvo. Os artefatos incluem `execucoes.csv`, `resumo.csv`, `resumo.json`, curvas por no e `desempenho.png`.

## Interpretação

A analise compara qualidade no mesmo numero de geracoes e no mesmo intervalo temporal, alem de duracao e custo RPC. O tempo acumulado de RPC e soma das chamadas concorrentes, podendo superar a duracao fim a fim. Como cada ilha executa uma populacao completa, o experimento nao deve ser descrito como speedup linear. A execucao com um no e a linha de base local.

## Critérios de aceitação

- Um comando executa cenários com 1, 2 e 3 nós e múltiplas repetições.
- Sementes, gerações, portas, timeout e diretório de saída são configuráveis.
- O benchmark não mistura dados de repetições diferentes.
- Falha ou timeout produz registro explícito e não deixa subprocessos ativos.
- O resumo contem medias e desvios de duracao, fitness final e no corte temporal, tempo ate alvo, avaliacoes e todas as metricas RPC.
- Os testes atuais e os novos testes passam.
- O README contém comando de reprodução e orientação para o relatório.
