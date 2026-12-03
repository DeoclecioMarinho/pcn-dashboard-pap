# PCN/PRAE — Sistema Integrado de Seguimento V6 (edição integral reconstruída)

**Aplicação exclusivamente Web (GitHub + Streamlit Community Cloud).** Esta edição recupera o âmbito e as áreas do diagnóstico V6 de 03/12/2026 e reintroduz uma interface com indicadores, gráficos, filtros, ficha individual, reconciliação dos PAP, pagamentos, reclamações e diagnóstico das ligações. **Não é o ZIP binário original desaparecido nem substitui validação financeira**.

## Instalação — GitHub e Streamlit Cloud

1. Faz cópia de segurança do repositório atual.
2. Extrai o ZIP e carrega `app.py`, `kobo_api.py`, `motor.py`, `analise.py`, `requirements.txt`, `.gitignore`, `README.md`, `DIAGNOSTICO_V6.md` diretamente **na raiz** do repositório. O diretório `tests/` é opcional e serve só para verificar a lógica. **Não misturar `app.py` de uma versão com módulos de outra.**
3. Configura `app.py` como ficheiro principal do Streamlit.
4. Em Streamlit Cloud → Manage app → Settings → Secrets, guarda:

```toml
APP_PASSWORD = "PALAVRA_PASSE_ESCOLHIDA"
KOBO_TOKEN = "NOVO_TOKEN_PRIVADO"
KOBO_BASE_URL = "https://kf.kobotoolbox.org"
# Opcional: utilizadores apenas com indicadores agregados
VIEWER_PASSWORD = "PALAVRA_PASSE_DE_CONSULTA"
```

O servidor Kobo indicado é **um exemplo**: se os formulários estiverem noutro servidor, altera `KOBO_BASE_URL`. A palavra-passe aceita qualquer comprimento não vazio. Para segurança, usa uma palavra-passe forte. O token fica exclusivamente nas Secrets; nunca no GitHub.

5. Faz Commit e, se necessário, reinicia a aplicação. Consulta **Ligações Kobo** para ver os cinco estados e o resultado da tentativa de leitura do CSV da 2.ª vaga.

## Cinco formulários Kobo

| Fonte | UID |
|---|---|
| Atualização do PAR (referência dos PAP confirmados) | `aoVP6hNo7AVnZHfn4wfRXi` |
| Pagamentos antigos — usado em diversos momentos | `aT8W7Hx5DMt89PLPv5Tjqp` |
| Pagamentos recentes (com campo de vaga) | `agy224ftGKYtHtwxx6VMUe` |
| Registo de reclamações | `aZY9JySfeYVp6t8GuwKrok` |
| Seguimento/tratamento das reclamações | `aR6oJHJxqMy4wTBL58Jb9f` |

A lista prevista é procurada em Media do formulário recente com o nome exato `lista_pagamentos_vaga2.csv`. Se o Kobo apresentar anexos de outra forma, a área de ligação mostra a falha sem impedir a consulta dos outros formulários.

## Regras fundamentais preservadas

- O levantamento PAR de 2022 foi confirmado posteriormente com o **formulário de Atualização do PAR**, que é a referência prioritária de PAP confirmados. Os novos PAP, que não foram atualizados pelos técnicos, são **mantidos** e assinalados como provisórios, não eliminados.
- **PAP ≠ submissão ≠ bem**. Uma pessoa pode ter várias submissões de atualização por ter bens em diferentes lugares. Mantemos os bens do roster em linhas separadas, associados à identidade. A união de dois registos exige evidência forte; o mesmo nome não é suficiente.
- **Bens ≠ compensações**. O inventário e a reavaliação financeira de 2026 são fontes diferentes. Infraestruturas, árvores, terrenos e subsistência têm tratamentos separados.
- **Pagamentos positivos feitos no Kobo significam compensações liquidadas**, ainda que nem sempre seja possível identificar automaticamente o bem/obrigação exata. Vários pagamentos ao mesmo PAP podem ser legítimos.
- Os pagamentos do formulário antigo **não são rotulados automaticamente como primeira vaga**, porque foram recolhidos em momentos distintos. A vaga só aparece se existir informação explícita.
- As compensações herdadas do PRAE são mostradas como **origem PRAE / pagador PCN**.
- O valor previsto dos recibos **não equivale automaticamente ao saldo**. Só uma correspondência demonstrável pelo código do recibo permite indicar pagamento associado àquela obrigação; ainda assim a ligação pode precisar de validação.
- Reclamações e tratamentos relacionam-se **pelo código da reclamação**. Não se associam automaticamente a PAP só pelo nome. Informações de categorias sensíveis são reservadas.

## Funcionalidades Web

- **Visão geral:** indicadores e gráficos de compensações, pagamentos e reclamações.
- **Ficha individual do PAP:** identificação, bens, compensações previstas associadas, pagamentos recebidos e referências de origem.
- **Bens e compensações:** filtros por origem PCN/PRAE, tipo de ativo e situação da ligação; exportações CSV.
- **Pagamentos e vagas:** filtro por formulário, vaga explícita, montante; exportação CSV.
- **Reclamações:** registo e histórico das etapas de tratamento.
- **Qualidade:** possíveis identidades repetidas, pendências, submissões repetidas e códigos de recibo repetidos.
- **Ligações Kobo:** estado de cada formulário e da lista Media.
- **Consulta agregada:** opcional, com palavra-passe própria; não apresenta nomes ou tabelas individuais.

## Limitações que não devem ser ocultadas

1. Não foi efetuado teste autenticado no servidor Kobo do utilizador; a implantação precisa de validação após o Commit.
2. Os IDs operacionais são derivados das fontes na sessão, não um registo mestre persistente. Não devem ser tratados como IDs definitivos de cadastro.
3. O código tenta ler repetição de bens como lista de objetos da API Kobo. A estrutura real do formulário publicado precisa de ser verificada; nas exportações Excel recuperadas, os 290 bens encontravam-se numa folha separada e puderam ser unidos aos 234 registos através do UUID.
4. A ligação automática entre o histórico de pagamentos e os valores reavaliados não permite ainda calcular todos os saldos individuais com precisão.
5. Uma palavra-passe partilhada do Streamlit não equivale a autenticação institucional robusta; recomenda-se alojamento e base mestre privados para operação permanente, especialmente com reclamações sensíveis.
6. O dashboard mostra dados privados apenas após autenticação, mas o controlo completo de sessões, perfis e auditoria requer uma infraestrutura com identidade individual.

## Testes realizados

`python -m py_compile app.py kobo_api.py motor.py analise.py`

`python -m pytest tests/ -q` — 6 testes sintéticos passaram em 03/12/2026. Foram ainda processadas as exportações históricas recebidas: **234 atualizações / 290 linhas de bens / 297 pagamentos / 145 reclamações / 81 tratamentos**, e o CSV de **378 recibos**. Isto **não** substitui a execução end-to-end no Streamlit Cloud com o Kobo ao vivo.

## Ficheiros do pacote

`app.py`, `kobo_api.py`, `motor.py`, `analise.py`, `requirements.txt`, `.gitignore`, `README.md`, `DIAGNOSTICO_V6.md`, `tests/test_v6.py`.

**Não colocar dados pessoais, ficheiros `.xlsx`, `.csv`, `.db`, `.sqlite`, `.env` ou `secrets.toml` no repositório.**
