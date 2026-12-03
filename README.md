# PCN / PRAE — Sistema Integrado V6 (correção ImportError)

## O que mudou
- Toda a implementação está num **único `app.py`**. Não existe `from kobo_api import ...` nem `from motor import ...`.
- Preservam-se as consultas aos cinco formulários Kobo, o tratamento do PAR, os bens, pagamentos, reclamações, indicadores e análise de potenciais duplicados da V6 anterior.
- Não se exigem 12 caracteres na APP_PASSWORD.
- Não há base de dados privada neste pacote.

## Atualização GitHub / Streamlit Cloud
1. Faz cópia do repositório (Code > Download ZIP).
2. No GitHub, **substitui o `app.py` na raiz** pelo deste pacote; mantém `requirements.txt` atualizado. Podes eliminar os antigos `kobo_api.py` e `motor.py` quando confirmares que o site funciona, pois já não são usados.
3. Faz **Commit changes** na branch usada pelo Streamlit.
4. Confirma que a aplicação aponta para `app.py` e utiliza essa branch; depois **Reboot app**.
5. Nas Secrets, mantém `APP_PASSWORD`, `KOBO_TOKEN` e `KOBO_BASE_URL` (servidor real do Kobo). Não as coloques no GitHub.
6. Testa a página «Ligações Kobo»; uma fonte sem acesso será assinalada e os totais serão apresentados como parciais.

A consulta autenticada ao teu Kobo não foi testada aqui. Uma falha futura deve ser diagnosticada pela última linha do traceback completo, sem divulgar tokens.
