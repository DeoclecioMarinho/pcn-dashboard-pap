# Diagnóstico técnico — Sistema Integrado de Seguimento PCN/PRAE

**Data do trabalho: 3 de dezembro de 2026.** Diagnóstico feito com exportações históricas recuperadas e com o código da versão V5. **Não foi efetuada consulta autenticada em tempo real ao Kobo**, porque o token privado do utilizador não está disponível nesta sessão.

## Problemas identificados

- **Duplicação da identidade**: uma pessoa com bens em diferentes locais pode ter várias submissões. O número de submissões não representa o número de PAP distintos.
- **Bens ≠ pessoas**: uma pessoa pode possuir vários bens em diferentes locais; cada bem precisa de um identificador próprio ligado ao PAP.
- **Inventário ≠ reavaliação**: a confirmação do PAR posterior a 2022 não pode substituir automaticamente a reavaliação de infraestruturas de 2026. Bens que não constam da nova lista não são automaticamente considerados «pagos», «excluídos» ou «sem direito».
- **Plano ≠ pagamento**: listas de recibos apresentam valores previstos e componentes, enquanto o formulário histórico contém pagamentos realizados. Não se deve subtrair o primeiro ao segundo sem prova da mesma obrigação.
- **Projeto de origem ≠ pagador**: obrigações de origem PRAE podem ser pagas pelo PCN; a origem deve manter-se visível.
- **Vagas não estão normalizadas**: o formulário histórico pode incluir pagamentos realizados em vários momentos. Uma vaga só pode ser atribuída por campo explícito ou validação posterior.
- **Reclamações e tratamentos**: devem ser reunidos por código da reclamação, mantendo as diferentes etapas e evitando a divulgação de dados confidenciais.
- **Identidades provisórias**: para aplicar correções de forma definitiva e conservar um identificador estável, é indispensável uma base mestre privada persistente.

## Verificação com as exportações disponibilizadas

| Fonte | Registos | Interpretação |
|---|---:|---|
| Atualização do PAR | 234 | Submissões, não 234 pessoas necessariamente |
| Bens na repetição do PAR | 290 | Bens registados em vários PAP |
| Formulário histórico de pagamentos | 297 | Total declarado pago: **81 005 142 FCFA** |
| Reclamações | 145 | 80 têm pelo menos um tratamento identificado nas exportações utilizadas |
| Tratamentos | 81 | Um tratamento sem correspondência de código na exportação consultada |
| Lista de compensações/recibos | 378 | Previsto na lista: **269 814 196 FCFA** |
| Origem PCN (lista) | 195 componentes | Pagador indicado na lista: PCN |
| Origem PRAE (lista) | 183 componentes | Pagador indicado na lista: PCN |

O motor V6 produziu **660 identidades operacionais provisórias** ao cruzar os conjuntos disponíveis, das quais **439 não têm confirmação pela fonte de atualização do PAR**, e **217 pares** para revisão por indícios de duplicação. Estes números não representam um cadastro definitivo: são resultados de uma reconciliação prudente que deixa casos duvidosos separados. O histórico de pagamento não está ainda financeiramente ligado por código às componentes previstas na lista recente: **não é correto declarar que todos os pagamentos históricos reduziram essas novas obrigações**.

As exportações do PAR e pagamentos históricos foram obtidas em **24/11/2026**; a lista CSV foi disponibilizada em **25/11/2026**; as exportações de reclamações e tratamentos, em **03/12/2026**. Estes totais podem mudar após uma sincronização real com o Kobo.

## Implementado na versão V6

- Interface profissional com menu lateral, indicadores, gráficos, filtros e vistas específicas de árvores, infraestruturas, componentes, PAP, pagamentos, reclamações e qualidade.
- Leitura de cinco formulários Kobo, mantendo as credenciais em Secrets.
- Procura da lista de compensações prevista no separador **Media** do formulário recente, sem incluir ficheiros privados no repositório.
- Correspondências de PAP com regras conservadoras, lista exportável de possíveis duplicações e histórico das referências originais.
- Separação de valor previsto, valor registado como pago e valor pago vinculado à obrigação.
- Vagas apenas quando explícitas nos dados e reclamações conciliadas pelo seu código.
- Acesso opcional para TTLs/parceiros apenas aos indicadores agregados (`VIEWER_PASSWORD`).
- A palavra-passe principal definida nas Secrets é aceite independentemente do seu comprimento.
- Sete testes sintéticos de lógica passaram; motor também testado com exportações históricas. **Não foi testada uma implantação autenticada no servidor do utilizador.**

## O que ainda é necessário para uma versão definitiva

1. Fonte original do **estudo PAR 2022** e a sua chave/código de referência por PAP/bem.
2. Confirmação da **lista definitiva de reavaliações 2026** no Kobo, incluindo infraestruturas, árvores, subsistência e alugueres.
3. Confirmação dos campos de **vaga, código de compensação e código do recibo** no formulário de pagamentos recentes (e de como se relacionam com a lista).
4. Validação dos pares suspeitos e criação de um **registo mestre persistente privado**, com aliases antigos e histórico das decisões.
5. Conferência financeira com recibos e registos contabilísticos antes de publicar saldos ou taxas de execução oficiais.

A instalação da V6 pode ser feita diretamente no GitHub/Streamlit sem instalar aplicações Windows. A página **«Ligações Kobo»** indicará as fontes efetivamente acessíveis e os limites.
