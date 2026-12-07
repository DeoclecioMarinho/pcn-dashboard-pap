# PCN — Portal público de compensações (V6.4)

Atualização à V6.3: reconciliação de obrigações, pagamentos e bens; páginas de consulta mais orientadas para decisões, preservando o painel de reclamações.

## Instalação na Streamlit Community Cloud
1. Fazer backup do repositório `pcn-dashboard-pap`.
2. Extrair este ZIP e colocar `app.py`, `requirements.txt` e `.gitignore` **na raiz** do repositório; substituir `app.py` e `requirements.txt` anteriores no mesmo commit.
3. Manter os Secrets existentes: `KOBO_TOKEN`, `KOBO_BASE_URL` (servidor real do formulário). A aplicação não pede palavra-passe pública.
4. Fazer commit e reiniciar a aplicação. Pode usar «Sincronizar Kobo» no menu lateral.
5. Na página «Fontes e atualização», verificar se os cinco formulários aparecem como ligados; os valores de referência históricos fornecidos pela coordenação são 234, 297, 110, 145 e 81. Se o Kobo tiver mais respostas, a diferença pode ser normal.

## Formulários
- Atualização do PAR: `aoVP6hNo7AVnZHfn4wfRXi`
- Pagamentos históricos: `aT8W7Hx5DMt89PLPv5Tjqp`
- Pagamentos recentes: `agy224ftGKYtHtwxx6VMUe`
- Reclamações: `aZY9JySfeYVp6t8GuwKrok`
- Tratamentos: `aR6oJHJxqMy4wTBL58Jb9f`

## Configuração opcional das vagas oficiais
Nas Secrets da aplicação, depois de confirmar com a UGP os intervalos de pagamento, pode adicionar:

```toml
[[VAGAS_PAGAMENTO]]
nome = "1.ª vaga"
inicio = "AAAA-MM-DD"
fim = "AAAA-MM-DD"

[[VAGAS_PAGAMENTO]]
nome = "2.ª vaga"
inicio = "AAAA-MM-DD"
fim = "AAAA-MM-DD"
```

Substituir as datas de exemplo por datas reais (não são intervalos válidos prontos a utilizar). Sem configuração, os períodos cronológicos são apresentados «por validar» e não são classificados automaticamente como vagas oficiais.

## Regras operacionais
- Universo de PAP: união de identidades encontradas na atualização, nos pagamentos de **ambos** os formulários e na lista de compensações. Identidades não confirmadas podem estar sobrecontadas; não considerar como cadastro definitivo sem auditoria.
- Pagamentos positivos são considerados liquidados, e uma pessoa pode receber em várias operações.
- Recibo e código de PAP são referências distintas. Não atribuir pagamento a bem específico sem prova da obrigação.
- Um mesmo código de recibo pode ter **várias componentes**: não eliminar componentes apenas por terem o mesmo código; evitar repetir montante pago por várias componentes.
- Subsistência e rendimentos são componentes de compensação, não bens físicos; uma linha de inventário PAR pode representar várias unidades.
- Na página inicial, filtros de origem, categoria e localização podem deixar pagamentos históricos «sem classificação» de fora da seleção. O total global permanece disponível na página de pagamentos.
- Reclamações reservadas ficam apenas nos totais agregados; não publicar textos livres nem contactos/documentos.
- A fonte de valores previstos é um CSV alojado na Media do formulário de pagamentos recentes: `lista_pagamentos_vaga2.csv`. A app não contém bases pessoais nem publica o token.

## Testes
Executados testes sobre CSV históricos de 234 submissões PAR, 297 submissões de pagamentos antigos e 378 referências previstas, além de testes sintéticos para código de recibo repetido, valores, filtro e vaga. O formulário recente, atualmente com 110 submissões, **não foi consultado ao vivo nesta sessão**. Validar as cinco fontes em produção antes de usar os indicadores em documentos oficiais.

## Limitações
Esta versão não grava decisões manuais de identidade nem substitui uma base mestre persistente privada. Por isso, o número operacional de PAP e a atribuição financeira por bem ainda requerem validação. O site não modifica submissões Kobo.
