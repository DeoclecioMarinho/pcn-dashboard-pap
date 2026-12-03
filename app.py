"""PCN — site privado de seguimento integrado. Executar: streamlit run app.py"""
from __future__ import annotations
import hmac, json, os, re, sqlite3, unicodedata
from pathlib import Path
from collections import Counter
import pandas as pd
import streamlit as st

HERE=Path(__file__).resolve().parent
DB=HERE/'data'/'PCN_Seguimento_Integrado_V3.sqlite'
st.set_page_config(page_title='PCN · Seguimento integrado',page_icon='📋',layout='wide')


def cfg(key,default=''):
    try:return os.environ.get(key) or st.secrets.get(key,default)
    except:return os.environ.get(key,default)

password=cfg('APP_PASSWORD')
if not password:
    st.error('Acesso bloqueado. Define APP_PASSWORD numa variável de ambiente ou em .streamlit/secrets.toml. Não publiques o diretório data/.')
    st.stop()
if not st.session_state.get('auth',False):
    st.title('PCN | Sistema integrado de seguimento')
    with st.form('login'):
        typed=st.text_input('Palavra-passe',type='password')
        sent=st.form_submit_button('Entrar')
    if sent:
        if hmac.compare_digest(typed,password):st.session_state.auth=True;st.rerun()
        else:st.error('Palavra-passe incorreta.')
    st.stop()

@st.cache_data(show_spinner=False,ttl=150)
def query(sql,params=()):
    with sqlite3.connect(DB) as con:return pd.read_sql_query(sql,con,params=params)

@st.cache_data(show_spinner=False)
def load_summary():return json.loads((HERE/'data'/'RESUMO.json').read_text(encoding='utf-8'))

def fmt(v):
    try:return f'{int(float(v)):,.0f}'.replace(',',' ')+' FCFA'
    except:return '—'

def simple(v):
    v=unicodedata.normalize('NFKD',str(v or '')).encode('ascii','ignore').decode().upper()
    return re.sub(r'[^A-Z0-9]+',' ',v).strip()

def show(df,cols=None,*,maxrows=1000):
    if len(df)==0:st.info('Sem registos para esta seleção.');return
    if cols:df=df[[c for c in cols if c in df.columns]]
    st.dataframe(df.head(maxrows),hide_index=True,use_container_width=True)

def flatten(r):
    out={}
    def walk(obj,prefix=''):
        if isinstance(obj,dict):
            for key,val in obj.items():walk(val,prefix+'/'+key if prefix else key)
        elif not isinstance(obj,list):out[prefix]=obj
    walk(r);return out

def get(r,*keys):
    for k in keys:
        for name,val in r.items():
            if (name==k or name.rsplit('/',1)[-1]==k) and val not in ('',None):return val
    return ''

def normalize_payments_kobo(records, expected):
    lookup=dict(zip(expected.codigo_recibo,expected.id_pap))
    result=[]
    for raw in records:
        r=flatten(raw)
        code=str(get(r,'codigo_recibo','id','codigo_pap','idpap','codigo_chave')).strip().upper().replace('/2026','')
        try:value=float(get(r,'Montante_pago','montante_pago','valor_pago') or 0)
        except:value=0
        result.append({'uuid':str(get(r,'_uuid','instanceID') or get(r,'_id')),'codigo_recibo':code,'id_pap':lookup.get(code,''),'vaga':str(get(r,'vaga_pagamento','vaga') or '2.ª vaga (formulário novo)'),'montante_submetido_fcfa':value,'data':str(get(r,'_submission_time','data_pagamento')),'estado':'SUBMETIDO_NAO_VALIDADO','origem':'Kobo — Pagamentos 2.ª vaga'})
    df=pd.DataFrame(result)
    if len(df):df=df.drop_duplicates(subset='uuid',keep='last')
    return df

st.sidebar.title('PCN · Seguimento')
st.sidebar.caption('PCN paga as compensações com origem PCN e PRAE')
page=st.sidebar.radio('Menu',['Visão geral','Ficha do PAP','Bens e compensações','Pagamentos e vagas','Reclamações e tratamento','Identidades e qualidade','Dados e sincronização'])
if st.sidebar.button('Terminar sessão'):
    st.session_state.auth=False;st.rerun()
st.sidebar.caption('Base de trabalho. IDs propostos e saldos não reconciliados. Dados pessoais — acesso restrito.')

