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
    st.error('Acesso bloqueado: falta configurar APP_PASSWORD. No Windows, fecha esta página e inicia pelo ficheiro INICIAR_WINDOWS.bat. No servidor, define APP_PASSWORD nos segredos da aplicação. Não publiques o diretório data/.')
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
        result.append({'uuid':str(get(r,'_uuid','instanceID') or get(r,'_id')),'codigo_recibo':code,'id_pap':lookup.get(code,''),'vaga':str(get(r,'vaga_pagamento','vaga') or '2.ª vaga (formulário novo)'),'montante_submetido_fcfa':value,'data':str(get(r,'_submission_time','data_pagamento')),'estado':'LIQUIDADO_REGISTADO_KOBO' if value > 0 else 'SEM_PAGAMENTO_NESTA_SUBMISSAO','origem':'Kobo — Pagamentos 2.ª vaga'})
    df=pd.DataFrame(result)
    if len(df):df=df.drop_duplicates(subset='uuid',keep='last')
    return df

st.sidebar.title('PCN · Seguimento')
st.sidebar.caption('PCN paga as compensações com origem PCN e PRAE')
page=st.sidebar.radio('Menu',['Visão geral','Ficha do PAP','Bens e compensações','Pagamentos e vagas','Reclamações e tratamento','Identidades e qualidade','Dados e sincronização'])
if st.sidebar.button('Terminar sessão'):
    st.session_state.auth=False;st.rerun()
st.sidebar.caption('Pagamentos Kobo = liquidados. IDs de certas pessoas e associação por bem ainda por conciliar. Acesso restrito.')

s=load_summary()
pap=query('SELECT * FROM PAP_MESTRE')
regs=query('SELECT * FROM COMPENSACOES')
comp=query('SELECT * FROM COMPONENTES')
assets=query('SELECT * FROM BENS_AFETADOS')
pays=query('SELECT * FROM PAGAMENTOS_LIQUIDADOS_V4')
review=query('SELECT * FROM NOVOS_A_CONFIRMAR_V4')
profile_stats=query('SELECT * FROM FICHA_PAP_RESUMO_V4')
planned=query('SELECT * FROM PAGAMENTOS_PREVISTOS_VAGA2')
claims=query('SELECT * FROM RECLAMACOES')
follow=query('SELECT * FROM TRATAMENTOS')

@st.cache_data(show_spinner=False)
def load_v4():return json.loads((HERE/'data'/'RESUMO_V4.json').read_text(encoding='utf-8'))

sv4=load_v4()

def as_int(v):
    try:return int(float(str(v).replace(',','.')))
    except:return 0

def get_wave2():
    v=st.session_state.get('wave2')
    return v if isinstance(v,pd.DataFrame) else pd.DataFrame()

