# Integrações

O adaptador de IA local está implementado. Mensageria deve ser um conector independente com identificador externo idempotente. Oracle/WinThor é futuro e deve começar em modo somente leitura. Nesta etapa não há envio externo; a simulação grava mensagens marcadas como teste. Nginx, quando habilitado, deve servir o bundle e encaminhar `/api` e `/auth` para o backend local.

O proxy local escuta em `127.0.0.1:8080`. O túnel Windows é `ssh -N -L 8080:127.0.0.1:8080 iaserver`. Não há Cloudflare Tunnel, WhatsApp ou exposição pública.

Não foi adicionada integração externa na Etapa 7. A API continua sendo o único ponto de acesso da interface; mensagens do operador em atendimento humano são gravadas como simuladas e não acionam Ollama.