s=load_summary()
pap=query('SELECT * FROM PAP_MESTRE')
regs=query('SELECT * FROM COMPENSACOES')
comp=query('SELECT * FROM COMPONENTES')
assets=query('SELECT * FROM BENS_AFETADOS')
pays=query('SELECT * FROM PAGAMENTOS_HISTORICOS')
planned=query('SELECT * FROM PAGAMENTOS_PREVISTOS_VAGA2')
claims=query('SELECT * FROM RECLAMACOES')
follow=query('SELECT * FROM TRATAMENTOS')

def get_wave2():
    v=st.session_state.get('wave2')
    return v if isinstance(v,pd.DataFrame) else pd.DataFrame()

if page=='Visão geral':
    st.title('Visão geral · PCN / PRAE')
    st.caption('Uma pessoa pode ter vários bens e várias operações de pagamento. O estado financeiro é conservador: os registos não são liquidações validadas.')
    a,b,c,d=st.columns(4)
    a.metric('PAP do PAR atualizado (identidades propostas)',s['pessoas_confirmadas_atualizacao'])
    b.metric('Novas identidades nas listas a confirmar',s['pessoas_novas_2026_ou_pendentes'])
    c.metric('Registos de pagamento anterior',s['pagamentos_original'])
    d.metric('Reclamações recebidas',s['reclamacoes'])
    a,b,c,d=st.columns(4)
    a.metric('Bens no roster PAR atualizado',s['bens_roster'])
    b.metric('Componentes avaliadas',s['componentes_financeiros'])
    c.metric('Recibos previstos — 2.ª vaga',s['recibos_previstos_vaga2'])
    d.metric('Reclamações com tratamento',s['reclamacoes_com_tratamento'])
    st.subheader('Bens confirmados no formulário de Atualização do PAR')
    counts=pd.DataFrame([{'Categoria':k,'Registos':v} for k,v in s['tipos_bens_roster'].items()])
    st.bar_chart(counts.set_index('Categoria'))
    st.subheader('Compensações reavaliadas por origem e tipo')
    x=regs.groupby(['projeto_origem','categoria'],as_index=False).agg(registos=('id_compensacao','count'),montante=('montante_avaliado_fcfa',lambda c:sum(int(float(v or 0)) for v in c)))
    show(x)
    st.info('Não subtrair o valor dos pagamentos históricos das avaliações de 2026 até confirmar a identidade do PAP, o bem e a operação financeira.')

elif page=='Ficha do PAP':
    st.title('Ficha integrada do PAP')
    st.caption('Pesquisa única: nome, ID proposto, código antigo do PAR ou código do recibo. O mesmo PAP mantém várias linhas de bens e pagamentos.')
    lookup=st.text_input('Pesquisar PAP ou código',placeholder='Ex.: nome, PAP-PCN-000001 ou P-48')
    filtered=pap.copy()
    if lookup.strip():
        ids=set(filtered[filtered.apply(lambda r:simple(lookup) in simple(r['id_pap']+' '+r['nome']+' '+r['localidade']+' '+r['doc']),axis=1)].id_pap)
        alias=query('SELECT DISTINCT id_pap,codigo_origem FROM CORRESPONDENCIAS')
        ids|=set(alias[alias.codigo_origem.map(lambda v:simple(lookup) in simple(v))].id_pap)
        filtered=filtered[filtered.id_pap.isin(ids)]
    if len(filtered)==0:st.warning('Não foi encontrado um PAP com esses dados.');st.stop()
    st.caption(f'{len(filtered)} identidade(s) encontradas')
    choices=filtered[['id_pap','nome','localidade']].apply(lambda r:f"{r['id_pap']} | {r['nome']} | {r['localidade']}",axis=1).tolist()
    chosen=st.selectbox('Selecionar ficha',choices,index=0)
    pid=chosen.split(' | ')[0]
    record=pap[pap.id_pap.eq(pid)].iloc[0]
    if record['estado_identidade']!='CONFIRMADO_ATUALIZACAO_PAR':st.warning('PAP incluído pelas listas recentes, mas ainda não associado com segurança à validação do PAR. Não marcar como identidade confirmada.')
    c1,c2,c3=st.columns(3)
    c1.metric('ID único proposto',pid)
    c2.metric('N.º de bens no roster',len(assets[assets.id_pap.eq(pid)]))
    c3.metric('Pagamentos históricos submetidos',len(pays[pays.id_pap.eq(pid)]))
    st.write(f"**PAP:** {record['nome']} · **Localidade:** {record['localidade']} · **Estado:** {record['estado_identidade']}")
    tabs=st.tabs(['Bens do PAR','Compensações recentes','Pagamentos','Reclamações','Códigos e atualizações'])
    with tabs[0]:show(assets[assets.id_pap.eq(pid)],['id_bem','categoria_bem','especificacao','quantidade','area_m2','estado','possivel_repeticao','uuid_registo'])
    with tabs[1]:
        show(regs[regs.id_pap.eq(pid)],['codigo_recibo','projeto_origem','categoria','montante_avaliado_fcfa','situacao','regra_ligacao'])
        show(comp[comp.id_pap.eq(pid)],['id_componente','tipo_componente','descricao','quantidade','valor_avaliado_fcfa','estado_validacao'])
    with tabs[2]:
        show(pays[pays.id_pap.eq(pid)],['id_pagamento','codigo_historico','familia','montante_submetido_fcfa','modalidade','vaga','validacao_financeira','uuid_kobo'])
        wave=get_wave2()
        if len(wave):show(wave[wave.id_pap.eq(pid)])
        show(planned[planned.id_pap.eq(pid)],['codigo_recibo','categoria','montante_previsto_fcfa','vaga_prevista','estado'])
    with tabs[3]:show(claims[claims.id_pap.eq(pid)],['id_reclamacao','categoria','prioridade','tem_tratamento','estado_vinculo'])
    with tabs[4]:
        show(query('SELECT fonte,codigo_origem,uuid,regra FROM CORRESPONDENCIAS WHERE id_pap = ?',(pid,)))
        show(query('SELECT uuid,codigo_par,nome_declarado,novo_ou_antigo_informado FROM CONFIRMACOES_PAR WHERE id_pap = ?',(pid,)))

