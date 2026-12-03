# PCN — Sistema Integrado de Seguimento (Web limpa)

Aplicação exclusiva **Streamlit Community Cloud** (ou outro servidor Streamlit), com leitura direta da **API v2 do KoboToolbox**. Não inclui dados de PAP, iniciadores `.bat`, PowerShell, SQLite ou ficheiros Excel.

## Conteúdo — apenas seis ficheiros

- `app.py` — autenticação e interface Streamlit
- `kobo_api.py` — consulta autenticada e paginada dos cinco formulários
- `motor.py` — reconciliação conservadora dos PAP, bens, pagamentos e reclamações
- `requirements.txt` — dependências
- `.gitignore` — bloqueia publicação acidental de dados/segredos
- `README.md` — estas instruções

## Publicação

1. No GitHub, abre o repositório `pcn-dashboard-pap` e remove os ficheiros das versões antigas. Faz uma cópia de segurança primeiro.
2. Coloca **estes seis ficheiros na raiz do repositório**, não a pasta contentora.
3. No Streamlit Community Cloud, seleciona `app.py` como ficheiro principal e reinicia/redeploy a aplicação.
4. Abre **Manage app → Settings → Secrets** e configura:

```toml
APP_PASSWORD = "DEFINE_UMA_PALAVRA_PASSE_COM_12_OU_MAIS_CARACTERES"
KOBO_TOKEN = "INSERE_AQUI_O_TOKEN_KOBO"
KOBO_BASE_URL = "https://kf.kobotoolbox.org"
```

**Ajusta** `KOBO_BASE_URL` para `https://eu.kobotoolbox.org` se os formulários estiverem no servidor europeu, ou para o teu domínio Kobo. Não publiques o token no GitHub nem no chat.

5. Acede à aplicação, entra com a palavra-passe e abre **Estado das ligações** para ver os cinco formulários.

## Fontes

| Fonte | UID |
|---|---|
| Atualização do PAR | `aoVP6hNo7AVnZHfn4wfRXi` |
| Pagamentos do formulário histórico | `aT8W7Hx5DMt89PLPv5Tjqp` |
| Pagamentos do formulário recente | `agy224ftGKYtHtwxx6VMUe` |
| Reclamações | `aZY9JySfeYVp6t8GuwKrok` |
| Seguimento de reclamações | `aR6oJHJxqMy4wTBL58Jb9f` |

## Regras e limites

- Uma identidade pode ter vários bens, pagamentos e registos de origem. Nunca se junta uma pessoa apenas por nome igual; conflitos ficam pendentes. Os IDs `PAP-...` são **identificadores operacionais provisórios**, não um cadastro mestre definitivo; podem mudar se surgirem novos documentos ou correções.
- Cada submissão distinta de pagamento com montante positivo é tratada como **compensação liquidada**, conforme a regra operacional PCN. Não se elimina um pagamento por haver outro com valor idêntico.
- O formulário histórico pode ter sido usado em vários momentos. A vaga fica «Por identificar» sem evidência adicional.
- Novos PAP podem surgir fora da atualização do PAR. Esta ausência não os exclui do seguimento, mas as listas externas **ainda não ligadas ao Kobo** não estão incluídas nesta versão.
- A versão lê o repeat `bens_afetados` a partir de submissões JSON, quando presente, sem contar cada linha de bem como um PAP.
- A correspondência reclamação-tratamento utiliza `id_reclamacao`; ligação reclamação-PAP apenas por nome **não é efetuada**.
- Totais são marcados como **parciais** quando alguma das cinco fontes falha.
- O sistema NÃO calcula saldos individuais por tipo de bem sem uma tabela de direitos e obrigações conciliada.
- A consulta é renovada por sessão a cada 5 minutos ou pelo botão **Atualizar dados Kobo**.
- Se os novos pagamentos estiverem apenas num CSV anexado ao formulário, é necessário configurar também a leitura autenticada dessa fonte. Não é legítimo afirmar que o endpoint de submissões os inclua.

## Segurança

`APP_PASSWORD` é uma proteção básica, **não substitui** acesso individual com contas e permissões, MFA, registo de auditoria e alojamento privado para dados pessoais/financeiros. Para uso institucional, recomenda-se servidor privado com controlo de acesso por utilizador. Os dados da API não são escritos no disco pelo código, e os conteúdos privados não utilizam cache partilhada.

## Validação

A aplicação e a reconciliação podem ser testadas com dados sintéticos sem ligação ao Kobo. A **ligação real aos cinco formulários ainda precisa de ser confirmada no Streamlit Cloud**, pois requer o teu token privado e permissões de acesso.
