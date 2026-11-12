# IA local

Modelo: `qwen3:1.7b-q4_K_M`, Q4_K_M, execução CPU via Ollama em `127.0.0.1:11434`. Serviço configurado com um modelo carregado e uma inferência paralela.

O classificador aplica regras determinísticas para não contato e solicitação humana. Indisponibilidade, resposta inválida ou ambiguidade resultam em `INDEFINIDO` e revisão humana. Benchmark inicial: 4/5 (80%) em mensagens fictícias; amostra insuficiente para produção.

O endpoint de classificação usa timeout configurável, persiste o resultado e cria evento de auditoria. Após transferência para humano, novas classificações automáticas são recusadas. O modelo não negocia, não modifica preços e não cria pedidos.

O classificador ganhou regras determinísticas para pedidos explícitos de interesse, desinteresse, não contato e atendimento humano. No conjunto fixo de 50 mensagens fictícias, a execução de 12/11/2026 obteve 43/50 (86%); 17 casos permaneceram para revisão humana. A amostra não representa produção e deve ser repetida após mudanças no prompt/modelo.