elif page=='Bens e compensações':
    st.title('Bens afetados e compensações')
    st.caption('Bens do levantamento atualizado e componentes financeiras da reavaliação são tabelas distintas. Não duplicar o mesmo bem ao agregar.')
    source=st.selectbox('Origem',['Todas','PCN','PRAE'])
    group=comp if source=='Todas' else comp[comp.projeto_origem.eq(source)]
    st.metric('Componentes identificadas',len(group))
    st.metric('Total avaliado nas componentes',fmt(pd.to_numeric(group.valor_avaliado_fcfa,errors='coerce').fillna(0).sum()))
    show(group,['id_componente','id_pap','projeto_origem','categoria','tipo_componente','descricao','quantidade','valor_avaliado_fcfa','estado_validacao'])

elif page=='Pagamentos e vagas':
    st.title('Pagamentos · histórico e 2.ª vaga')
    st.caption('O formulário original foi usado em pelo menos dois momentos: por isso não atribuí uma vaga à força. A 2.ª vaga é separada pelo formulário de origem.')
    c1,c2,c3=st.columns(3)
    c1.metric('Histórico registado',len(pays))
    c2.metric('Histórico ligado a identidade',s['pagamentos_original_ligados'])
    c3.metric('Por associar',s['pagamentos_original_nao_ligados'])
    tab1,tab2=st.tabs(['Formulário original','Formulário 2.ª vaga'])
    with tab1:
        st.write('**Valores submetidos, não validados financeiramente:**',fmt(pd.to_numeric(pays.montante_submetido_fcfa,errors='coerce').fillna(0).sum()))
        show(pays,['id_pagamento','id_pap','codigo_historico','nome_recolhido','familia','montante_submetido_fcfa','vaga','estado_ligacao','validacao_financeira','uuid_kobo'])
    with tab2:
        st.metric('Recibos previstos',len(planned))
        v=get_wave2()
        st.metric('Submissões obtidas do novo formulário',len(v))
        if len(v):
            count=v.groupby('codigo_recibo').size()
            st.warning(f'{int((count>1).sum())} códigos com mais de uma submissão. Pode ser pagamento parcial ou duplicação: exige verificação.') if (count>1).any() else None
            show(v)
        show(planned,['codigo_recibo','id_pap','projeto_origem','categoria','montante_previsto_fcfa','estado'])

