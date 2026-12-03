"""Sistema Integrado de Seguimento PCN — apenas Streamlit Web.
Dados lidos exclusivamente da API Kobo, sem ficheiros locais de PAP.
"""
from __future__ import annotations
from datetime import datetime, timezone
import hmac
import os
import time
import pandas as pd
import streamlit as st
from kobo_api import FORMULARIOS, carregar, ler_csv_media, KoboError
from motor import consolidar, enriquecer_previsoes

st.set_page_config(page_title="PCN | Seguimento de PAP", page_icon="📋", layout="wide")
st.markdown("""<style>
.block-container {padding-top: 1.55rem; max-width: 1450px;}
[data-testid="stMetric"] {border: 1px solid #d7dee7; border-radius: 9px; padding: 12px;}
</style>""", unsafe_allow_html=True)


def segredo(chave: str) -> str:
    try:
        return str(st.secrets.get(chave, os.getenv(chave, ""))).strip()
    except (FileNotFoundError, KeyError):
        return str(os.getenv(chave, "")).strip()


def autenticar():
    pw=segredo("APP_PASSWORD")
    if not pw:
        st.error("Acesso bloqueado: define APP_PASSWORD nas Secrets do Streamlit Cloud.")
        st.stop()
    if st.session_state.get("autenticado"):
        return
    st.title("PCN — Acesso reservado")
    st.info("Sistema com informações pessoais e financeiras dos PAP. Acesso exclusivo a utilizadores autorizados.")
    with st.form("acesso"):
        entrada=st.text_input("Palavra-passe", type="password")
        enviar=st.form_submit_button("Entrar", type="primary")
    if enviar:
        viewer=segredo("VIEWER_PASSWORD")
        if hmac.compare_digest(entrada.encode("utf-8"),pw.encode("utf-8")):
            st.session_state["autenticado"]=True
            st.session_state["perfil"]="gestao"
            st.rerun()
        elif viewer and not hmac.compare_digest(viewer.encode("utf-8"),pw.encode("utf-8")) and hmac.compare_digest(entrada.encode("utf-8"),viewer.encode("utf-8")):
            st.session_state["autenticado"]=True
            st.session_state["perfil"]="consulta"
            st.rerun()
        else: st.error("Palavra-passe incorreta.")
    st.stop()


def dataframe(dados, colunas=None, height=300):
    if not dados:
        st.caption("Não existem registos nesta secção com os dados disponíveis.")
        return
    df=pd.DataFrame(dados)
    if colunas: df=df[[c for c in colunas if c in df.columns]]
    st.dataframe(df, use_container_width=True, height=height, hide_index=True)


def fcfa(v):
    if v is None:return "—"
    return f"{float(v):,.0f}".replace(",", " ") + " FCFA"


def baixar(dados, titulo, ficheiro, key):
    if dados:
        csv=pd.DataFrame(dados).to_csv(index=False).encode("utf-8-sig")
        st.download_button(titulo,data=csv,file_name=ficheiro,mime="text/csv",key=key)


def filtro_por_pap(lista, codigo):
    return [row for row in lista if row.get("PAP")==codigo]


autenticar()
token=segredo("KOBO_TOKEN")
base=segredo("KOBO_BASE_URL") or "https://kf.kobotoolbox.org"
if not token:
    st.error("Configura KOBO_TOKEN nas Secrets do Streamlit Cloud. Não o coloques no GitHub.")
    st.stop()
if not base.startswith("https://"):
    st.error("KOBO_BASE_URL tem de começar por https://.")
    st.stop()

with st.sidebar:
    st.title("PCN · Seguimento")
    st.caption("PAP · compensações · pagamentos · reclamações")
    if st.button("Atualizar dados Kobo", use_container_width=True):
        st.session_state.pop("pacote",None)
        st.session_state.pop("carregado_em",None)
        st.rerun()
    if st.button("Terminar sessão", use_container_width=True):
        for k in ("autenticado","perfil","pacote","carregado_em"):
            st.session_state.pop(k,None)
        st.rerun()
    st.divider()
    st.caption("Origem: API KoboToolbox v2. Sem carregamento de Excel/ZIP ou gravação de bases de dados no repositório.")

