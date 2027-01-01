# Operação e manutenção

Verificar `systemctl status postgresql ollama central-comercial-av nginx`, `pg_lsclusters`, `/health`, espaço em disco e memória. Fazer backup PostgreSQL antes de migrations. Logs não devem conter credenciais ou dados pessoais desnecessários. Validar `alembic current`, o bind local e os estados das campanhas antes de operações. A sessão administrativa é mantida em memória e expira conforme `CENTRAL_AV_SESSION_TTL_SECONDS`; reiniciar a API encerra sessões ativas. Nginx permanece restrito a `127.0.0.1:8080` até eventual configuração futura de HTTPS e firewall.

Estado operacional atual: FastAPI e Nginx estão habilitados e ativos apenas em `127.0.0.1`; PostgreSQL e Ollama também permanecem locais. Use `journalctl -u central-comercial-av` para logs da API e `nginx -t` antes de qualquer alteração de proxy. Em futuro acesso sem SSH, será necessário HTTPS, revisão de cookies `Secure`, certificado e firewall.

Após instalar a autonomia controlada, use `sudo -n ccav-diagnostics`, `sudo -n ccav-db-counts`, `sudo -n ccav-db-alembic`, `sudo -n ccav-preview-homologacao` e `sudo -n ccav-backup`. Para reiniciar somente a API, use `sudo -n ccav-restart`. A prévia não autoriza exclusão; qualquer limpeza continua exigindo o procedimento explícito, backup válido, fingerprint e confirmação documentados abaixo. Nunca altere o `sudoers` para `NOPASSWD: ALL`.

Para validar a Etapa 7 sem tocar nos dados existentes, use apenas registros fictícios identificados e não execute DELETE de limpeza em cadastros do administrador. A simulação repetida de uma campanha já simulada não cria novas mensagens. Falhas de atualização por telefone/código duplicado retornam HTTP 409.

O procedimento de recuperação da Etapa 8 é manter temporariamente o token legado, criar um novo administrador pelo script interativo e validar seu login antes de retirar o token. Sessões em memória são encerradas no reinício da API; não foi introduzido Redis. A migration foi aplicada com backup prévio verificável.

Para atualizar apenas a interface após uma alteração visual, execute `cd /opt/central-comercial-av/frontend && npm run build`. O Nginx serve `frontend/dist`; não é necessário reiniciar PostgreSQL, Ollama ou FastAPI para arquivos estáticos, mas o navegador pode exigir `Ctrl+F5`. Verifique o resultado com `curl http://127.0.0.1:8080/` e valide manualmente o fluxo pelo túnel SSH. A Etapa 9 não alterou serviços nem portas.

Na Etapa 9.1, a busca de conversas continua limitada aos dados já carregados. Para conferir a interface, use uma janela desktop, selecione uma conversa em `Aguardando humano`, assuma o atendimento e confirme que o filtro retorna a `Todas` mantendo o chat aberto. Depois verifique a rolagem independente da fila, histórico e detalhes, o modal de finalização e o rótulo `Simulação`. Não é necessário reiniciar os serviços após `npm run build`.

Para validar campanhas, use `cd /opt/central-comercial-av/frontend && npm run build`, abra a tela Campanhas, selecione pelo menos dois produtos fictícios, associe ofertas quando existentes, clique em `Revisar campanha` e confirme os preços na prévia. Após criar e simular, `Ver resultado` deve mostrar a mesma mensagem registrada no histórico. A composição não exige migration nem reinício de serviço.

Para conferir o contexto comercial, abra uma conversa originada por campanha e verifique o painel direito. A ausência de vínculo deve mostrar `Campanha: —`; um vínculo válido deve mostrar campanha, snapshots, embalagem e preços históricos. O backend FastAPI precisa ser reiniciado controladamente para carregar código Python atualizado, se o serviço estiver executando uma versão anterior; PostgreSQL e Ollama não precisam ser reiniciados.

### Limpeza controlada de homologação

#### Limpeza total pelo painel

Em homologação, configure `CENTRAL_AV_HOMOLOGATION_CLEANUP_ENABLED=true` e um diretório de backup privado gravável pelo usuário da API. A tela administrativa consulta `GET /api/admin/maintenance/homologation` para exibir o inventário e envia `POST /api/admin/maintenance/homologation` com a senha atual e a frase literal `EXCLUIR TODOS OS DADOS`. A rota exige sessão, CSRF, perfil `ADMINISTRADOR`, senha válida e rate limit; vendedores não têm acesso mesmo que chamem a URL diretamente.

