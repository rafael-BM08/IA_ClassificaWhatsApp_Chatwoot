# Segurança da limpeza de homologação

A limpeza total está desabilitada por padrão e só pode ser habilitada com configuração explícita em ambiente de homologação. A API exige sessão HttpOnly, CSRF, perfil `ADMINISTRADOR`, reautenticação por senha e a confirmação literal `EXCLUIR TODOS OS DADOS`.

O frontend não informa tabelas nem recebe permissões de exclusão. O backend inventaria o schema e bloqueia qualquer tabela não classificada. A limpeza do painel não cria backup automático; não há execução como root/postgres nem alteração de sudoers.

A operação usa rate limit para tentativas, lock advisory entre processos, locks de tabela, FKs ativas e uma única transação. Em qualquer erro há rollback integral. O log registra o identificador do administrador e as contagens, sem registrar senha.