if page=='Visão geral':
    st.title('Visão geral · Seguimento de PAP e compensações')
    st.caption('O PCN efetua os pagamentos de compensações de origem PCN e PRAE. Uma submissão de pagamento Kobo com valor positivo representa compensação liquidada, conforme o procedimento da equipa.')
    a,b,c,d=st.columns(4)
    a.metric('PAP confirmados na Atualização do PAR',sv4['pap_par_confirmados'])
    b.metric('Identidades das listas recentes a conferir',sv4['pap_listas_recentes_a_confirmar'])
    c.metric('Pagamentos liquidados · formulário original',sv4['pagamentos_kobo_efetuados'])
    d.metric('Reclamações registadas',len(claims))
    a,b,c,d=st.columns(4)
    a.metric('Total liquidado no Kobo (original)',fmt(sv4['montante_kobo_efetivamente_registado_fcfa']))
    b.metric('Liquidado ligado a PAP mestre',fmt(sv4['montante_kobo_com_pap_associado_fcfa']))
    c.metric('Liquidado por ligar a um PAP',fmt(sv4['montante_kobo_sem_pap_associado_fcfa']))
    d.metric('Recibos previstos · nova vaga',len(planned))
    wave=get_wave2()
    if len(wave):
        valid=wave[wave.estado.eq('LIQUIDADO_REGISTADO_KOBO')]
        st.metric('Liquidado na 2.ª vaga (dados carregados nesta sessão)',fmt(pd.to_numeric(valid.montante_submetido_fcfa,errors='coerce').fillna(0).sum()))
        st.caption('O total da 2.ª vaga está limitado às submissões importadas na sessão; não está incluído no total histórico acima.')
    st.subheader('O que significa cada estado')
    st.info('**Liquidado:** pagamento com valor positivo registado no Kobo. **Por conciliar:** já pago, mas a identidade do beneficiário ou o bem específico ainda não ficou seguramente ligado à base mestre. **Previsto:** consta da lista de recibos e não equivale a pagamento.')
    a,b=st.columns(2)
    with a:
        st.subheader('Bens identificados no PAR atualizado')
        counts=pd.DataFrame([{'Categoria':k,'Registos':v} for k,v in s['tipos_bens_roster'].items()])
        st.bar_chart(counts.set_index('Categoria'))
    with b:
        st.subheader('Compensações reavaliadas por origem')
        st.bar_chart(regs.assign(valor=pd.to_numeric(regs.montante_avaliado_fcfa,errors='coerce').fillna(0)).groupby('projeto_origem').valor.sum())
    st.caption('Não calcular um saldo por bem subtraindo pagamentos históricos genéricos às avaliações de 2026: podem ser obrigações diferentes. A liquidação existe mesmo que a afetação a um bem esteja pendente.')

