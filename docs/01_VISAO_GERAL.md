# Visão geral

O MVP prepara campanhas promocionais simuladas, registra mensagens, classifica respostas com IA local e encaminha interesse para vendedores. Não há WhatsApp, Oracle/WinThor, negociação automática ou envio externo.

Implementado: backend FastAPI protegido por sessão administrativa, cadastros de homologação, campanhas e snapshots, simulação sem envio externo, classificação local, transferência para humano e interface React/TypeScript conectada à API. Planejado: autenticação de usuários, WhatsApp oficial e Oracle/WinThor.

Na Etapa 7, o MVP recebeu refinamentos de usabilidade e qualidade: normalização de telefones, edição de cadastros, campanhas com múltiplos itens e destinatários, fila de atendimento com estados legíveis e benchmark ampliado do classificador. O escopo continua restrito à homologação.

Na Etapa 9, a experiência foi modernizada sem ampliar o escopo funcional: a tela de atendimentos ganhou fila, chat e contexto em três colunas no desktop; os módulos administrativos receberam shell visual comum; e a responsividade foi preparada para notebook, tablet e celular. A imagem de referência não estava disponível no workspace, então a implementação segue a especificação textual e permanece sujeita à homologação visual manual.

Na Etapa 9.2, campanhas passaram a apresentar configuração, prévia comercial e histórico em uma experiência de duas colunas. O atendimento consulta o contexto histórico da campanha originadora, sem permitir alterações administrativas ao vendedor.

