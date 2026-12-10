# Benchmark de Desempenho — Design

## Intenção

Atender ao requisito adicional da segunda entrega que permite analisar o desempenho do sistema distribuído em comparação com a execução em uma única máquina, com o menor impacto possível sobre a implementação existente.

## Objetivos

- Executar automaticamente cenários com 1, 2 e 3 nós locais.
- Repetir cada cenário com sementes controladas.
- Medir duração fim a fim e melhor fitness global.
- Produzir dados brutos por execução, resumo CSV/JSON e gráfico para o relatório.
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

O orquestrador reconhecerá a conclusão de cada ilha pela saída estruturada do processo, encerrará todos os subprocessos com garantia de limpeza e lerá `melhor_global.json`. Cada execução registrará número de nós, repetição, semente, gerações, duração, melhor fitness e estado. Ao final serão gerados `execucoes.csv`, `resumo.csv`, `resumo.json` e `desempenho.png`.

## Interpretação

A comparação principal será qualidade da solução no mesmo número de gerações e custo fim a fim. O relatório deverá explicar que 2 e 3 nós avaliam mais populações simultaneamente; por isso, duração isolada não é speedup computacional direto. A execução com um nó será a linha de base exigida pelo enunciado.

## Critérios de aceitação

- Um comando executa cenários com 1, 2 e 3 nós e múltiplas repetições.
- Sementes, gerações, portas, timeout e diretório de saída são configuráveis.
- O benchmark não mistura dados de repetições diferentes.
- Falha ou timeout produz registro explícito e não deixa subprocessos ativos.
- O resumo contém média e desvio padrão de duração e fitness por número de nós.
- Os testes atuais e os novos testes passam.
- O README contém comando de reprodução e orientação para o relatório.