elif page=='Reclamações e tratamento':
    st.title('Reclamações e seu tratamento')
    st.caption('O código da reclamação é a chave dos tratamentos. Uma reclamação pode ter vários tratamentos; reclamantes não têm necessariamente de ser PAP.')
    a,b,c=st.columns(3)
    a.metric('Registadas',len(claims));b.metric('Com seguimento',sum(claims.tem_tratamento.eq('SIM')));c.metric('Sem seguimento',sum(claims.tem_tratamento.eq('NAO')))
    code=st.text_input('Pesquisar código da reclamação')
    cur=claims if not code else claims[claims.id_reclamacao.str.contains(code,case=False,regex=False)]
    show(cur,['id_reclamacao','localidade','categoria','prioridade','confidencial','tem_tratamento','estado_vinculo'])
    if len(cur):
        selected=st.selectbox('Consultar histórico de tratamento',cur.id_reclamacao.tolist())
        show(follow[follow.id_reclamacao.eq(selected)])
    st.caption('Os nomes e os dados de reclamações confidenciais não são apresentados nesta vista geral.')

elif page=='Identidades e qualidade':
    st.title('Identidades e qualidade de dados')
    st.caption('Casos duvidosos não são unidos automaticamente; o histórico permanece disponível e rastreável.')
    a,b,c=st.columns(3)
    a.metric('Atualizações do PAR unificadas',s['submissoes_atualizacao_unificadas'])
    b.metric('Conflitos entre atualizações',s['conflitos_atualizacao'])
    c.metric('Pagamentos sem ligação segura',s['pagamentos_original_nao_ligados'])
    st.subheader('Conflitos de identidade')
    show(query('SELECT * FROM CONFLITOS_DE_IDENTIDADE'))
    st.subheader('Exceções operacionais')
    types=st.multiselect('Filtrar problemas',sorted(query('SELECT DISTINCT tipo FROM EXCECOES').tipo.tolist()))
    e=query('SELECT * FROM EXCECOES')
    show(e if not types else e[e.tipo.isin(types)],maxrows=800)
    st.info('As correspondências propostas precisam de uma aprovação formal antes de servirem como chave permanente para pagamentos.')

elif page=='Dados e sincronização':
    st.title('Fontes e sincronização do Kobo')
    st.write('**Fontes do sistema:** validação PAR, roster de bens, formulário histórico de pagamentos, nova lista de compensações, formulário da 2.ª vaga, reclamações e tratamentos.')
    st.code('Atualização PAR: aoVP6hNo7AVnZHfn4wfRXi\nPagamento original: aT8W7Hx5DMt89PLPv5Tjqp\nPagamento 2.ª vaga: agy224ftGKYtHtwxx6VMUe\nReclamações: aZY9JySfeYVp6t8GuwKrok\nTratamentos: aR6oJHJxqMy4wTBL58Jb9f',language='text')
    st.caption('A base histórica está em SQLite e é uma fotografia datada, não sincronizada automaticamente. O novo formulário pode ser consultado com um token novo e seguro.')
    csvfile=st.file_uploader('Importar exportação CSV do formulário da 2.ª vaga (somente nesta sessão)',type='csv')
    if csvfile:
        import io
        raw=csvfile.getvalue(); preview=None
        for enc in ['utf-8-sig','cp1252']:
            try:
                preview=pd.read_csv(io.BytesIO(raw),sep=None,engine='python',dtype=str,keep_default_na=False,encoding=enc).to_dict('records');break
            except Exception:pass
        if preview is None:st.error('Não foi possível ler o CSV.')
        else:
            st.session_state['wave2']=normalize_payments_kobo(preview,planned)
            st.success(f'{len(st.session_state["wave2"])} submissões do novo formulário carregadas nesta sessão.')
    if st.button('Consultar pagamento da 2.ª vaga na API Kobo (somente leitura)'):
        from kobo import fetch_submissions
        token=cfg('KOBO_TOKEN_NOVO')
        host=cfg('KOBO_BASE_URL','https://kf.kobotoolbox.org')
        if not token:st.error('Define KOBO_TOKEN_NOVO num segredo, nunca no código.')
        else:
            try:
                records=fetch_submissions(host,'agy224ftGKYtHtwxx6VMUe',token)
                st.session_state['wave2']=normalize_payments_kobo(records,planned)
                st.success(f'{len(st.session_state["wave2"])} submissões carregadas. Ainda por validar financeiramente.')
            except Exception as e:st.error(f'Falhou a consulta à API: {type(e).__name__} — {str(e)[:180]}')
    st.warning('Site de consulta, não um sistema bancário. Sem validação financeira, o saldo liquidado não é apresentado como definitivo.')
