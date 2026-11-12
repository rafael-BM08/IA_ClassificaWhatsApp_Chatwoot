# Operação e manutenção

Verificar `systemctl status postgresql ollama central-comercial-av nginx`, `pg_lsclusters`, `/health`, espaço em disco e memória. Fazer backup PostgreSQL antes de migrations. Logs não devem conter credenciais ou dados pessoais desnecessários. Validar `alembic current`, o bind local e os estados das campanhas antes de operações. A sessão administrativa é mantida em memória e expira conforme `CENTRAL_AV_SESSION_TTL_SECONDS`; reiniciar a API encerra sessões ativas. Nginx permanece restrito a `127.0.0.1:8080` até eventual configuração futura de HTTPS e firewall.

Estado operacional atual: FastAPI e Nginx estão habilitados e ativos apenas em `127.0.0.1`; PostgreSQL e Ollama também permanecem locais. Use `journalctl -u central-comercial-av` para logs da API e `nginx -t` antes de qualquer alteração de proxy. Em futuro acesso sem SSH, será necessário HTTPS, revisão de cookies `Secure`, certificado e firewall.

Para validar a Etapa 7 sem tocar nos dados existentes, use apenas registros fictícios identificados e não execute DELETE de limpeza em cadastros do administrador. A simulação repetida de uma campanha já simulada não cria novas mensagens. Falhas de atualização por telefone/código duplicado retornam HTTP 409.

