"""PCN/PRAE V6 — sistema integrado Web. Sem bases locais privadas no GitHub."""
from __future__ import annotations
import hmac
import os
import time
from datetime import datetime, timezone
from collections import Counter

import pandas as pd
import plotly.express as px
import streamlit as st

from kobo_api import FORMULARIOS, KoboError, carregar, ler_csv_media
from motor import consolidar, enriquecer_previsoes, nome
from analise import construir_indice, incluir_identidades_das_listas, resumo_por_pessoa, estado_reclamacoes, agregados

st.set_page_config(page_title="PCN | Sistema Integrado V6", page_icon="📊", layout="wide", initial_sidebar_state="expanded")
st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&display=swap');
html, body, [class*="css"], [data-testid="stAppViewContainer"] {font-family:'DM Sans',sans-serif;}
[data-testid="stAppViewContainer"] {background:#f6f8fb;}
[data-testid="stSidebar"] {background:#0f2440;}
[data-testid="stSidebar"] * {color:#e9eff8 !important;}
[data-testid="stSidebar"] div[data-testid="stRadio"] label {padding:8px 4px;}
.block-container {max-width:1500px;padding-top:1.3rem;padding-bottom:2rem;}
h1,h2,h3 {letter-spacing:-.02em;color:#152941;}
h1 {font-size:2rem !important;font-weight:750 !important;}
h2 {font-size:1.34rem !important;}
[data-testid="stMetric"] {background:white;border:1px solid #e4e9f1;border-radius:13px;padding:16px 18px;box-shadow:0 2px 10px rgba(20,38,70,.025);}
[data-testid="stMetricLabel"] {font-size:0.82rem;}
[data-testid="stMetricValue"] {font-size:1.45rem;}
div[data-testid="stVerticalBlockBorderWrapper"] {background:white;border-color:#e1e8f0;border-radius:14px;}
[data-testid="stDataFrame"] {border:1px solid #e6ebf2;border-radius:9px;}
.pcn-kicker {letter-spacing:.11em;text-transform:uppercase;color:#467399;font-size:.72rem;font-weight:700;margin-bottom:.4rem;}
.pcn-hero {background:linear-gradient(105deg,#123454,#1b4b67);padding:20px 25px;color:white;border-radius:16px;margin-bottom:20px;}
.pcn-hero h2 {color:white!important;margin:0;font-size:1.5rem!important;}
.pcn-hero p {color:#d5e4ec;margin:.25rem 0 0;font-size:.87rem;}
.pcn-eyebrow {font-size:.8rem;color:#708296;}
.pcn-pill {background:#e8f1f4;color:#20506e;padding:3px 9px;border-radius:25px;font-size:.75rem;}
</style>""", unsafe_allow_html=True)


def secret(key, default=""):
    try:
        value=st.secrets.get(key, os.getenv(key, default))
        return str(value or "").strip()
    except (FileNotFoundError, KeyError, RuntimeError):
        return str(os.getenv(key,default)).strip()


def login():
    pw=secret("APP_PASSWORD")
    if not pw:
        st.error("Acesso reservado. Configura APP_PASSWORD nas Secrets do Streamlit.")
        st.stop()
    if st.session_state.get('logged'):
        return
    st.markdown('<div class="pcn-kicker">Unidade de Gestão do Projeto</div>', unsafe_allow_html=True)
    st.title("PCN · Sistema Integrado de Seguimento")
    st.caption("Acesso reservado aos dados dos PAP, compensações, pagamentos e reclamações.")
    with st.form('login'):
        entered=st.text_input("Palavra-passe",type="password")
        submitted=st.form_submit_button("Entrar",type="primary")
    if submitted:
        viewer=secret("VIEWER_PASSWORD")
        if hmac.compare_digest(entered.encode(),pw.encode()):
            st.session_state['logged']=True;st.session_state['role']='gestao';st.rerun()
        elif viewer and not hmac.compare_digest(viewer.encode(),pw.encode()) and hmac.compare_digest(entered.encode(),viewer.encode()):
            st.session_state['logged']=True;st.session_state['role']='consulta';st.rerun()
        else:
            st.error("Palavra-passe incorreta.")
    st.stop()


def money(v):
    try:
        if v is None or pd.isna(v):return "—"
        return f"{float(v):,.0f}".replace(","," ")+" FCFA"
    except (ValueError,TypeError):return "—"


def table(rows, cols=None, key=None, height=380):
    if rows is None or len(rows)==0:
        st.info("Não há registos disponíveis para os filtros atuais.")
        return pd.DataFrame()
    df=pd.DataFrame(rows)
    if cols: df=df[[c for c in cols if c in df.columns]]
    st.dataframe(df,hide_index=True,use_container_width=True,height=height,key=key)
    return df


def export(rows,filename,key,label="Exportar CSV"):
    if not rows:return
    st.download_button(label,pd.DataFrame(rows).to_csv(index=False).encode('utf-8-sig'),
                       file_name=filename,mime='text/csv',key=key)


def section(title,detail=None):
    st.subheader(title)
    if detail:st.caption(detail)


def panel_intro(title,subtitle):
    st.markdown('<div class="pcn-hero"><h2>'+title+'</h2><p>'+subtitle+'</p></div>',unsafe_allow_html=True)


def get_data(base,token):
    with st.spinner("A sincronizar dados de cinco formulários Kobo..."):
        fontes,estados=carregar(base,token)
        data=consolidar(fontes)
        try:
            previstos,estado=ler_csv_media(base,token,FORMULARIOS['pagamentos_recentes'][1])
        except (KoboError,Exception) as e:
            # A falha de uma lista externa não impede as restantes áreas de funcionar.
            previstos=[];estado=f"Indisponível: {type(e).__name__}. Verificar anexo e servidor."
        data=enriquecer_previsoes(data,previstos)
        consolidado=construir_indice(data)
        consolidado=incluir_identidades_das_listas(data,consolidado)
        fichas=resumo_por_pessoa(data,consolidado)
        return {'raw':data,'previstos':consolidado,'fichas':fichas,'estado':estados,'media':estado,
                'atualizado':datetime.now(timezone.utc).strftime('%d/%m/%Y, %H:%M UTC')}


login()
token=secret('KOBO_TOKEN')
base=secret('KOBO_BASE_URL','https://kf.kobotoolbox.org') or 'https://kf.kobotoolbox.org'
if not token:
    st.error('Configura KOBO_TOKEN nas Secrets. Nunca coloques o token no GitHub.')
    st.stop()
if not base.startswith('https://'):
    st.error('KOBO_BASE_URL deve começar por https://.')
    st.stop()

role=st.session_state.get('role','gestao')
viewer=role=='consulta'
with st.sidebar:
    st.markdown('## PCN · Seguimento')
    st.caption('Compensações · PAP · Reclamações')
    st.divider()
    opcoes=['Visão geral'] if viewer else [
        'Visão geral','Ficha individual do PAP','Bens e compensações','Pagamentos e vagas',
        'Reclamações e tratamentos','Qualidade e duplicações','Ligações Kobo']
    pagina=st.radio('Navegação',opcoes,label_visibility='collapsed')
    st.divider()
    st.caption('Origem das obrigações: PCN e PRAE')
    st.caption('Entidade pagadora: PCN')
    if st.button('↻  Sincronizar Kobo',use_container_width=True):
        st.session_state.pop('pcn_data',None)
        st.session_state.pop('pcn_at',None)
        st.rerun()
    if st.button('Terminar sessão',use_container_width=True):
        for k in ('logged','role','pcn_data','pcn_at'):st.session_state.pop(k,None)
        st.rerun()

# Só os dados da própria sessão. Uma nova sessão consulta novamente o Kobo.
if 'pcn_data' not in st.session_state or time.monotonic()-st.session_state.get('pcn_at',0)>300:
    try:
        st.session_state['pcn_data']=get_data(base,token)
        st.session_state['pcn_at']=time.monotonic()
    except Exception as exc:
        st.error('Falha ao preparar a informação do Kobo. Verifica a página de logs do Streamlit.')
        st.exception(exc)
        st.stop()

p=st.session_state['pcn_data']; r=p['raw']; s=r['stats']
prev=p['previstos']; fichas=p['fichas']; pagos=r['pagamentos']; bens=r['bens']
status=p['estado']; falhas=[x for x in status if x.get('Estado')!='Ligado']

st.markdown('<div class="pcn-kicker">PCN / PRAE · Sistema de seguimento V6</div>',unsafe_allow_html=True)
if falhas:
    st.warning(f"{len(falhas)} de 5 ligações Kobo indisponíveis. Alguns indicadores são parciais; consulta 'Ligações Kobo'.")

if pagina=='Visão geral':
    panel_intro('Painel de gestão das compensações','Visão consolidada dos beneficiários, bens afetados, pagamentos e reclamações. Atualização: '+p['atualizado'])
    a,b,c,d=st.columns(4)
    a.metric('Identidades operacionais',f"{s.get('pap',0):,}".replace(',',' '))
    b.metric('Pagamentos registados',s.get('pagamentos_positivos',0))
    c.metric('Valor liquidado no Kobo',money(s.get('pago',0)))
    d.metric('Reclamações recebidas',s.get('reclamacoes',0))
    a,b,c,d=st.columns(4)
    a.metric('Bens do PAR atualizado',s.get('bens',0))
    b.metric('Referências previstas',s.get('referencias_previstas',0))
    c.metric('Montante previsto nas listas',money(s.get('total_previsto',0)))
    d.metric('PAP sem confirmação PAR',s.get('pap_sem_par',0))
    st.caption('Os valores previstos não são um saldo por pagar. Pagamentos positivos registados no Kobo são considerados liquidados, mas só são associados a uma obrigação quando existir correspondência demonstrável.')
    st.divider()
    left,right=st.columns([1.15,1])
    with left:
        section('Compensações por origem e categoria','Valores previstos nas listas de recibos')
        if prev:
            d=pd.DataFrame(prev)
            grouped=d.groupby(['Origem','Categoria'],dropna=False)['Previsto (FCFA)'].sum().reset_index()
            fig=px.bar(grouped,x='Categoria',y='Previsto (FCFA)',color='Origem',barmode='group',
                       labels={'Previsto (FCFA)':'FCFA'},color_discrete_sequence=['#225e79','#cc9a4f'])
            fig.update_layout(margin=dict(l=0,r=0,t=5,b=15),legend_title_text='',height=330,plot_bgcolor='white')
            st.plotly_chart(fig,use_container_width=True)
        else: st.info('Lista prevista ainda não disponível em Media Kobo.')
    with right:
        section('Histórico de pagamentos','Submissões dos formulários anterior e recente')
        if pagos:
            grouped=pd.DataFrame(pagos).groupby('Fonte',dropna=False)['Montante (FCFA)'].sum().reset_index()
            fig=px.bar(grouped,x='Fonte',y='Montante (FCFA)',text_auto='.2s',
                       labels={'Montante (FCFA)':'FCFA'},color_discrete_sequence=['#225e79'])
            fig.update_layout(margin=dict(l=0,r=0,t=5,b=15),height=330,plot_bgcolor='white')
            st.plotly_chart(fig,use_container_width=True)
        else: st.info('Sem pagamentos acessíveis nos formulários Kobo.')
    reclam=estado_reclamacoes(r)
    st.divider()
    section('Reclamações e tratamento')
    x,y,z=st.columns(3)
    x.metric('Reclamações com tratamento',reclam['com_tratamento'])
    y.metric('Sem tratamento identificado',reclam['sem_tratamento'])
    z.metric('Tratamentos sem reclamação ligada',reclam['tratamentos_orfaos'])
    if not viewer:
        section('Últimos registos de pagamento','Não equivale a pagamentos distintos por PAP')
        recent=sorted(pagos,key=lambda x:str(x.get('Data') or ''),reverse=True)[:25]
        table(recent,height=260)

elif pagina=='Ficha individual do PAP':
    panel_intro('Ficha individual do PAP','Uma pessoa, vários bens, várias compensações e vários pagamentos — sem apagar os registos originais.')
    if not fichas:st.warning('Ainda não há identidades carregadas.')
    else:
        query=st.text_input('Pesquisar pelo nome, ID, código do PAP, documento, telefone ou localidade',placeholder='Introduz um nome ou código...')
        filtro=st.selectbox('Situação da confirmação',['Todos','Atualizado','Sem atualização PAR'])
        candidatos=[x for x in fichas if (filtro=='Todos' or x.get('PAR')==filtro)]
        if query:
            q=nome(query)
            candidatos=[x for x in candidatos if q in nome(' '.join(str(x.get(k,'')) for k in ('Nome','ID','Código PAP','Documento','Telefone','Localidade')))]
        st.caption(f'{len(candidatos)} identidade(s) encontradas. IDs operacionais provisórios; não são identificadores definitivos de cadastro.')
        if candidatos:
            opcoes={x['ID']:x for x in candidatos}
            chosen=st.selectbox('Selecionar PAP',list(opcoes),format_func=lambda x:f"{opcoes[x]['Nome']}  ·  {opcoes[x].get('Código PAP','')}  ·  {x}")
            row=opcoes[chosen]
            st.subheader(row.get('Nome','(sem nome)'))
            st.caption(f"ID operativo {chosen} · {row.get('PAR','')} · {row.get('Registos fonte',0)} referência(s) nas fontes")
            c1,c2,c3,c4=st.columns(4)
            c1.metric('Bens no PAR',row['N.º bens PAR'])
            c2.metric('Pagamentos registados',row['N.º pagamentos'])
            c3.metric('Valor recebido',money(row['Liquidado registado (FCFA)']))
            c4.metric('Compensações previstas associadas',row['Referências financeiras associadas'])
            with st.container(border=True):
                st.markdown('**Identificação**')
                st.write({'Código histórico':row.get('Código PAP') or '—','Documento':row.get('Documento') or '—',
                          'Telefone':row.get('Telefone') or '—','Região':row.get('Região') or '—',
                          'Sector':row.get('Sector') or '—','Localidade':row.get('Localidade') or '—'})
            tabs=st.tabs(['Bens afetados','Compensações previstas','Pagamentos recebidos','Referências da identidade'])
            with tabs[0]:table([x for x in bens if x.get('PAP')==chosen],height=330)
            with tabs[1]:
                rows=[x for x in prev if x.get('PAP associado')==chosen]
                table(rows,height=330)
                if not rows:st.caption('A ausência de correspondência não significa ausência de direito. Novas listas podem ainda não estar associadas ao PAP confirmado.')
            with tabs[2]:
                rows=[x for x in pagos if x.get('PAP')==chosen]
                table(rows,height=330)
                st.caption('Só são somados a esta ficha os pagamentos cuja identidade foi associada de forma suficientemente forte.')
            with tabs[3]:
                source=next((x for x in r['pessoas'] if x['ID']==chosen),{})
                for ref in source.get('Observações',[]):st.code(ref)
                st.caption('Reclamações sem identificador comum não são associadas apenas pela coincidência do nome.')

elif pagina=='Bens e compensações':
    panel_intro('Bens afetados e compensações','Inventário do PAR confirmado e reavaliações recentes são fontes distintas.')
    tab_b,tab_p=st.tabs(['Inventário de bens','Lista financeira prevista'])
    with tab_b:
        st.metric('Linhas de bens registadas',len(bens))
        tipos=sorted(set(str(x.get('Tipo') or '') for x in bens if x.get('Tipo')))
        chosen=st.multiselect('Tipo de bem',tipos,default=[])
        rows=[x for x in bens if not chosen or x.get('Tipo') in chosen]
        table(rows,height=440)
        export(rows,'PCN_bens_par.csv','export_bens')
    with tab_p:
        if prev:
            a,b,c=st.columns(3)
            projeto=a.selectbox('Origem da compensação',['Todas']+sorted(set(str(x.get('Origem') or '') for x in prev)))
            categoria=b.selectbox('Categoria',['Todas']+sorted(set(str(x.get('Categoria') or '') for x in prev)))
            estado=c.selectbox('Associação',['Todas']+sorted(set(str(x.get('Estado associação') or '') for x in prev)))
            rows=[x for x in prev if (projeto=='Todas' or x.get('Origem')==projeto) and (categoria=='Todas' or x.get('Categoria')==categoria) and (estado=='Todas' or x.get('Estado associação')==estado)]
            a,b,c=st.columns(3)
            a.metric('Referências',len(rows))
            b.metric('Previsto nas referências',money(sum(x.get('Previsto (FCFA)') or 0 for x in rows)))
            c.metric('Com PAP associado',sum(bool(x.get('PAP associado')) for x in rows))
            table(rows,height=450)
            export(rows,'PCN_compensacoes_previstas.csv','export_prev')
        else:st.warning('A lista de recibos da Media Kobo ainda não foi obtida. O inventário PAR continua disponível.')

elif pagina=='Pagamentos e vagas':
    panel_intro('Pagamentos e vagas','Registos Kobo com montante positivo são tratados como compensações liquidadas.')
    a,b,c=st.columns(3)
    a.metric('Operações positivas',s.get('pagamentos_positivos',0))
    b.metric('Montante liquidado registado',money(s.get('pago',0)))
    c.metric('Pagamentos com vaga explícita',sum(x.get('Vaga') not in ('','Por identificar',None) for x in pagos))
    c1,c2,c3=st.columns(3)
    source=c1.selectbox('Formulário de origem',['Todos']+sorted(set(x.get('Fonte') for x in pagos)))
    vag=c2.selectbox('Vaga',['Todas']+sorted(set(str(x.get('Vaga') or 'Por identificar') for x in pagos)))
    estat=c3.selectbox('Liquidação',['Todos','Liquidado','Montante a verificar'])
    rows=[x for x in pagos if (source=='Todos' or x.get('Fonte')==source) and (vag=='Todas' or str(x.get('Vaga'))==vag) and (estat=='Todos' or x.get('Liquidação')==estat)]
    st.metric('Valor filtrado',money(sum(x.get('Montante (FCFA)') or 0 for x in rows if (x.get('Montante (FCFA)') or 0)>0)))
    table(rows,height=490)
    export(rows,'PCN_pagamentos.csv','export_pay')
    st.info('O formulário histórico foi utilizado em vários momentos. Não se atribui automaticamente a 1.ª vaga aos seus pagamentos. Vários pagamentos ao mesmo PAP podem ser legítimos.')

elif pagina=='Reclamações e tratamentos':
    panel_intro('Reclamações e respetivo tratamento','Ligações pelo código da reclamação; registos sensíveis protegidos.')
    ss=estado_reclamacoes(r)
    a,b,c,d=st.columns(4)
    a.metric('Reclamações',ss['registadas'])
    b.metric('Com seguimento',ss['com_tratamento'])
    c.metric('Sem tratamento identificado',ss['sem_tratamento'])
    d.metric('Tratamentos sem ligação',ss['tratamentos_orfaos'])
    codigo=st.text_input('Pesquisar pelo código da reclamação ou localização')
    rr=[x for x in r['reclamacoes'] if not codigo or codigo.casefold() in ' '.join(str(x.get(k,'')) for k in ('ID reclamação','Região','Sector','Localidade')).casefold()]
    table(rr,height=360)
    if rr:
        ids=sorted(set(str(x.get('ID reclamação') or '') for x in rr if x.get('ID reclamação')))
        if ids:
            escolhido=st.selectbox('Consultar histórico de tratamento',ids)
            tratamento=[x for x in r['tratamentos'] if str(x.get('ID reclamação') or '')==escolhido]
            section('Etapas de tratamento — '+escolhido)
            table(tratamento,height=275)
    st.caption('Uma reclamação pode ter vários tratamentos. Uma reclamação sem tratamento identificado pode estar pendente de sincronização ou não ter sido acompanhada neste formulário.')

elif pagina=='Qualidade e duplicações':
    panel_intro('Qualidade dos dados','Revisão concentrada nos conflitos, sem eliminar registos nem juntar pessoas apenas por nomes iguais.')
    a,b,c,d=st.columns(4)
    a.metric('Pares suspeitos',len(r.get('duplicados',[])))
    b.metric('PAP sem atualização PAR',s.get('pap_sem_par',0))
    c.metric('Pendências de dados',len(r.get('pendencias',[])))
    d.metric('Códigos repetidos na lista',len(r.get('repetidos_lista',[])))
    t1,t2,t3,t4=st.tabs(['Identidades','Pendências','Submissões repetidas','Códigos dos recibos'])
    with t1:
        table(r.get('duplicados',[]),height=410)
        export(r.get('duplicados',[]),'PCN_possiveis_duplicados.csv','export_dup')
    with t2:table(r.get('pendencias',[]),height=380)
    with t3:table(r.get('duplicados_submissoes',[]),height=380)
    with t4:table(r.get('repetidos_lista',[]),height=380)
    st.warning('Um possível duplicado não deve ser fundido só pelo nome. Rever documento, telefone, códigos antigos e natureza dos bens antes de confirmar a identidade.')

elif pagina=='Ligações Kobo':
    panel_intro('Fontes Kobo e sincronização','Diagnóstico de acesso aos cinco formulários e ao CSV de compensações previsto.')
    table(status,height=280)
    st.markdown('**Lista de compensações anexada ao formulário recente**')
    st.info(p['media'])
    st.caption('Servidor configurado: '+base)
    st.caption('A chave KOBO_TOKEN está nas Secrets e não é apresentada na interface.')
    form=[{'Fonte':label,'UID':uid} for label,uid in FORMULARIOS.values()]
    table(form,height=270)
    st.info('Os dados são consultados por API. Não é necessário publicar Excel ou dados dos PAP no GitHub. O carregamento é atualizado a cada cinco minutos ou através do comando Sincronizar Kobo.')

st.divider()
st.caption('PCN/PRAE · V6 integral reconstruída · Apenas para uso interno · Os IDs calculados em sessão são provisórios e requerem registo mestre persistente para serem definitivos.')
