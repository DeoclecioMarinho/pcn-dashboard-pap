# PCN — V7 | Cadastro e pagamentos consolidados

Esta versão **substitui a abordagem de ligar tabelas diretamente no dashboard** por um motor separado de reconciliação. Os cinco formulários Kobo continuam a ser consultados pela API, sem alteração ou importação das submissões originais. O ZIP não contém dados pessoais, tokens ou bases privadas.

## Ficheiros para GitHub

**Opção recomendada:** subir `app.py` e `requirements.txt` à raiz, e manter os restantes ficheiros de código e testes incluídos. `app.py` incorpora o motor e **não precisa de importar `kobo_api.py`, `motor.py` ou `pcn_modelo.py`**, para evitar os problemas de importação que já ocorreram. Os módulos separados são mantidos para auditoria e testes, mas não são necessários ao arranque do portal.

Configurar em Streamlit Secrets:

```toml
KOBO_BASE_URL = "https://kf.kobotoolbox.org" # adaptar ao servidor REAL dos formulários
KOBO_TOKEN = "INSERIR_NAS_SECRETS_E_NUNCA_NO_GITHUB"

# OPCIONAL — ligação só de leitura para decisões de identidade aprovadas
# PCN_DATABASE_READ_URL = "postgresql://..."

# OPCIONAL — vagas oficiais, quando os períodos forem validados pela UGP
# [[VAGAS_PAGAMENTO]]
# nome = "1.ª vaga"
# inicio = "2025-09-01"
# fim = "2025-10-01"
```

Não acrescentar datas fictícias como vagas oficiais. Se não houver períodos validados, os pagamentos sem indicação explícita permanecem «Por identificar». A aplicação mostra períodos cronológicos para revisão.

## Consolidação

1. A atualização PAR identifica PAP; 234 submissões não significam 234 pessoas distintas.
2. Ambos os formulários de pagamento alimentam uma tabela única de operações: um PAP pode ter várias operações.
3. A lista da secção Media do formulário recente `lista_pagamentos_vaga2.csv` alimenta as componentes de compensação. A origem é PCN ou PRAE e o pagador é PCN.
4. O universo de PAP é a união de identidades únicas da atualização, de ambos os formulários de pagamento e das listas recentes.
5. Os bens do roster PAR são **entradas de inventário**. Quantidade física só é computada quando o campo quantidade estiver efetivamente preenchido.
6. Subsistência e aluguer são **componentes financeiras**, não bens físicos.
7. Pagamento positivo em Kobo é liquidado. Não deduzir automaticamente de obrigações previstas sem correspondência inequívoca. A aplicação não publica «saldo por pagar» ainda não validado.
8. Reclamações são ligadas aos tratamentos por código interno mas exibidas apenas por temas, situações e totais; casos sensíveis são agregados.

## Identidade mestre persistente — opcional, mas recomendado

O Streamlit Community Cloud não deve ser considerado armazenamento permanente. Para guardar decisões validadas, usar **PostgreSQL privado externo**, sem credenciais de escrita no portal público.

Criar tabela `pcn_identidades_validadas` com `pcn_persistencia.SQL_SCHEMA` e criar uma credencial com permissões **apenas de SELECT** para `PCN_DATABASE_READ_URL`.

Cada decisão associa uma **referência imutável de submissão Kobo** (`ref_fonte`, como `par:<uuid>`) a um **ID mestre** escolhido e validado pela equipa (`PAPM-000001`, etc.). Não usar apenas nomes. Os registos não fundidos automaticamente continuam visíveis e contam como identidades provisórias até à validação.

Para gravar decisões a partir de um ambiente privado, preencher `scripts/modelo_decisoes.csv` (colunas `ref_fonte,id_mestre,decisao_por,motivo`) e executar:

```bash
PCN_DATABASE_WRITE_URL='postgresql://...' python scripts/importar_decisoes.py decisoes.csv
```

O operador deve confirmar que as referências pertencem à mesma pessoa, e que não existem documentos contraditórios. Os conflitos são assinalados. **Nunca carregar o CSV com decisões e dados pessoais para o GitHub público.**

## Filtros

Os filtros de região, localidade, categoria e número de **entradas** de inventário selecionam o mesmo conjunto de PAP em todas as páginas; ao filtrar por bens, os pagamentos mostrados pertencem a esses PAP, não necessariamente apenas àquele bem. A origem PCN/PRAE é um atributo das componentes de compensação e **não deve ser imputada a pagamentos históricos sem uma associação financeira segura**. A vaga filtra pagamentos pela data oficial validada ou indicação expressa.

## Diagnóstico e testes

- Testes sintéticos: `python tests/test_modelo.py`
- Teste histórico local (se existirem exportações na pasta `/mnt/data`): `python tests/test_historico.py`
- O motor não foi autenticado no Kobo do utilizador nesta execução; os totais atuais devem ser verificados no Streamlit após a publicação.
- A reconciliação automática sem decisões validadas **pode sobrecontar pessoas** (especialmente listas recentes sem referência PAR); os números não são cadastro final.
- Os 290 bens do roster no Excel histórico estão numa folha separada e **não são reproduzidos pelo CSV de testes offline**. A leitura Kobo em JSON permite recuperar repeats aninhados se presentes nas submissões; confirmar essa estrutura no servidor real.

## Limitação decisiva

Esta entrega constrói a **camada consolidada e um dashboard funcional de verificação**, não um cadastro de PAP definitivo. Antes da publicação de taxas de cobertura ou saldos oficiais, validar duplicações, identificadores por fonte, importação de bens e associação financeira de cada obrigação. Para publicação de nomes, avaliações e valores de compensação é também necessária autorização institucional, e nunca devem ser mostrados contactos/documentos ou detalhes de reclamações sensíveis.
