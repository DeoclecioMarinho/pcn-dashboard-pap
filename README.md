# PCN — Sistema Integrado de Seguimento V4

**Versão de análise e testes internos — dezembro de 2026.** É um site Streamlit privado, não um sistema público em produção. Os dados contêm informações pessoais e financeiras.

## Acesso bloqueado / arranque simplificado no Windows

A mensagem **"Acesso bloqueado. Define APP_PASSWORD..."** significa que o servidor não recebeu a palavra-passe de acesso. A base de dados não foi perdida.

**Modo recomendado para utilização local:** faz duplo clique em `INICIAR_WINDOWS.bat`. O iniciador prepara o ambiente Python, solicita uma palavra-passe com pelo menos 12 caracteres (sem a mostrar), inicia o site apenas em `http://localhost:8501` e não guarda a palavra-passe em disco. Introduz no site a mesma palavra-passe que definiste quando o iniciador perguntou. É necessário defini-la novamente em cada arranque.

**Alternativa manual, no PowerShell (na pasta do projeto):**

```powershell
$env:APP_PASSWORD = "UMA_PALAVRA_PASSE_FORTE_COM_12_OU_MAIS_CARACTERES"
python -m streamlit run app.py
```

**Streamlit Community Cloud / alojamento:** configura `APP_PASSWORD = "..."` em **App settings > Secrets**. Em vez de criar um ficheiro secreto no repositório, usa o gestor de segredos da plataforma. Não publiques `data/`, `originais/`, a base SQLite, tokens ou credenciais num repositório público. A autenticação com uma palavra-passe partilhada é provisória e não substitui permissões por utilizador para produção.

## Regra operacional confirmada pela coordenação

- **Pagamento registado com valor positivo no formulário Kobo = compensação liquidada**. Na base histórica original há **297 registos, totalizando 81 005 142 FCFA**.
- **145 pagamentos**, equivalentes a **43 975 000 FCFA**, foram ligados automaticamente ao registo mestre com evidência suficientemente forte.
- Outros **152 pagamentos**, num total de **37 030 142 FCFA**, **foram pagos**, mas continuam por associar à pessoa no registo mestre; nunca os apresentar como *não pagos*.
- O formulário original foi usado em diferentes momentos. A vaga não é deduzida nem inventada; fica `POR_CLARIFICAR` até confirmação das datas/campanhas.
- A lista de **378 recibos previstos da 2.ª vaga** indica pagamentos planeados, **não** confirma que tenham ocorrido. O site pode consultar/submeter um CSV de registos reais do novo formulário em sessão ou consultar a API de leitura do Kobo.
- **A compensação de origem PRAE é paga pelo PCN.** A origem permanece visível em cada componente.

## Identidades e novas listas

- O formulário de Atualização do PAR é a fonte dos PAP confirmados, atualmente **222 identidades propostas**, após conciliar 234 submissões, sem descartar os 290 registos de bens do roster.
- **351 identidades provisórias** foram criadas a partir de listas de 2026 sem ligação segura ao formulário de Atualização. **Não significa que sejam inelegíveis**: os técnicos podem não ter registado esses PAP ou os seus bens na atualização.
- A revisão automática identificou **20 possíveis correspondências com PAP confirmados**. São hipóteses, não fusões; exigem confronto de identidade. O ficheiro `data/NOVOS_A_CONFIRMAR_V4.csv` contém recibos, contactos, valores, origem, suspeitas e campos de decisão.
- Há **13 conflitos entre submissões** da Atualização do PAR; são apresentados separadamente.
- **Um PAP = um ID mestre proposto; vários bens, componentes, pagamentos e reclamações.** IDs continuam propostos até a equipa aprovar a correspondência, mesmo quando já aparecem na ficha.

## Nova ficha individual

Pesquisar por nome, documento, telefone, ID mestre, códigos antigos ou código de recibo. A ficha mostra cinco separadores:

1. **Bens afetados**, incluindo roster histórico completo, sem multiplicar PAP.
2. **Compensações atribuídas**, com bens físicos e compensações de subsistência separadas, PCN/PRAE e montantes das listas reavaliadas.
3. **Pagamentos recebidos**, com todas as operações já liquidadas ligadas com segurança ao PAP, independente da vaga, e com a 2.ª vaga carregada da API ou CSV.
4. **Reclamações**, com os tratamentos associados pelo código da reclamação quando o PAP foi ligado com segurança.
5. **Identificação e histórico**, códigos antigos, UUIDs da atualização, dados de origem e alerta de revisão.

**Importante:** o valor total recebido na ficha é o mínimo já atribuído de forma segura à pessoa. Outros pagamentos *também liquidados* podem ainda estar entre as 152 operações sem ID associado. É incorreto subtrair indiscriminadamente esses pagamentos dos valores reavaliados de 2026: pode tratar-se de outra compensação/bem/época. O saldo por componente será calculado depois de associar cada pagamento à obrigação certa. Não é necessária uma nova confirmação de que o pagamento aconteceu.

## Executar em Windows

Com Python 3.11+ instalado, descompacta o pacote privado, e na pasta do projeto:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:APP_PASSWORD="DEFINIR_PALAVRA_PASSE_FORTE"
streamlit run app.py
```

Os dados históricos e a base SQLite já estão incluídos. Para **reconstruir localmente** a partir dos snapshots fornecidos:

```powershell
python construir_base.py
python preparar_v4.py
```

Para consultar submissões futuras da 2.ª vaga pela API Kobo (apenas leitura), define `KOBO_TOKEN_NOVO` (token renovado) e, se necessário, `KOBO_BASE_URL`. O formulário é `agy224ftGKYtHtwxx6VMUe`. Também podes importar um CSV de submissões reais no separador **Dados e sincronização**. Esta importação é temporária na sessão de navegação; o sistema ainda não mantém sincronização automática persistente.

## Arquivos importantes

- `app.py`: site e ficha PAP.
- `preparar_v4.py`: regras para liquidação e lista de identidades; não escreve no Kobo.
- `data/FICHA_PAP_RESUMO_V4.csv`: resumo por ID.
- `data/NOVOS_A_CONFIRMAR_V4.csv`: **351** identidades e campos para validação pela equipa.
- `data/PAGAMENTOS_LIQUIDADOS_V4.csv`: pagamentos históricos liquidados, com a ligação ou pendência do PAP, preservando UUIDs.
- `data/PCN_Seguimento_Integrado_V3.sqlite`: snapshot com tabelas V3 e tabelas V4 adicionais.
- `data/RESUMO_V4.json`: contagens e montantes auditáveis.
- `originais/`: cópias das fontes para rastreabilidade.

## Segurança e limites

**Não colocar num repositório público** o ZIP privado, ficheiros de `data/`, `originais/` ou fotografias. O acesso por uma palavra-passe partilhada é apenas provisório: antes de entrar em produção devem existir contas individuais, papéis diferenciados, HTTPS, backups e auditoria de alterações. Reclamações confidenciais requerem permissões e proteção próprias.

O site foi verificado por compilação e testes de consistência. A execução completa do Streamlit e a consulta real à API Kobo ainda não foram verificadas neste ambiente. Não foram efetuadas alterações no servidor Kobo.
