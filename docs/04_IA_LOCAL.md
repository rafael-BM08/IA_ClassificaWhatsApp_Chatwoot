# IA local

A validação de interesse do Qwen3 reconhece tanto “oferta” quanto “ofertas” como evidência comercial. Uma pergunta sobre ofertas pode entrar em **Interesse detectado** mesmo quando abre uma nova conversa. Pedidos explícitos para parar de receber ofertas continuam com prioridade.

### Etapa 10.1 — perguntas de preço e contrato

Perguntas explícitas de preço são reconhecidas como `INTERESSADO` após as prioridades de não contato, pedido humano e recusa. A resposta do Qwen3 deve conter uma única categoria válida (admite o prefixo `CATEGORIA:`). Saídas desconhecidas ou malformadas, timeout e falhas HTTP/JSON resultam em `INDEFINIDO` e revisão. O prompt distingue pergunta comercial de assunto alheio à campanha. A matriz real de 42 casos e os falsos positivos remanescentes constam em `ETAPA_10_1_CLASSIFICACAO_IA.md`; o classificador não está aprovado para automação autônoma.

Modelo: `qwen3:1.7b-q4_K_M`, Q4_K_M, execução CPU via Ollama em `127.0.0.1:11434`. Serviço configurado com um modelo carregado e uma inferência paralela.

O classificador aplica regras determinísticas para não contato e solicitação humana. Indisponibilidade, resposta inválida ou ambiguidade resultam em `INDEFINIDO` e revisão humana. Benchmark inicial: 4/5 (80%) em mensagens fictícias; amostra insuficiente para produção.

O endpoint de classificação usa timeout configurável, persiste o resultado e cria evento de auditoria. Após transferência para humano, novas classificações automáticas são recusadas. O modelo não negocia, não modifica preços e não cria pedidos.

O classificador ganhou regras determinísticas para pedidos explícitos de interesse, desinteresse, não contato e atendimento humano. No conjunto fixo de 50 mensagens fictícias, a execução de 12/11/2026 obteve 43/50 (86%); 17 casos permaneceram para revisão humana. A amostra não representa produção e deve ser repetida após mudanças no prompt/modelo.

### Classificação contextual — Etapa 9.3

O classificador envia ao Ollama existência de campanha, mensagem promocional truncada, estado da conversa e histórico recente truncado. Campos cadastrais não são adicionados diretamente; como mensagem e histórico são texto livre, ainda pode haver dados pessoais nesse conteúdo. A limitação e a necessidade de minimização constam na Etapa 10.1.1.

Regras determinísticas preservam a prioridade de não contato e atendimento humano. Interesse contextual para respostas curtas como `Quero`, `Eu quero` e `Gostei` somente é aplicado quando o contexto identifica `Campanha: presente`; a mesma resposta sem campanha não é promovida automaticamente. Pedidos de preço ou negociação, como `Consegue um desconto?`, indicam interesse e continuam sendo encaminhados ao vendedor; a IA não negocia nem concede descontos.

O parser aceita a categoria dentro de uma resposta textual do modelo, mas mantém `INDEFINIDO` quando não encontra uma categoria válida, quando o Ollama está indisponível ou quando a resposta é ambígua.

Durante a execução inicial do Codex o endpoint local não estava acessível; a medição real foi posteriormente executada com acesso autorizado ao Ollama local.

### Benchmark real do Qwen3 — Etapa 9.3

Foi executado o script `backend/scripts/benchmark_qwen_classifier.py` com 100 mensagens fictícias, execução sequencial e o modelo `qwen3:1.7b-q4_K_M`. O benchmark foi dividido em 50 casos de desenvolvimento e 50 de avaliação.

Resultados:

- Acurácia final total: 68/100 (68,0%).
- Desenvolvimento: 44/50 (88,0%).
- Avaliação: 24/50 (48,0%).
- Regras determinísticas: 33/33 acertos nos casos em que foram aplicadas.
- Qwen3 consultado: 67 casos; 35 acertos (52,2%).
- Latência média dos casos consultados pelo Qwen3: 1.928 ms.
- P95 aproximado: 2.653 ms.
- Duração total: 129,2 s.
- Concorrência: 1.
- Memória disponível ao final: aproximadamente 12,2 GiB.
- Processo Ollama observado: aproximadamente 43 MiB de RSS no snapshot, sem medir o pico do runner durante cada inferência.
- Falhas de transporte/timeout: 0 no benchmark.

Matriz de confusão final:

```text
Esperado            INTERESSADO  SEM_INTERESSE  NAO_CONTATAR  SOLICITOU_HUMANO  INDEFINIDO
INTERESSADO         17           1              0              1                 1
SEM_INTERESSE       0            19             1              0                 0
NAO_CONTATAR        0            4              15             0                 1
SOLICITOU_HUMANO    0            2              1              16                1
INDEFINIDO          3            16             0              0                 1
```

