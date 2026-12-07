# PCN V7 — Verificação técnica (07/12/2026)

## Testes com ficheiros históricos recuperados

Fontes usadas nesta verificação: exportações históricas CSV de atualização PAR (234 submissões) e pagamentos antigos (297 submissões) e a lista de 378 componentes de compensação. **Não foi utilizada a API Kobo autenticada nem os 110 registos atuais do novo formulário**: apenas o Streamlit publicado poderá lê-los através das Secrets configuradas pelo utilizador.

- 234 submissões PAR, 297 pagamentos antigos, 378 componentes previstas, processadas sem perder operações;
- valores históricos liquidados registados nos 297 pagamentos: 81 005 142 FCFA;
- total das 378 componentes previstas: 269 814 196 FCFA;
- a reconciliação automática produziu **703 identidades provisórias**, incluindo **205 com origem PAR** e **498 adicionais**. **Não são o número real nem definitivo de pessoas**: as ligações automáticas continuam incompletas;
- 231 PAP provisórios receberam pelo menos um pagamento positivo, não superior ao universo operacional do teste;
- 0 pagamentos antigos foram associados de forma inequívoca a obrigações da lista recente, evitando descontar pagamentos históricos indevidamente;
- os 290 bens do repeat PAR não foram transportados para estes CSV de teste: estão numa folha de Excel separada. É necessário confirmar que o JSON Kobo contém esses repeats na sincronização real; caso contrário, implementar leitura específica do roster.

## Testes sintéticos (4 passaram)

1. Um PAP com duas operações históricas + outro com duas operações entre formulários conta como dois PAP e quatro pagamentos.
2. Duas componentes com mesmo código de recibo são ambas preservadas; o pagamento não é multiplicado nem associado arbitrariamente.
3. Um PAP beneficiário sem registo PAR entra no universo operacional.
4. Duas submissões PAR reunidas por decisão persistente passam a um PAP mestre sem perder as duas entradas de bens.

## Verificação do código

`app.py`, `pcn_core.py`, `pcn_modelo.py`, `pcn_persistencia.py` e testes compilam. `app.py` inclui as funções do motor e não importa os três módulos auxiliares para iniciar. **A execução gráfica em Streamlit Cloud ainda não foi testada.**

## Pendências de validação

- Sincronizar e comparar 234/297/110/145/81 com os totais atuais do Kobo;
- confirmar a disponibilidade da lista em Media e o roster dos 290 bens;
- validar a correspondência dos PAP com origens diferentes e gravar decisões persistentes;
- aprovar intervalos oficiais de vagas;
- reconciliar cada pagamento com a obrigação e não publicar saldo por pagar antes disso;
- avaliar autorização institucional para apresentação pública dos nomes e compensações.
