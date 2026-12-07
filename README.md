# PCN — Portal público de compensações (V6.1)

Site de consulta por API dos cinco formulários Kobo. Público, sem palavra-passe de entrada. Apenas `KOBO_TOKEN` e `KOBO_BASE_URL` nas Secrets do Streamlit Cloud. Nunca publicar token ou bases de dados.

## Instalação
1. Substituir app.py e requirements.txt no GitHub, com commit.
2. Confirmar que as Secrets contêm KOBO_TOKEN e KOBO_BASE_URL. APP_PASSWORD não é necessária para esta versão.
3. Reiniciar a app no Streamlit Cloud.

## Proteção de dados
O portal mostra nomes e informações relativas às compensações, mas omite números de documento, contactos, coordenadas e detalhes sensíveis. Rever autorização e regras locais antes da publicação externa. A classificação automática de reclamações reservadas deve ser auditada com a equipa.

## Indicadores
Total operacional de PAP = confirmados na atualização PAR + novos da lista de compensações sem ligação demonstrada ao PAR. Este número continua provisório até existir identidade mestre persistente. Pagamentos positivos Kobo são considerados liquidados. Os saldos não são calculados sem reconciliação por obrigação.

## Limitações
Requer validação da ligação autenticada ao Kobo e do CSV de recibos anexado na Media. Grupos de bens com várias submissões não devem ser confundidos com PAP únicos. O filtro de vaga afeta os pagamentos e não o universo de PAP.