O maior risco observado é a transformação de mensagens indefinidas em `SEM_INTERESSE`, além de falsos positivos de `INTERESSADO` para `Certo`, `Pode ser` e `👍`. Cinco pedidos de não contato foram classificados incorretamente pelo Qwen3, embora as regras determinísticas tenham prioridade quando reconhecem a expressão. O resultado não justifica declarar o classificador pronto para automação sem revisão humana.

### Etapa 10.1.1

A matriz fictícia de 100 mensagens comparou o prompt anterior com a validação de evidência na resposta do Qwen3: 60/100 e 84/100 categorias aceitáveis, respectivamente. O prompt revisado e sua variante de contexto menor não foram adotados, pois aumentaram as falsas recusas no desenvolvimento. Revisões administrativas similares da mesma conversa podem fornecer até dois exemplos genéricos ao prompt; esse caminho ainda precisa ser validado com registros persistidos no banco isolado. Pedidos humanos acertaram apenas 9/15 na matriz final, então a classificação autônoma continua sem aprovação. Ver `ETAPA_10_1_1_OTIMIZACAO_CONTEXTUAL.md` para casos, tempos, limitações e critérios pendentes.

### Etapa 10.1.2

O mecanismo de exemplos foi validado com revisões persistidas no banco isolado: usa apenas a mesma conversa, descarta texto com dados identificáveis, exemplos contraditórios e correções sem evidência na mensagem. A comparação real com um exemplo compatível manteve a categoria e não demonstrou ganho de acurácia. A segunda matriz inédita fez 68/100, com 11/20 pedidos humanos, 7/20 recusas e 11/15 não contatos corretos; a classificação autônoma permanece reprovada.

### Etapa 10.1.3 — decisão assistida

Revisões administrativas agora têm versão otimista e uma decisão vigente: a API bloqueia a classificação no PostgreSQL, exige a versão que o usuário leu e rejeita tentativa concorrente ou desatualizada com HTTP 409. O histórico é preservado, mas apenas a maior versão pode alimentar exemplos para a mesma conversa. Na matriz nova de 100 mensagens fictícias, o Qwen3 local acertou 79/100 categorias aceitáveis, porém identificou somente 11/20 pedidos de não contato e 14/20 pedidos humanos. Logo o fluxo permanece assistido: toda ambiguidade vai para revisão e nenhum bloqueio/encaminhamento crítico pode depender exclusivamente do classificador. Ver `ETAPA_10_1_3_CLASSIFICACAO_ASSISTIDA.md`.

### Etapa 10.1.4 — retenção preventiva

Clientes com indício de descadastramento podem receber retenção promocional provisória vinculada à classificação, bloqueando a elegibilidade de campanha até decisão administrativa auditável. A migration `0007_retencao_promocional` foi aplicada apenas no banco isolado. O fluxo integrado de retenção, liberação, bloqueio, versão e atendimento passou, mas a matriz congelada encontrou 14 pedidos críticos de não contato sem bloqueio, retenção ou revisão; portanto a etapa não está aprovada e não há automação habilitada. Ver `ETAPA_10_1_4_PROTECOES_CRITICAS.md`.

### Etapa 10.1.5 — suspensão independente da IA

Toda mensagem de entrada passa a criar pendência promocional persistida antes da classificação. Enquanto uma pendência existir, seleção e simulação de campanhas recusam o cliente, sem alterar o atendimento humano ou depender de Qwen3, parser ou contexto. A migration `0008_pendencias_promocionais` foi aplicada apenas ao banco isolado. Os 14 casos antes desprotegidos e uma matriz de 50 mensagens ficaram protegidos operacionalmente, embora a acurácia do classificador permaneça limitada e exija revisão. Ver `ETAPA_10_1_5_PROTECAO_INDEPENDENTE_IA.md`.

### Etapa 9.3.1

Foram adicionados padrões estruturais de descadastramento e uma proteção conservadora para confirmações genéricas curtas. O benchmark original final alcançou 89/100, com `NAO_CONTATAR` em 20/20 e zero falsos positivos de `INTERESSADO`. A avaliação inédita equilibrada passou de 50/100 para 62/100; `NAO_CONTATAR` passou de recall 45% para 100%.
# Conjunto revisado de classificação

O arquivo `backend/data/classificacao_dificil_treino.csv` contém 20 exemplos revisados usados como referências contextuais no prompt do Ollama. O sistema seleciona até dois exemplos com palavras em comum na resposta e contexto da campanha. As revisões administrativas da própria conversa continuam sendo incluídas antes deles. A consulta não carrega `classificacao_dificil_avaliacao.csv`, que guarda cinco exemplos para avaliação fora do fluxo.

Isso não treina nem altera os parâmetros do `qwen3:1.7b-q4_K_M`: é uma técnica de exemplos no contexto (few-shot). O conjunto de avaliação é pequeno e serve apenas para verificações iniciais; não representa uma métrica confiável de desempenho geral. A classificação determinística e as proteções existentes continuam tendo prioridade.

