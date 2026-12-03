# PCN/PRAE — Sistema Integrado de Seguimento V6 (reconstrução)

**Versão Web para GitHub e Streamlit Community Cloud.** Reconstruída em 03/12/2026 a partir do diagnóstico V6 enviado pelo utilizador, do código V5 recuperado e das regras acordadas. **Não é o ZIP binário original da V6**, que não estava disponível. Não contém ficheiros pessoais, chaves Kobo, instaladores Windows ou bases SQLite.

## Instalação

1. Guarda uma cópia do teu repositório antes de substituir qualquer ficheiro.
2. Extrai este ZIP e carrega o conteúdo de `PCN_V6_RECUPERADA_WEB/` **diretamente na raiz** do teu repositório GitHub (não carregues a pasta mãe).
3. No Streamlit Cloud, indica `app.py` como ficheiro principal.
4. Em **Manage app → Settings → Secrets**, introduz o seguinte, substituindo os valores entre aspas:

```toml
APP_PASSWORD = "TUA_PALAVRA_PASSE"
VIEWER_PASSWORD = "PALAVRA_PASSE_DIFERENTE_OPCIONAL"
KOBO_TOKEN = "TEU_NOVO_TOKEN_KOBO"
KOBO_BASE_URL = "https://kf.kobotoolbox.org"
```

`VIEWER_PASSWORD` é **opcional**. O perfil de consulta vê apenas indicadores agregados, sem nomes, tabelas de indivíduos ou exportações. `APP_PASSWORD` aceita qualquer comprimento não vazio. Usa uma palavra-passe forte apesar disso.

5. Confirma o servidor correto em `KOBO_BASE_URL`. Os formulários têm de estar acessíveis à mesma conta Kobo.
6. Faz redeploy e verifica **Ligações Kobo**; a opção de atualização lê novamente os formulários.

## Cinco formulários associados

- Atualização do PAR: `aoVP6hNo7AVnZHfn4wfRXi`
- Pagamentos históricos: `aT8W7Hx5DMt89PLPv5Tjqp`
- Pagamentos recentes: `agy224ftGKYtHtwxx6VMUe`
- Reclamações: `aZY9JySfeYVp6t8GuwKrok`
- Tratamento das reclamações: `aR6oJHJxqMy4wTBL58Jb9f`

A aplicação tenta também ler `lista_pagamentos_vaga2.csv` na **Media** do formulário recente pela API v2. Se o anexo estiver ausente ou não acessível, a aplicação deve continuar a mostrar as restantes fontes; a página **Ligações Kobo** apresenta a limitação.

## Regras de gestão

- **PAP**: uma pessoa pode ter diversos bens e vários pagamentos. Não se unem duas identidades só por terem o mesmo nome. IDs calculados em sessão são **provisórios** e podem mudar; ainda é necessário um registo mestre persistente e privado para a versão definitiva.
- **Fonte principal de confirmação**: formulário **Atualização do PAR**, posterior ao levantamento de 2022. A ausência do formulário não elimina os PAP de listas novas.
- **Bens**: inventário do PAR e avaliação/reavaliação são conceitos diferentes. Árvore, infraestrutura, terreno e subsistência ficam distintos.
- **Pagamentos**: uma submissão válida com montante positivo significa compensação **liquidada**; vários pagamentos à mesma pessoa não são automaticamente duplicações.
- **Vaga**: respeitar campo explícito. O formulário antigo foi usado em diversos momentos, por isso não presumir uma primeira vaga.
- **PCN/PRAE**: origem do direito pode ser PCN ou PRAE; **pagador é PCN**.
- **Compensações previstas**: valores do CSV Media. O total previsto não é um saldo. Não se deve deduzir o total histórico sem comprovar a obrigação financeira correspondente.
- **Reclamações**: seguimento ligado pelo código, não por nome do reclamante. Casos confidenciais não devem ser mostrados em dashboards de acesso geral.

## Limitações conhecidas

- A leitura em tempo real ainda não foi validada com o token real no servidor do utilizador.
- O motor de unificação não grava decisões num registo mestre persistente; os IDs operacionais podem mudar.
- A ligação do pagamento ao CSV pelo código do recibo é **indicativa** e deve ser confirmada antes de calcular um saldo por bem.
- Nem todas as versões Kobo podem representar os rosters da mesma forma; as colunas e listas em produção devem ser testadas.
- Não é uma plataforma multiutilizador com autenticação institucional e auditoria avançada. Para acesso duradouro e dados pessoais, usar infraestrutura privada e autenticação individual.

## Ficheiros incluídos

`app.py`, `kobo_api.py`, `motor.py`, `requirements.txt`, `.gitignore`, `README.md` e `DIAGNOSTICO_V6.md`. Nada precisa de ser executado no Windows.