# Dados privados são mantidos somente na sessão do utilizador; nunca em st.cache_data.
if "pacote" not in st.session_state or time.monotonic()-st.session_state.get("carregado_em",0)>300:
    with st.spinner("A consultar as cinco fontes Kobo…"):
        fontes,estados=carregar(base,token)
        resultado=consolidar(fontes)
        try:
            previstos,estado_media=ler_csv_media(base,token,FORMULARIOS["pagamentos_recentes"][1])
        except KoboError as exc:
            previstos,estado_media=[],"Erro na lista de recibos: "+str(exc)
        resultado=enriquecer_previsoes(resultado,previstos)
        st.session_state["pacote"]={"resultado":resultado,"estados":estados,"estado_media":estado_media,
                                    "instante":datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M UTC")}
        st.session_state["carregado_em"]=time.monotonic()

pack=st.session_state["pacote"]
r=pack["resultado"]
consulta = st.session_state.get("perfil")=="consulta"
erros=[e for e in pack["estados"] if e["Estado"] != "Ligado"]
st.title("Sistema Integrado de Seguimento — PCN")
st.caption("Atualização: " + pack["instante"] + " · Consulta por API · Valores em FCFA")
if erros:
    st.error(f"Atenção: {len(erros)} de 5 fontes Kobo não foram carregadas. Indicadores e totais são PARCIAIS. Consulta «Estado das ligações».")
else:
    st.success("As cinco fontes Kobo responderam. A correspondência entre PAP continua sujeita a revisão dos casos ambíguos.", icon="✅")

if consulta:
    st.subheader("Indicadores agregados — consulta")
    st.caption("Acesso restrito a totais agregados; dados pessoais e exportações não são apresentados.")
    ss=r["stats"]
    c1,c2,c3=st.columns(3)
    c1.metric("Identidades operacionais provisórias",ss["pap"])
    c2.metric("Registos de pagamento liquidados",ss["pagamentos_positivos"])
    c3.metric("Total registado como pago",fcfa(ss["pago"]))
    c1,c2,c3=st.columns(3)
    c1.metric("Reclamações",ss["reclamacoes"])
    c2.metric("Tratamentos",ss["tratamentos"])
    c3.metric("Referências previstas",ss.get("referencias_previstas",0))
    st.caption("Pagamentos históricos não são descontados automaticamente dos valores previstos de 2026. Indicadores provisórios em caso de falha nas ligações Kobo.")
    st.stop()

abas=st.tabs(["Visão geral", "Ficha individual do PAP", "Pagamentos", "Bens e compensações", "Reclamações", "Qualidade dos dados", "Ligações Kobo"])

with abas[0]:
    s=r["stats"]
    a,b,c,d=st.columns(4)
    a.metric("Identidades operacionais",str(s["pap"]))
    b.metric("Sem atualização PAR",str(s["pap_sem_par"]))
    c.metric("Pagamentos liquidados",str(s["pagamentos_positivos"]))
    d.metric("Montante pago registado",fcfa(s["pago"]))
    a,b,c=st.columns(3)
    a.metric("Bens no PAR",str(s["bens"]))
    b.metric("Reclamações",str(s["reclamacoes"]))
    c.metric("Tratamentos",str(s["tratamentos"]))
    if r.get("previsoes"):
        st.metric("Previsto nas listas de recibos (não deduzido)",fcfa(s.get("total_previsto",0)))
        contagem=pd.DataFrame(r["previsoes"]).groupby(["Origem","Categoria"],dropna=False)["Previsto (FCFA)"].sum()
        st.bar_chart(contagem, horizontal=True)
    st.info("Uma submissão não é necessariamente um PAP distinto. O registo do pagamento com montante positivo equivale a compensação liquidada. A vaga do formulário histórico não é inferida automaticamente.")
    st.markdown("**PAP presentes no sistema**")
    dataframe([{k:v for k,v in row.items() if k != "Observações"} for row in r["pessoas"]],height=320)

with abas[1]:
    pessoas=r["pessoas"]
    if not pessoas:
        st.warning("Nenhum PAP encontrado nas fontes de identificação e pagamentos disponíveis.")
    else:
        q=st.text_input("Pesquisar nome, ID, documento, telefone ou código PAP",key="pesq_pap")
        resultados=[p for p in pessoas if not q or any(q.casefold() in str(p.get(k,"")).casefold()
                       for k in ("ID","Nome","Documento","Telefone","Código PAP"))]
        st.caption(f"{len(resultados)} identidade(s) encontrada(s). Correspondências duvidosas não são fundidas automaticamente.")
        if resultados:
            mapa={p["ID"]:p for p in resultados}
            ident=st.selectbox("Selecionar ficha",options=list(mapa),
                              format_func=lambda k:f"{mapa[k]['Nome']} · {k} · {mapa[k]['PAR']}")
            p=mapa[ident]
            st.subheader(p["Nome"])
            info={k:v for k,v in p.items() if k!="Observações"}
            c1,c2,c3=st.columns(3)
            for c,k in ((c1,"ID"),(c2,"Código PAP"),(c3,"PAR")):
                c.text_input(k, value=str(info.get(k,"")),disabled=True)
            c1,c2,c3=st.columns(3)
            for c,k in ((c1,"Documento"),(c2,"Telefone"),(c3,"Localidade")):
                c.text_input(k,value=str(info.get(k,"")),disabled=True)
            bp=filtro_por_pap(r["bens"],ident)
            pp=filtro_por_pap(r["pagamentos"],ident)
            previsto=[]
            st.markdown("**Bens afetados**")
            dataframe(bp,height=230)
            st.markdown("**Pagamentos registados (liquidados quando positivos)**")
            dataframe(pp,height=230)
            st.metric("Total recebido registado",fcfa(sum(x["Montante (FCFA)"] for x in pp if x["Montante (FCFA)"] and x["Montante (FCFA)"]>0)))
            st.caption("Sem valor global de saldo: não é seguro subtrair pagamentos históricos de avaliações de bens não conciliadas por obrigação.")
            st.markdown("**Referências de origem**")
            st.code("\n".join(p["Observações"]),language="text")
            st.caption("As reclamações são pesquisáveis pelo seu ID. Não são ligadas ao PAP apenas por coincidência de nome do reclamante.")

with abas[2]:
    df=r["pagamentos"]
    c1,c2=st.columns(2)
    tipo=c1.selectbox("Origem do pagamento",["Todas","Pagamento histórico","Pagamento recente"])
    vaga=c2.selectbox("Situação do montante",["Todos","Liquidado","Montante a verificar"])
    vis=[x for x in df if (tipo=="Todas" or x["Fonte"]==tipo) and (vaga=="Todos" or x["Liquidação"]==vaga)]
    st.metric("Total de pagamentos filtrados",fcfa(sum(x["Montante (FCFA)"] for x in vis if x["Montante (FCFA)"] and x["Montante (FCFA)"]>0)))
    dataframe(vis,height=440)
    baixar(vis,"Exportar pagamentos (CSV)","PCN_pagamentos.csv","exp_pag")
    st.caption("Cada submissão distinta é um pagamento, mesmo que a mesma pessoa apareça várias vezes. Apenas IDs técnicos repetidos na mesma fonte são deduplicados.")

with abas[3]:
    st.subheader("Compensações previstas — listas da Media Kobo")
    st.caption("A lista de recibos representa montantes previstos; a confirmação de pagamento é feita nas submissões Kobo. Não há dedução automática do histórico sem prova da mesma obrigação.")
    dataframe(r.get("previsoes",[]),height=340)
    baixar(r.get("previsoes",[]),"Exportar lista prevista (CSV)","PCN_compensacoes_previstas.csv","exp_prev")
    st.subheader("Inventário de bens afetados no PAR")
    dataframe(r["bens"],height=440)
    baixar(r["bens"],"Exportar inventário (CSV)","PCN_bens.csv","exp_bens")
    st.warning("A atualização do PAR pode estar incompleta: os novos PAP e os seus bens podem constar apenas de outras listas ainda não integradas. Não considerar ausência de bens como prova de inexistência de direito.")

with abas[4]:
    st.markdown("**Registo de reclamações e estado do tratamento**")
    dataframe(r["reclamacoes"],height=400)
    st.markdown("**Histórico de tratamentos**")
    dataframe(r["tratamentos"],height=300)
    st.caption("Categorias sensíveis/confidenciais são ocultadas. Os tratamentos são conciliados pelo ID da reclamação.")

with abas[5]:
    st.metric("Pares para verificar (nome coincidente)",str(len(r["duplicados"])))
    dataframe(r["duplicados"],height=300)
    st.markdown("**Outras pendências**")
    dataframe(r["pendencias"],height=200)
    st.markdown("**IDs técnicos repetidos**")
    dataframe(r["duplicados_submissoes"],height=160)
    baixar(r["duplicados"],"Exportar correspondências a confirmar", "PCN_identidades_a_confirmar.csv","exp_conf")
    st.info("Uma coincidência de nome é apenas um alerta, não uma prova de identidade. Para confirmar, confrontar documentos, contactos, códigos e registos originais.")

with abas[6]:
    st.markdown("**Estado das ligações Kobo**")
    dataframe(pack["estados"],height=310)
    st.caption("Servidor: "+base+" · A consulta respeita a paginação da API. Token guardado somente nas Secrets.")
    st.info("Lista de compensações (Media Kobo): "+pack.get("estado_media","não consultada"))
    st.markdown("**Formulários configurados**")
    dataframe([{"Fonte":label,"UID":uid} for label,uid in FORMULARIOS.values()],height=220)
    st.info("A lista de recibos é lida pela API de Media do formulário recente, se o ficheiro 'lista_pagamentos_vaga2.csv' estiver anexado com esse nome. A atualização de submissões e da lista é independente.")

st.divider()
st.caption("Versão Web limpa · Uso interno PCN · Sem dados pessoais no GitHub · Reconciliação operacional sujeita a validação")
