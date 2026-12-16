# INVICTUS MANAGER

## Instalação
1. Instale as dependências: `pip install -r requirements.txt`.
2. Configure `DISCORD_TOKEN` e `GUILD_ID` nas variáveis de ambiente da hospedagem.
3. Inicie com `python main.py`.

## Intenções e permissões do Discord
No Developer Portal > Bot, habilite **Server Members Intent**. O código também solicita Message Content Intent porque o projeto possui o comando de prefixo `.expo`. Para rastrear convites, o bot precisa da permissão **Manage Server / Gerenciar servidor**. Nos canais de publicação, precisa de View Channel, Send Messages e Embed Links. Para o botão de convite, precisa de Create Invite no canal onde o painel foi publicado.

## Painel do dono
`/paineldono` abre a central administrativa. A área **Sistema de INVITES** permite publicar/editar mensagens independentes para Regras Invites, Central Invites e Eventos Invites. Para cada publicação, informe o ID do canal, título, descrição, cor hexadecimal e rodapé. A publicação existente é editada no mesmo canal quando possível, evitando duplicação.

A publicação da Central Invites inclui botões reais: **Convidar um amigo**, **Meus convites** e **Ranking**. O primeiro cria um convite permanente e exclusivo no canal da publicação. Os outros consultam os registros existentes.

A área **Publicar candidatura** permite criar publicações separadas para ADM e Analista, cada uma com seu botão próprio. O comando `/publicar_candidatura` também abre esse menu.

## Rastreamento de convites
O rastreamento usa os usos dos convites antes/depois da entrada. O Discord pode não permitir atribuição em vanity URLs, convites temporários ou quando a API não informa a mudança de uso; portanto, a atribuição não é garantida em 100% dos casos.

## Observações
- O banco SQLite é criado em `data/invictus.sqlite3` automaticamente.
- Os dois IDs de acesso principal ao painel estão configurados no código, conforme o projeto recebido.
- O ZIP foi validado com compilação sintática de `main.py`. A conexão real com o Discord e os componentes precisam ser testados no servidor com o token e permissões da aplicação.
