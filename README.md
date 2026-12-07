# PCN — Portal público de Compensações V6.2

Sistema de acompanhamento de PAP, bens, avaliações, liquidações e reclamações. Aplicação Streamlit de ficheiro único `app.py`, sem `from kobo_api import ...`; evita o erro de importação das versões anteriores.

## Instalação / atualização GitHub

1. Guardar cópia do repositório antes de substituir a aplicação.
2. Copiar `app.py` e `requirements.txt` para **a raiz** do repositório ligado ao Streamlit Cloud; substituir os existentes num único commit.
3. Nas Secrets manter `KOBO_TOKEN` e, se necessário, `KOBO_BASE_URL` (por omissão `https://kf.kobotoolbox.org`). Não publicar o token no GitHub.
4. Reiniciar a aplicação no Streamlit Cloud. Não existe ecrã de palavra-passe.
5. Confirmar em **Fontes e atualização** que os cinco formulários e o CSV em Media estão disponíveis. Dados dos formulários não são gravados no repositório.

## Vagas de pagamento por datas

O formulário antigo não tinha sempre o campo de vaga. A V6.2 identifica períodos cronológicos usando as datas reais disponíveis. **A separação automática por mais de 21 dias de inatividade é apenas exploratória, não designa vagas oficiais**. Para atribuir as vagas efetivas, preencher nas **Streamlit Secrets** intervalos que a equipa já tenha validado:

```toml
[[VAGAS_PAGAMENTO]]
nome = "1.ª vaga"
inicio = "2025-09-17"
fim = "2025-11-14"

[[VAGAS_PAGAMENTO]]
nome = "2.ª vaga"
inicio = "2026-04-24"
fim = "2026-07-10"
```

**Atenção:** as datas acima são **exemplos extraídos de agrupamentos temporais observados**, e **não confirmação oficial** de duas vagas. Devem ser substituídas pelos limites aprovados. Há também pagamentos isolados em janeiro/fevereiro de 2026. Não os encaixar numa vaga sem documentação. Em caso de contradição entre o intervalo e o campo explícito de vaga, a indicação explícita mantém-se e o caso é sinalizado na secção Pagamentos e vagas.

## Regras de reconciliação

- **Total de PAP operacional:** identidade única das atualizações PAR + identidades adicionais das listas definitivas e dos pagamentos (união, não soma de registos). Identidades ainda não relacionadas mantêm-se em separado, sem fusões por nome apenas. Total provisório enquanto não existir base mestre privada de reconciliação.
- **PAP que receberam:** pessoas únicas com pagamento positivo; pode ser inferior ao número de operações, porque um PAP pode receber mais de uma vez.
- **Bens:** inventário individual do PAR; um recibo não significa necessariamente um bem físico. Subsistência é componente de indemnização e não um bem físico.
- **Previsto vs pago:** o previsto da lista 2026 não é um saldo a pagar. Só há abatimento por obrigação após correspondência financeira verificada.
- **PRAE:** origem da compensação, com PCN como entidade pagadora.
- **Reclamações:** episódios reservados aparecem apenas em números agregados; sem exposição pública dos seus detalhes.
- **Acesso público:** não apresenta contacto, documento, fotografia nem identificadores privados em tabelas/exportações. A divulgação de nomes e valores deve ser validada pela UGP segundo as regras aplicáveis.

## Notas de validação

Código compilado; testes funcionais do motor com exportações históricas de 234 atualizações PAR, 297 pagamentos antigos e 378 referências de recibos; datas Excel e ISO; classificação com intervalos e sinalização de conflitos. Estes testes não substituem uma execução autenticada no Kobo nem uma conferência financeira de reconciliação por obrigação.
