# Regras de negócio

Estados: `PROMOCAO_ENVIADA`, `AGUARDANDO_RESPOSTA`, `INTERESSE_DETECTADO`, `AGUARDANDO_HUMANO`, `ATENDIMENTO_HUMANO`, `FINALIZADO` e `NAO_CONTATAR`.

Interesse ou pedido humano encaminha à fila. `NAO_CONTATAR` bloqueia novas promoções. Após transferência ao humano, a IA não deve responder automaticamente.

Clientes só podem ser destinatários quando ativos, marcados como homologação, autorizados para mensagens de teste e não bloqueados. Campanhas criam apenas mensagens `SIMULADA` com `NAO_ENVIADA`; não há chamada a WhatsApp.

O telefone de entrada é normalizado para E.164 brasileiro. Uma campanha precisa de item e destinatário autorizado, e a segunda tentativa de simulação é idempotente. Alterar produto ou oferta não modifica snapshots já gravados. Após `ATENDIMENTO_HUMANO` ou `FINALIZADO`, a API recusa classificação automática.

