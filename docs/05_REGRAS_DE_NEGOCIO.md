# Regras de negócio

Estados: `PROMOCAO_ENVIADA`, `AGUARDANDO_RESPOSTA`, `INTERESSE_DETECTADO`, `AGUARDANDO_HUMANO`, `ATENDIMENTO_HUMANO`, `FINALIZADO` e `NAO_CONTATAR`.

Interesse ou pedido humano encaminha à fila. `NAO_CONTATAR` bloqueia novas promoções. Após transferência ao humano, a IA não deve responder automaticamente.

### Encaminhamento automático das respostas

Respostas classificadas como `INTERESSADO` entram em `INTERESSE_DETECTADO`; `SOLICITOU_HUMANO` entra em `AGUARDANDO_HUMANO`; `SEM_INTERESSE` encerra a conversa em `FINALIZADO`. Pedidos de descadastro entram no estado interno `NAO_CONTATAR`, bloqueiam o cliente e impedem novos envios promocionais; a interface apresenta esse resultado como finalizado com indicação do bloqueio. Respostas `INDEFINIDO` permanecem na etapa de espera e podem exigir revisão administrativa. Vendedores veem somente interesse detectado, solicitações humanas e os atendimentos ativos atribuídos a eles. A API aplica o mesmo escopo para listagem, histórico e contexto comercial.

Na fila automática do WhatsApp, somente a primeira mensagem recebida em cada conversa é classificada pela IA. Depois que essa classificação é gravada, novas mensagens continuam sendo salvas e encaminhadas ao Chatwoot, mas não alteram a classificação nem as etiquetas automaticamente; o vendedor conduz a conversa normal pelo Chatwoot. Uma classificação acionável (`INTERESSADO`, `SOLICITOU_HUMANO`, `SEM_INTERESSE` ou `NAO_CONTATAR`) resolve automaticamente a pendência promocional daquela primeira resposta, registrando a origem da decisão. `INDEFINIDO` ou suspeita de descadastramento continuam exigindo revisão. Mensagens posteriores não criam novas pendências promocionais; registros antigos de continuidade são reconciliados pelo worker.

Quando o Chatwoot atribui uma conversa a um agente, a Central espelha a atribuição para um vendedor ativo com o mesmo e-mail, mantendo a conversa na fila de interesse até o vendedor assumir. A atribuição no Chatwoot depende do auto-assignment habilitado para a equipe; assumir na Central continua criando o registro de atendimento humano.
Clientes só podem ser destinatários quando ativos, marcados como homologação, autorizados para mensagens de teste e não bloqueados. Campanhas criam apenas mensagens `SIMULADA` com `NAO_ENVIADA`; não há chamada a WhatsApp.

O telefone de entrada é normalizado para E.164 brasileiro. Uma campanha precisa de item e destinatário autorizado, e a segunda tentativa de simulação é idempotente. Alterar produto ou oferta não modifica snapshots já gravados. Após `ATENDIMENTO_HUMANO` ou `FINALIZADO`, a API recusa classificação automática.

Usuários inativos, sem hash ou com perfil inválido não podem entrar. Administradores gerenciam cadastros e usuários; vendedores operam somente atendimentos. A conversa é bloqueada transacionalmente antes de ser assumida, impedindo dupla atribuição concorrente.

Um vendedor só registra mensagens simuladas e finaliza conversas em `ATENDIMENTO_HUMANO` quando `conversas.vendedor_id` corresponde ao seu usuário autenticado. Conversas finalizadas ou não contatar não podem ser reassumidas.

Campanhas compõem mensagens a partir dos snapshots. Com oferta, o texto apresenta preço de referência e preço promocional; sem oferta, apresenta somente o preço de referência. Não há cálculo automático de desconto. A mensagem final é a mesma usada na prévia, em `campanhas.mensagem` e no histórico da simulação. A política de permitir produto sem oferta permanece explícita e não inventa preço promocional. A simulação não envia mensagens externas; em homologação, um administrador pode confirmar individualmente uma oferta simulada por vez ao único contato autorizado. Cada oferta tem idempotência própria. Uma nova oferta na conversa aberta exige resposta e revisão da campanha anterior; atendimento humano, bloqueios, retenções e pendências abertas impedem o envio. Campanhas reais em lote e respostas automáticas permanecem desabilitadas.

Produtos sincronizados da Força de Vendas entram no seletor de campanha somente com estoque. Como a origem não fornece preço de venda de referência, esses produtos precisam de uma oferta criada na campanha; a mensagem usa `Oferta: preço` sem inventar um preço anterior.

A margem apresentada usa `((preço - custo) / preço × 100) - 2,777959` pontos percentuais de deduções, conforme o exemplo comercial fornecido. O limite é aplicado em todas as filiais com estoque: vencimento acima de 30 dias ou ausente exige ao menos 8%; de 3 a 30 dias exige ao menos 3%; vencido ou com até 2 dias permite preço igual ao custo, nunca inferior. O backend revalida a regra ao criar ou editar ofertas.

Vendedores podem consultar, em atendimento, somente o contexto de leitura da campanha vinculada à mensagem: nome, situação, produtos, embalagem e preços históricos. Na aba Campanhas, podem criar ofertas para produtos ativos com estoque e custo válido; a margem percentual por filial é calculada no backend sem expor o custo unitário. Não podem alterar produtos nem ofertas existentes. A frase `consegue um desconto?` não possui regra determinística específica atualmente; a regra existente reconhece `tem desconto`, portanto a primeira pode depender do Ollama e resultar em `INDEFINIDO`. A melhoria dessa classificação fica para etapa posterior, sem negociação automática.

### Resultado de campanha e contexto do vendedor

`Ver resultado` apresenta a mensagem final armazenada, os snapshots de código, descrição, embalagem, preço de referência, preço promocional, texto comercial e validade, além do status individual de cada destinatário. Alterações posteriores no produto ou na oferta não reescrevem esse histórico.

O vendedor pode consultar o contexto comercial da conversa autenticada em modo somente leitura. Campanhas continuam limitadas aos destinatários autorizados. Na aba Campanhas, vendedor pode criar uma nova oferta para produto ativo com custo de estoque válido; a API calcula a margem percentual por filial. Edição de oferta e alteração de produto continuam administrativas.

### Revisão humana

Classificações `INDEFINIDO` ou marcadas para revisão aparecem na fila administrativa. O administrador pode registrar uma nova decisão sem apagar a classificação original, informar justificativa e opcionalmente encaminhar a conversa para `AGUARDANDO_HUMANO`. Conversas finalizadas ou `NAO_CONTATAR` não podem ser reabertas por esse fluxo.

### Elegibilidade de destinatários de homologação

A seleção de destinatários usa a mesma elegibilidade validada pela API. Clientes inativos, fora de homologação, sem autorização de teste, bloqueados, em retenção promocional ou com pendência promocional em aberto não podem ser selecionados. A tela apresenta o motivo e desabilita a seleção; a API repete a validação no momento de incluir e simular a campanha.

