# PCN · Sistema Integrado de Seguimento V6 — Web profissional

Aplicação Streamlit para os cinco formulários KoboToolbox. **Não inclui dados pessoais nem token.**

## Configuração

Coloca **app.py**, **requirements.txt** e **.gitignore** na raiz do repositório GitHub. O sistema é autocontido: já não importa `kobo_api.py`, `motor.py` ou `analise.py`. Podes remover os ficheiros antigos do repositório para evitar confusões.

Streamlit Cloud → Manage app → Settings → Secrets:

```toml
APP_PASSWORD = "ESCOLHE_TUA_PALAVRA_PASSE"
KOBO_TOKEN = "TOKEN_NOVO_DO_KOBO"
KOBO_BASE_URL = "https://kf.kobotoolbox.org"
# VIEWER_PASSWORD = "OUTRA_PALAVRA_PASSE"
```

O endereço base tem de corresponder ao servidor real dos formulários. Faz commit e reboot da aplicação. O token não deve ser partilhado no GitHub. Protege a aplicação e o acesso ao repositório, pois os dados incluem documentos, contactos, informações financeiras e reclamações.

## Cinco formulários

- Atualização do PAR: `aoVP6hNo7AVnZHfn4wfRXi`
- Pagamento histórico Lote I: `aT8W7Hx5DMt89PLPv5Tjqp`
- Pagamento recente: `agy224ftGKYtHtwxx6VMUe`
- Registo reclamações: `aZY9JySfeYVp6t8GuwKrok`
- Tratamento reclamações: `aR6oJHJxqMy4wTBL58Jb9f`

A lista de compensações será lida de `lista_pagamentos_vaga2.csv` no **Media** do formulário recente. Se não estiver disponível, os pagamentos históricos e as reclamações continuam consultáveis, mas os valores previstos não são apresentados como completos.

## Definições e limitações

O PAR 2022 é referência histórica; a confirmação do PAP vem do formulário de atualização, quando existente. PAP novos da reavaliação recente são conservados como identidades provisórias, não descartados.

Um PAP pode ter vários bens e várias operações de pagamento. Valores positivos registados no Kobo são liquidados. **Montantes previstos** e **montantes liquidados** não são automaticamente subtraídos para produzir saldo ou taxa de execução: só uma correspondência comprovada por obrigação permite essa operação.

O PCN é a entidade pagadora das compensações de origem PCN e PRAE. A vaga do formulário histórico não é assumida automaticamente.

IDs gerados automaticamente em sessão são operacionais, não definitivos: para edições, correções e decisões de reconciliação persistentes, será necessária base mestre privada.

Trata-se de uma aplicação de consulta, não de registo de pagamentos. Não altera dados do Kobo.

## Testes

O código foi verificado por compilação Python e o motor por testes com dados sintéticos. O servidor Kobo real e o ambiente Streamlit Cloud ainda dependem de validação na instalação.