elif page=='Ficha do PAP':
    st.title('Ficha única do PAP')
    st.caption('Uma pessoa, vários bens, compensações, pagamentos liquidados e reclamações. A lista de 2026 também origina fichas, mesmo quando os técnicos não utilizaram a Atualização do PAR.')
    lookup=st.text_input('Procurar por nome, ID único, documento, telefone, código antigo ou código do recibo',placeholder='Ex.: P-48, PAP-PCN-000001, nome…')
    filtered=pap.copy()
    if lookup.strip():
        ids=set(filtered[filtered.apply(lambda r:simple(lookup) in simple(' '.join(str(r.get(c,'')) for c in ['id_pap','nome','localidade','doc','phone'])),axis=1)].id_pap)
        alias=query('SELECT DISTINCT id_pap,codigo_origem FROM CORRESPONDENCIAS')
        ids|=set(alias[alias.codigo_origem.map(lambda v:simple(lookup) in simple(v))].id_pap)
        codes=regs[regs.codigo_recibo.map(lambda v:simple(lookup) in simple(v))]
        ids|=set(codes.id_pap)
        filtered=filtered[filtered.id_pap.isin(ids)]
    if filtered.empty:st.warning('Sem correspondência segura. Verifica também a lista de identidades a confirmar.');st.stop()
    st.caption(f'{len(filtered)} ficha(s) encontradas')
    choices=filtered[['id_pap','nome','localidade']].apply(lambda r:f"{r['id_pap']} | {r['nome']} | {r['localidade']}",axis=1).tolist()
    chosen=st.selectbox('Selecionar PAP',choices,index=0)
    pid=chosen.split(' | ')[0]
    record=pap[pap.id_pap.eq(pid)].iloc[0]
    a=assets[assets.id_pap.eq(pid)];c=regs[regs.id_pap.eq(pid)];items=comp[comp.id_pap.eq(pid)]
    paid=pays[pays.id_pap.eq(pid)]
    planned_this=planned[planned.id_pap.eq(pid)]
    wave=get_wave2()
    wave_this=wave[wave.id_pap.eq(pid)] if len(wave) and 'id_pap' in wave.columns else pd.DataFrame()
    st.markdown(f"### {record['nome']}")
    st.write(f"**ID mestre proposto:** `{pid}` · **Localidade:** {record['localidade']} · **Origem das compensações:** {record['origem_compensacao'] or 'Por identificar'}")
    if record['estado_identidade']=='CONFIRMADO_ATUALIZACAO_PAR':
        st.success('Identidade baseada na Atualização do PAR. Os dados dos bens históricos e os valores reavaliados permanecem identificados pela respetiva fonte.')
    else:
        st.warning('Identidade proveniente das listas mais recentes, ainda sem ligação segura à Atualização do PAR. Isto não anula a compensação nem implica que a pessoa seja inválida.')
    c1,c2,c3,c4=st.columns(4)
    c1.metric('Compensações avaliadas (listas 2026)',fmt(pd.to_numeric(c.montante_avaliado_fcfa,errors='coerce').fillna(0).sum()))
    oldpaid=pd.to_numeric(paid.montante_liquidado_fcfa,errors='coerce').fillna(0).sum()
    c2.metric('Já liquidado e associado ao PAP (Kobo antigo)',fmt(oldpaid))
    c3.metric('Pagamentos liquidados ligados',len(paid))
    c4.metric('Bens no roster de atualização',len(a))
    if len(wave_this):
        v=wave_this[wave_this.estado.eq('LIQUIDADO_REGISTADO_KOBO')]
        st.metric('2.ª vaga carregada: valor liquidado deste PAP',fmt(pd.to_numeric(v.montante_submetido_fcfa,errors='coerce').fillna(0).sum()))
    st.caption('O montante recebido acima abrange apenas operações ligadas com segurança a este ID. Pagamentos ainda sem associação estão no histórico global; podem corresponder a este PAP e precisam de ligação antes de calcular o recebido total definitivo.')
    tabs=st.tabs(['Bens afetados','Compensações atribuídas','Pagamentos recebidos','Reclamações','Identificação e histórico'])
    with tabs[0]:
        st.markdown('**Bens registados no formulário de atualização**')
        show(a,['id_bem','categoria_bem','especificacao','quantidade','area_m2','estado','possivel_repeticao','uuid_registo'])
        if len(a)==0:
            st.info('Sem roster na Atualização do PAR. Consultar as compensações recentes abaixo; isto é esperado para alguns novos PAP não atualizados pelos técnicos.')
    with tabs[1]:
        st.markdown('**Compensações das listas reavaliadas (PCN e PRAE)**')
        show(c,['codigo_recibo','projeto_origem','categoria','montante_avaliado_fcfa','regra_ligacao'])
        st.markdown('**Parcelas discriminadas: bem físico, subsistência e outras componentes**')
        show(items,['id_componente','tipo_componente','descricao','quantidade','valor_avaliado_fcfa'])
        if len(planned_this):
            st.markdown('**Recibos da operação prevista**')
            show(planned_this,['codigo_recibo','projeto_origem','categoria','montante_previsto_fcfa','vaga_prevista'])
        st.caption('Valores reavaliados e recibos previstos não são somados entre si. Saldo por bem apenas após associação do pagamento à mesma componente.')
    with tabs[2]:
        st.markdown('**Pagamentos liquidados — formulário original Kobo**')
        show(paid,['id_pagamento','codigo_historico','nome_recolhido','familia','montante_liquidado_fcfa','modalidade','data_submissao','vaga_reconciliada','estado_pagamento_v4','uuid_kobo'])
        st.markdown('**Pagamentos da 2.ª vaga carregados nesta sessão**')
        if len(wave_this):show(wave_this)
        else:st.info('Não existem submissões da 2.ª vaga carregadas para esta ficha. A lista prevista de recibos não é um comprovativo de pagamento.')
        st.warning('Se a pessoa tiver um pagamento histórico ainda por associar ao ID mestre, esse valor não aparece nesta ficha. A ligação será feita sem alterar o pagamento que já foi realizado.') if record['estado_identidade']!='CONFIRMADO_ATUALIZACAO_PAR' else None
    with tabs[3]:
        cc=claims[claims.id_pap.eq(pid)]
        show(cc,['id_reclamacao','data_registo','categoria','prioridade','tem_tratamento','estado_vinculo'])
        if len(cc):
            codes=cc.id_reclamacao.tolist()
            show(follow[follow.id_reclamacao.isin(codes)],['id_reclamacao','estado','resultado','responsavel','data_resolucao','sla_cumprido'])
        st.caption('Reclamações sem correspondência segura ao PAP continuam no módulo de reclamações e não são apagadas.')
    with tabs[4]:
        st.write('**Identificação:**',{'documento':record['doc'],'telefone':record['phone'],'região':record['regiao'],'sector':record['sector'],'n.º atualizações PAR':record['n_atualizacoes']})
        st.markdown('**Códigos antigos e fontes**')
        show(query('SELECT fonte,codigo_origem,uuid,regra FROM CORRESPONDENCIAS WHERE id_pap = ?',(pid,)))
        show(query('SELECT uuid,codigo_par,nome_declarado,novo_ou_antigo_informado FROM CONFIRMACOES_PAR WHERE id_pap = ?',(pid,)))
        rr=review[review.id_provisorio.eq(pid)]
        if len(rr):
            st.markdown('**Verificação proposta para esta identidade**')
            show(rr[['prioridade','possiveis_ids_par_confirmado','indicadores_correspondencia','acao_sugerida','estado_revisao']])