O endpoint não cria backup automático: a operação começa diretamente após autenticação, inventário e aquisição dos locks. A aplicação não executa comandos como root ou postgres e não expõe arquivos de backup pelo frontend.

A exclusão usa uma única transação, lock advisory para concorrência entre processos e locks de tabela para impedir alterações operacionais durante a operação. Tabelas desconhecidas ou FKs cíclicas bloqueiam a execução. Não há exclusão automática no deploy e o Codex não executa essa operação.

O script `backend/scripts/cleanup_homologacao.py` gera apenas inventário e não exclui registros. Sem `--campaign-id`, ele lista campanhas e indica marcadores como `teste`, `homolog` e `fict`, mas não considera `SIMULADA` suficiente para exclusão. A seleção efetiva exige IDs explícitos.

```bash
PYTHONPATH=backend .venv/bin/python backend/scripts/cleanup_homologacao.py
PYTHONPATH=backend .venv/bin/python backend/scripts/cleanup_homologacao.py --campaign-id UUID_DA_CAMPANHA
```

Nenhuma exclusão foi realizada. Usuários, produtos, ofertas, clientes não selecionados, migrations, benchmark e documentação são preservados.

Para a limpeza integral autorizada dos nove UUIDs e dez conversas, a prévia deve ser gerada com `--integral`. Esse modo exige exatamente os dez UUIDs conhecidos, mas continua somente leitura:

```bash
sudo -u central_comercial_av_app env PYTHONPATH=/opt/central-comercial-av/backend \
  /opt/central-comercial-av/.venv/bin/python \
  /opt/central-comercial-av/backend/scripts/cleanup_homologacao.py \
  --mode preview --integral \
  --output /tmp/central_av_limpeza_preview_atualizada.json
```

Na prévia integral, `mensagens_a_excluir` inclui todas as mensagens das conversas selecionadas, além de mensagens diretamente ligadas às campanhas. Isso representa a remoção explícita e a remoção em cascata de `mensagens.conversa_id`; portanto, com as dez conversas selecionadas, a contagem prevista de mensagens deve ser zero. A execução reutiliza os UUIDs de conversa e o fingerprint da prévia, exclui `classificacao_revisoes` antes das classificações por causa de `ON DELETE RESTRICT` e compara as contagens previstas antes do commit. Se o `sudo` exigir autenticação interativa, a prévia deve ser executada manualmente sem registrar a senha.

### Acesso LAN — diagnóstico 9.3.1

O servidor foi identificado na interface `enp2s0`, com IPv4 DHCP `<IP_SERVIDOR>/24` e gateway `<GATEWAY_LAN>`. A sub-rede observada é `<SUB_REDE_LAN>/24`. FastAPI (`127.0.0.1:8000`), PostgreSQL (`127.0.0.1:5432`), Ollama (`127.0.0.1:11434`) e Nginx (`127.0.0.1:8080`) permanecem locais; SSH está na porta 22.

O Nginx e o firewall não foram alterados. Antes de liberar LAN, confirmar UFW/nftables no Ubuntu, preferir reserva DHCP para `<IP_SERVIDOR>`, salvar a configuração, validar `nginx -t` e permitir somente `<SUB_REDE_LAN>/24` na porta 8080. Sem firewall confirmado, não trocar o bind de loopback. HTTP pela LAN não possui criptografia e deve ficar restrito a rede confiável; o túnel SSH continua recomendado.

No ambiente Windows E10, o reinício com `scripts/e1042_iniciar_preparacao.ps1 -ApiOnly` identifica o processo que escuta em 8017 e confirma a identidade do banco de teste em 55432 antes da inicialização. A prévia da limpeza inclui as pendências promocionais e os eventos e envios de WhatsApp. A confirmação pelo painel preserva usuários e a revisão Alembic.

### Limpeza pontual de homologação em 19/11/2026

Com autorização expressa, foram excluídos de `central_comercial_av_teste_e10` uma conversa de teste, suas duas mensagens, os dois eventos associados e o registro local do envio WhatsApp. A conferência após a transação encontrou zero conversas, mensagens e registros de envio. As contagens das demais tabelas foram preservadas.

