# PCN — Sistema Integrado de Seguimento V3

**Versão de trabalho — 03/12/2026.** Não altera o servidor Kobo. Consolidação com base na **Atualização do PAR**, não na lista antiga de 2022. PCN paga compensações com origem PCN e PRAE.

## Fontes integradas

- Atualização do PAR (`aoVP6hNo7AVnZHfn4wfRXi`): 234 submissões, com roster de 290 bens.
- Pagamento original (`aT8W7Hx5DMt89PLPv5Tjqp`): 297 submissões. Foi usado em mais de um momento; **não** atribuír automaticamente todas à 1.ª vaga.
- Pagamento 2.ª vaga (`agy224ftGKYtHtwxx6VMUe`): lista prevista de 378 recibos. **Não foram fornecidas as submissões reais** da segunda vaga; importar CSV ou conectar API para ver as submissões.
- Registo de reclamações (`aZY9JySfeYVp6t8GuwKrok`): 145 reclamações.
- Seguimento de reclamações (`aR6oJHJxqMy4wTBL58Jb9f`): 81 tratamentos.
- Listas reavaliadas de 2026: 384 referências, 504 componentes financeiras com origem PCN ou PRAE e PCN como pagador.

## Regras de identidade

1. **Somente registos da Atualização PAR constituem a base de PAP confirmados**. O levantamento de 2022 é histórico, não cria automaticamente pessoas confirmadas.
2. As 234 submissões são agrupadas em 222 identidades propostas usando documentos e nomes consistentes, ou código PAR e nome consistente. Há 12 submissões agrupadas; os 290 bens originais permanecem ligados às suas submissões, sem se perderem com o agrupamento.
3. Os novos beneficiários das listas financeiras que não conseguem ser ligados com prova forte entram como **candidatos por confirmar**. Não são automaticamente declarados PAP confirmados. Possíveis coincidências apenas por nome/localidade são deixadas para verificação, para evitar fundir pessoas distintas.
4. Os IDs gerados são **propostos**. Antes de se tornarem chaves definitivas, guardar/certificar a tabela de correspondências. Se reconstruíres a base, confirma a preservação destes IDs.
5. Um PAP pode ter **vários bens**, **várias componentes financeiras**, **vários pagamentos** e **várias reclamações**. Uma reclamação pode ser anónima ou de não-PAP e ter vários tratamentos.

## Regras financeiras

- Valores de infraestruturas são os da **reavaliação**, com a subsistência discriminada.
- Árvores mantêm as quantidades e os valores explícitos das listas, com divergências sinalizadas; não inventar nem recalcular valores sem autorização.
- O histórico Kobo contém **submissões**, não pagamentos bancários validados. Os saldos permanecem sem valor confirmado até a equipa financeira validar os comprovativos e a ligação à componente específica.
- Não confundir várias submissões para o mesmo PAP com duplicações: podem representar bens diferentes, pagamentos parciais ou várias vagas.
- A vaga dos pagamentos do formulário antigo está marcada **MOMENTO_POR_CLARIFICAR**. No novo formulário, a segunda vaga está identificada pela origem do formulário.

## Executar em Windows

Dentro da pasta descompactada (Python 3.11+):

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:APP_PASSWORD="COLOCA_AQUI_UMA_PALAVRA_PASSE_FORTE"
streamlit run app.py
```

Opcional: para carregar a 2.ª vaga em tempo real, define `KOBO_BASE_URL` e um **token novo** `KOBO_TOKEN_NOVO` como variáveis de ambiente/segredos. A integração com Kobo é **apenas leitura**. O token antigo partilhado no chat deve ser revogado.

O site não foi executado neste ambiente porque o pacote `streamlit` não está instalado. O código passa na compilação Python e os testes da base. É uma versão para testes internos; a palavra-passe única não substitui SSO, perfis de acesso, auditoria e backups necessários em produção.

## Conteúdo

- `app.py`: site privado Streamlit, incluindo ficha individual do PAP, componentes, pagamentos históricos e 2.ª vaga, reclamações, qualidade de dados e importação da 2.ª vaga.
- `kobo.py`: consulta de API Kobo, sem escrita.
- `data/PCN_Seguimento_Integrado_V3.sqlite`: base integrada local.
- `data/*.csv`: cópias de trabalho (contêm dados pessoais).
- `originais/`: snapshots dos ficheiros de origem usados para reconstruir a base. As exportações XLSX originais foram convertidas em CSV sem perder as linhas nem os UUIDs.
- `construir_base.py`: recomposição local. Não escreve na API Kobo.
- `tests/`: testes de integridade.
- `Auditoria_Integracao_PCN_V3.xlsx`: resumo e exceções para a equipa.

## Segurança

**Privado**: contém nomes, documentos, telefones e valores financeiros. Não publicar `data/`, `originais/`, a base SQLite, ficheiros de reclamações nem o pacote completo num repositório público. Um site público não deve expor nenhuma destas bases. Proteger o servidor, usar HTTPS e acesso individual, e tratar separadamente reclamações confidenciais.