elif page=='Bens e compensações':
    st.title('Bens afetados e compensações')
    st.caption('Bens do levantamento atualizado e componentes financeiras da reavaliação são tabelas distintas. Não duplicar o mesmo bem ao agregar.')
    source=st.selectbox('Origem',['Todas','PCN','PRAE'])
    group=comp if source=='Todas' else comp[comp.projeto_origem.eq(source)]
    st.metric('Componentes identificadas',len(group))
    st.metric('Total avaliado nas componentes',fmt(pd.to_numeric(group.valor_avaliado_fcfa,errors='coerce').fillna(0).sum()))
    show(group,['id_componente','id_pap','projeto_origem','categoria','tipo_componente','descricao','quantidade','valor_avaliado_fcfa','estado_validacao'])

elif page=='Pagamentos e vagas':
    st.title('Pagamentos liquidados e vagas')
    st.caption('Os registos com montante pago no Kobo representam compensações liquidadas. O formulário original foi usado em dois momentos e as vagas antigas não foram atribuídas por suposição.')
    c1,c2,c3=st.columns(3)
    c1.metric('Pagamentos Kobo original liquidados',sv4['pagamentos_kobo_efetuados'])
    c2.metric('Montante liquidado · Kobo original',fmt(sv4['montante_kobo_efetivamente_registado_fcfa']))
    c3.metric('Operações sem ID mestre seguro',sv4['pagamentos_kobo_sem_pap_associado'])
    st.warning(f"Existem {sv4['pagamentos_kobo_sem_pap_associado']} operações já pagas, no total de {fmt(sv4['montante_kobo_sem_pap_associado_fcfa'])}, que ainda não foram ligadas a uma identidade com segurança. Não são pagamentos pendentes: falta apenas conciliar a pessoa e/ou o bem.")
    tab1,tab2=st.tabs(['Pagamentos do formulário original','2.ª vaga — previsto e efetivamente registado'])
    with tab1:
        show(pays,['id_pagamento','id_pap','codigo_historico','nome_recolhido','familia','montante_liquidado_fcfa','modalidade','vaga_reconciliada','ligacao_pap','estado_pagamento_v4','uuid_kobo'],maxrows=400)
    with tab2:
        st.metric('Recibos previstos na nova lista',len(planned))
        v=get_wave2()
        if len(v):
            x=v[v.estado.eq('LIQUIDADO_REGISTADO_KOBO')]
            st.metric('Montante liquidado nas submissões carregadas da 2.ª vaga',fmt(pd.to_numeric(x.montante_submetido_fcfa,errors='coerce').fillna(0).sum()))
            count=x.groupby('codigo_recibo').size()
            if (count>1).any():st.warning(f'{int((count>1).sum())} códigos repetidos no Kobo (podem ser pagamentos parciais ou duplicações a verificar).')
            show(v)
        else:st.info('Ainda não foram carregadas submissões efetivas da 2.ª vaga. A lista de 378 recibos é apenas uma previsão.')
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
    st.title('Identidades a confirmar e controlo de qualidade')
    st.caption('As listas recentes têm valor próprio: uma pessoa pode não ter sido atualizada no PAR por falha de procedimento. O objetivo é ligar identidades, não excluir automaticamente beneficiários.')
    a,b,c=st.columns(3)
    a.metric('Identidades novas por confirmar',len(review))
    b.metric('Com possível correspondência no PAR',sv4['identidades_para_revisao_com_possivel_match'])
    c.metric('Pagamentos liquidados ainda sem PAP mestre',sv4['pagamentos_kobo_sem_pap_associado'])
    tab1,tab2,tab3=st.tabs(['Lista dos 351 novos','Conflitos na atualização','Pagamentos sem identidade ligada'])
    with tab1:
        search=st.text_input('Pesquisar na lista de identidades',placeholder='Nome, recibo, código ou localidade')
        levels=st.multiselect('Prioridade',sorted(review.prioridade.unique()))
        rr=review.copy()
        if levels:rr=rr[rr.prioridade.isin(levels)]
        if search.strip():rr=rr[rr.apply(lambda r:simple(search) in simple(' '.join(str(r.get(c,'')) for c in ['nome','id_provisorio','codigos_recibo','localidade','documento','telefone','possiveis_ids_par_confirmado'])),axis=1)]
        st.caption(f'{len(rr)} identidade(s) nesta seleção')
        show(rr,['prioridade','id_provisorio','nome','localidade','codigos_recibo','origem_pcn_prae','tipo_compensacao','montante_previsto_2026_fcfa','possiveis_ids_par_confirmado','indicadores_correspondencia','estado_revisao'],maxrows=600)
        st.download_button('Descarregar lista completa para revisão (CSV)',data=review.to_csv(index=False,sep=';').encode('utf-8-sig'),file_name='NOVOS_A_CONFIRMAR_V4.csv',mime='text/csv')
        st.info('Prioridade alta/média são indícios para revisão, não prova de duplicação. O ficheiro inclui colunas para a decisão da equipa e o ID definitivo.')
    with tab2:show(query('SELECT * FROM CONFLITOS_DE_IDENTIDADE'))
    with tab3:
        unlinked=pays[pays.id_pap.eq('')]
        show(unlinked,['id_pagamento','codigo_historico','nome_recolhido','documento_recolhido','localidade','familia','montante_liquidado_fcfa','uuid_kobo'],maxrows=300)
        st.info('Estes pagamentos já foram efetuados. A pendência é associar a pessoa ao registo mestre e, depois, o pagamento à compensação correta.')
    st.subheader('Outras exceções dos dados')
    errs=query('SELECT * FROM EXCECOES')
    kinds=st.multiselect('Tipos de exceção',sorted(errs.tipo.unique()))
    show(errs if not kinds else errs[errs.tipo.isin(kinds)],maxrows=600)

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
                st.success(f'{len(st.session_state["wave2"])} submissões carregadas. Registos com montante pago positivo contam como liquidados.')
            except Exception as e:st.error(f'Falhou a consulta à API: {type(e).__name__} — {str(e)[:180]}')
    st.info('Pagamento registado no Kobo = compensação liquidada. A validação pendente é a associação à identidade e à componente; por isso o saldo por bem mantém-se por conciliar.')
