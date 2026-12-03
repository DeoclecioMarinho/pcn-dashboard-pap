# PCN/PRAE — V6 integral, correção de importação

Esta é a **versão integral** do dashboard, não uma interface simplificada.
O ficheiro `app.py` incorpora o código completo e compatível de `kobo_api.py`,
`motor.py` e `analise.py`. Por isso **não depende** desses três ficheiros
no GitHub, mesmo que permaneçam versões antigas no repositório.

## Instalação no GitHub / Streamlit Cloud

1. Na raiz do repositório `pcn-dashboard-pap`, substitui `app.py`
   pelo desta pasta e atualiza `requirements.txt`.
2. Faz **Commit changes**, verifica o commit no ramo que o Streamlit utiliza,
   e depois **Reboot app** no Streamlit Cloud.
3. Mantém nas Secrets `APP_PASSWORD`, `KOBO_TOKEN` e `KOBO_BASE_URL`.
   `VIEWER_PASSWORD` é opcional. Nunca publiques o token.
4. Não carregues a pasta de dados pessoais no GitHub.

Podes deixar os antigos `kobo_api.py`, `motor.py` e `analise.py` no repositório:
esta versão do `app.py` usa as versões compatíveis incorporadas.

## Validação

Foram testados a compilação do código e os módulos incorporados, bem como
os seis testes locais de lógica da V6. O arranque no teu Streamlit Cloud
e a autenticação da API Kobo não foram verificados nesta sessão.

Se persistir um erro, o log completo deverá indicar o tipo exato de
`ImportError` ou outra exceção.