### Envios automáticos de imagens em homologação

O vendedor salva uma campanha de imagem; ela cria a fila com um snapshot dos clientes autorizados naquele momento. A mesma imagem é usada para todos os clientes da fila. O worker usa três destinatários por lote e agenda o próximo lote para dois minutos depois. A API revalida autorização, telefone e bloqueios antes de cada tentativa. O botão **Parar próximos lotes** interrompe os contatos ainda pendentes; uma tentativa em curso pode terminar. Resultados incertos não são reenviados automaticamente. Se a API reiniciar sem as flags temporárias de envio real, a fila permanece no banco e espera nova habilitação pelo iniciador. A migration `0017_envio_imagens_em_lotes` exige backup e `alembic current` validado antes da execução.

Após reiniciar o adaptador WhatsApp Web, uma sessão pareada com `creds.json` salvo inicia a reconexão automaticamente. A fila só prossegue quando a API está com o envio temporário habilitado e a conexão informa `conectado`. Uma sessão encerrada ou rejeitada exige novo pareamento pela interface. Confira os estados `SOLICITADO`, `FALHA` e `INCERTO` antes de qualquer intervenção: `FALHA` pode representar fotos parcialmente enviadas e não deve ser reenviada automaticamente.

# Limpeza pontual de campanhas e conversas da homologação local

Para reiniciar somente o histórico operacional, pare a Central e o worker, execute `\.venv\Scripts\python.exe scripts\limpar_historico_homologacao.py` na raiz do projeto e confira o inventário. A execução requer `--execute --confirm "LIMPAR CAMPANHAS E CONVERSAS" --fingerprint <hash da prévia>`. O script aceita apenas o banco local de homologação `central_comercial_av` na porta 55432 com a conta runtime, valida a auditoria independente de envios, cria um dump em `backups/history_cleanup/` (ignorada pelo Git), valida o dump com `pg_restore --list` e grava SHA-256 antes de excluir. Se o inventário mudar, houver serviço em uma das portas conhecidas, tabela desconhecida, lock indisponível ou diferença nas contagens preservadas, a operação falha com rollback.

Esta operação preserva clientes, consentimentos, produtos, estoques, ofertas, usuários, sincronizações e auditoria permanente de WhatsApp. Ela remove campanhas, itens, destinatários, conversas, mensagens, atendimentos, classificações, pendências, eventos do histórico e registros operacionais de WhatsApp. A limpeza total do banco continua sendo um fluxo distinto do painel administrativo.

# Teste manual de campanhas com fotos

Na página de Campanhas, o vendedor pode escolher **Teste com contatos escolhidos**, selecionar até quatro contatos com autorização explícita e anexar até quatro fotos na ordem desejada. A Central cria uma campanha, simula para os selecionados e solicita cada foto ao WhatsApp individualmente, na ordem. Cada tentativa tem origem própria na auditoria; resultado incerto exige conferência antes de qualquer nova tentativa. A fila automática continua separada. Aplicar `0019_campanha_multiplas_imagens` com o migrador Windows, backup confirmado e `alembic current` validado antes de iniciar a versão atualizada.

## Vigência, edição e arquivamento de campanhas

As datas opcionais de início e fim usam o calendário de `America/Sao_Paulo` e incluem o dia final. A fila aguarda a data de início e cancela destinatários ainda pendentes após a data final; cada tentativa e cada foto adicional também verifica a vigência. A lista mostra `AGUARDANDO_INICIO` ou `EXPIRADA`. Campanhas manuais com início futuro devem ser enviadas pelo histórico quando chegarem à data; somente a fila automática inicia lotes sem nova ação. A exclusão pela interface arquiva a campanha, oculta-a da lista e cancela os lotes pendentes. Mensagens, fotos já solicitadas, resultados e auditoria permanecem no banco. Edição após histórico de envio permite nome, descrição e datas; o conteúdo histórico não muda. O histórico de conversas mostra somente as tentativas reais quando a origem simulada da foto já gerou uma tentativa.

Aplicar a migration `0020_vigencia_arquivamento_campanhas` pelo migrador Windows após backup validado e `alembic current`. Reiniciar a API de modo controlado para carregar as novas colunas; não iniciar o novo código contra o esquema 0019.

