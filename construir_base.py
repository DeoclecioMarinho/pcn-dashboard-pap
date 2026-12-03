"""Base integrada PCN: validação PAR -> bens -> compensações -> pagamentos -> reclamações.
Não altera Kobo. Identidades e pagamentos não confirmados são explicitamente sinalizados.
Executar: python construir_base.py
"""
from __future__ import annotations
import csv, re, unicodedata, difflib, json, sqlite3, collections, shutil
from pathlib import Path

BASE=Path(__file__).resolve().parent
MNT=BASE.parent
OLD=BASE/'originais'
WEB=BASE/'originais'
OUT=BASE/'data'; OUT.mkdir(exist_ok=True)

def rows(path, delim=';'):
    with path.open(encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f,delimiter=delim))

def wr(name, data, cols):
    with (OUT/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=cols,delimiter=';',extrasaction='ignore'); w.writeheader();w.writerows(data)

def clean(s):
    return re.sub(r'\s+',' ',str(s or '')).strip()
def text_norm(s):
    x=unicodedata.normalize('NFKD',clean(s)).encode('ascii','ignore').decode('ascii').upper()
    return re.sub(r'[^A-Z0-9]+',' ',x).strip()
def name_norm(s):
    return text_norm(s)
def loc_norm(s):
    return text_norm(s).replace('SAO ', 'S ') if s else ''
def doc_norm(s):
    s=clean(s)
    if not s or text_norm(s) in {'0','00','00000000','-','NA','NAO TEM','SEM DOCUMENTO','000000000'}:return ''
    # ID usually first token/line, followed by issuing place/date; never use a whole address as a doc.
    s=re.split(r'\n|\bdu\b|\bDIA\b|\bBISSAU\b|\bSAFIM\b|\bCACHEU\b',s,flags=re.I)[0]
    token=re.findall(r'[A-Za-z0-9]+(?:[-/][A-Za-z0-9]+)*',s)
    if not token:return ''
    cand=''.join(re.findall(r'[A-Za-z0-9]',token[0])).upper()
    if len(cand)<5 or len(set(cand))==1 or cand in {'00000000','000000000','12345678'}:return ''
    # Preserve leading zeros! This is an identifier, not a number.
    return cand

def phone_norm(s):
    v=''.join(re.findall('[0-9]',clean(s)))
    return v[-9:] if len(v)>=9 else ''

def similar(a,b):
    if not a or not b:return 0
    return difflib.SequenceMatcher(None,a,b).ratio()

def compensation_family(x):
    t=text_norm(x)
    if 'ARV' in t or 'CAJU' in t or 'MANGA' in t:return 'ÁRVORES'
    if 'SUBSIST' in t or 'RENDIMENTO' in t or 'ALUGUEL' in t or 'GARANTIA' in t:return 'SUBSISTÊNCIA / RENDIMENTO'
    if 'INFR' in t or 'INSFRA' in t or 'EDIFIC' in t or 'CONSTRUC' in t or 'MURO' in t or 'CERCA' in t:return 'INFRAESTRUTURAS'
    if 'TERRENO' in t or 'AGR' in t:return 'TERRENOS / AGRÍCOLA'
    return 'OUTROS'

def valid_pair(a,b, allow_loc_name=True):
    if a['doc'] and b['doc'] and a['doc']!=b['doc']:return (False,'DOCUMENTOS_DIFERENTES')
    ns=similar(a['name'],b['name'])
    if a['doc'] and a['doc']==b['doc'] and ns>=.77:return (True,'DOCUMENTO_E_NOME')
    if a['phone'] and a['phone']==b['phone'] and ns>=.88:return (True,'TELEFONE_E_NOME')
    if a['alias'] and a['alias']==b['alias'] and not a['alias'].startswith('NOVO_') and ns>=.88:return (True,'CODIGO_PAR_E_NOME')
    if allow_loc_name and a['name'] and a['name']==b['name'] and a['loc']==b['loc'] and len(a['name'])>=12 and not (a['doc'] and b['doc']): return (True,'NOME_LOCALIDADE_SEM_CONFLITO_DOC')
    return (False,'')

def anchor_match(s, profiles, by_doc, by_name_loc, by_phone):
    candidates=set()
    if s['doc']: candidates|=by_doc.get(s['doc'],set())
    if s['phone']: candidates|=by_phone.get(s['phone'],set())
    if s['name'] and s['loc']: candidates|=by_name_loc.get((s['name'],s['loc']),set())
    good=[]
    for cid in candidates:
        p=profiles[cid]
        allowed,rule=valid_pair(s,p)
        if allowed: good.append((cid,rule))
    if len(good)==1:return good[0][0], good[0][1]
    if len(good)>1:return '', 'MULTIPLAS_CORRESPONDENCIAS'
    return '', 'SEM_CORRESPONDENCIA_FORTE'

# 1. Base validada de 234 submissões de atualização — 2022 não cria perfis por si só.
updates=rows(BASE/'originais'/'atualizacao_par.csv')
roster=rows(BASE/'originais'/'roster_bens_atualizacao.csv')
oldpay=rows(BASE/'originais'/'pagamentos_original.csv')
assert len(updates)==234 and len(roster)==290 and len(oldpay)==297
base=[]
for r in updates:
    name=clean(r.get('Nome completo do PAP'))
    legacy=clean(r.get('Lista PAP de *${localidade}*'))
    doc=doc_norm(r.get('Numero do documento')) or doc_norm(r.get('n_doc'))
    rec={'uuid':clean(r['_uuid']),'_id':clean(r['_id']),'nome':name,'name':name_norm(name),'loc':loc_norm(r.get('Selecione a localidade')),'localidade':clean(r.get('Selecione a localidade')),'regiao':clean(r.get('Região')),'sector':clean(r.get('Sector')),'doc':doc,'doc_original':clean(r.get('Numero do documento')),'phone':phone_norm(r.get('Telefone')) or phone_norm(r.get('contato_pap')),'alias':text_norm(legacy).replace(' ','_'),'codigo_par_original':legacy,'declaracao':clean(r.get('O PAP já foi recenseado anteriormente?')),'submission_time':clean(r.get('_submission_time'))}
    base.append(rec)

parent=list(range(len(base)))
def find(x):
    while x!=parent[x]:parent[x]=parent[parent[x]];x=parent[x]
    return x
def union(a,b):
    aa,bb=find(a),find(b)
    if aa!=bb: parent[max(aa,bb)]=min(aa,bb)

candidates=[]; conflict=[]
for i,a in enumerate(base):
    for j in range(i+1,len(base)):
        b=base[j]
        same_doc=bool(a['doc'] and a['doc']==b['doc'])
        same_alias=bool(a['alias'] and a['alias']==b['alias'] and not a['alias'].startswith('NOVO_'))
        same_name_loc=bool(a['name'] and a['name']==b['name'] and a['loc']==b['loc'])
        if not (same_doc or same_alias or same_name_loc):continue
        ok,reason=valid_pair(a,b)
        if ok:union(i,j);candidates.append({'UUID_1':a['uuid'],'UUID_2':b['uuid'],'REGRA':reason,'ESTADO':'UNIDO_AUTOMATICAMENTE'})
        elif same_alias or same_doc or same_name_loc:
            conflict.append({'UUID_1':a['uuid'],'UUID_2':b['uuid'],'NOME_1':a['nome'],'NOME_2':b['nome'],'CODIGO':a['codigo_par_original'],'MOTIVO':'MESMO_CODIGO/DOC/NOME_MAS_CONFLITO_IDENTIDADE','DECISAO':'NAO_UNIR_SEM_VERIFICACAO'})

clusters=collections.defaultdict(list)
for i,r in enumerate(base):clusters[find(i)].append(r)
ordered=sorted(clusters.values(), key=lambda g: min(s['uuid'] for s in g))
profiles={}; uuid_to_id={}; aliases=[]; registration=[]
for i,grp in enumerate(ordered,1):
    pid=f'PAP-PCN-{i:06}'
    best=max(grp,key=lambda r:(bool(r['doc']),bool(r['phone']),len(r['nome'])))
    prof={'id_pap':pid,'nome':best['nome'],'name':best['name'],'loc':best['loc'],'localidade':best['localidade'],'regiao':best['regiao'],'sector':best['sector'],'doc':best['doc'],'phone':best['phone'],'alias':best['alias'],'estado_identidade':'CONFIRMADO_ATUALIZACAO_PAR','n_atualizacoes':len(grp),'n_referencias_2026':0,'montante_previsto_2026':0,'origem_compensacao':'','responsavel_pagamento':'PCN','confianca_id':'ALTA' if best['doc'] else 'MEDIA','nota':'ID proposto; fixar correspondencias antes de usar em producao'}
    profiles[pid]=prof
    for row in grp:
        uuid_to_id[row['uuid']]=pid
        registration.append({'id_pap':pid,'uuid':row['uuid'],'codigo_par':row['codigo_par_original'],'nome_declarado':row['nome'],'documento':row['doc_original'],'novo_ou_antigo_informado':row['declaracao'],'data_submissao':row['submission_time']})
        aliases.append({'id_pap':pid,'fonte':'ATUALIZACAO_PAR','codigo_origem':row['codigo_par_original'],'uuid':row['uuid'],'nome':row['nome'],'regra':'REGISTO_ATUALIZACAO'})

# lookup indexes
def make_indexes():
    by_doc=collections.defaultdict(set);by_name_loc=collections.defaultdict(set);by_phone=collections.defaultdict(set)
    for pid,p in profiles.items():
        if p['doc']:by_doc[p['doc']].add(pid)
        if p['name'] and p['loc']:by_name_loc[(p['name'],p['loc'])].add(pid)
        if p['phone']:by_phone[p['phone']].add(pid)
    return by_doc,by_name_loc,by_phone

# Build unique source compensation records. Preserve source list values, no artificial evaluations.
planned=rows(WEB/'lista_pagamentos_vaga2.csv',',')
comp_old=rows(OLD/'COMPENSACOES_2026.csv')
old_master={r['ID_PAP_V2']:r for r in rows(OLD/'PAP_MESTRE_V2.csv')}
by_code={r['codigo_recibo'].strip():r for r in planned}
source_comp=[]; comp_map={}; cross=[]; pending=[]
new_counter=0
by_doc,by_name_loc,by_phone=make_indexes()
for r in comp_old:
    code=clean(r['CODIGO_FONTE'])
    rr=by_code.get(code,{})
    prev=old_master.get(r['ID_PAP_V2'],{})
    name=clean(rr.get('nome_pap') or prev.get('NOME'))
    doc=doc_norm(rr.get('numero_documento') or prev.get('DOCUMENTO'))
    phone=phone_norm(rr.get('telefone') or prev.get('TELEFONE'))
    loc=clean(rr.get('localidade') or r.get('LOCALIDADE') or prev.get('LOCALIDADE'))
    src={'name':name_norm(name),'loc':loc_norm(loc),'doc':doc,'phone':phone,'alias':'','nome':name,'localidade':loc}
    pid,match=anchor_match(src,profiles,by_doc,by_name_loc,by_phone)
    if match=='NOME_LOCALIDADE_SEM_CONFLITO_DOC':
        pending.append({'tipo':'POSSIVEL_CORRESPONDENCIA_NAO_FUNDIDA','referencia':code,'id_pap':pid,'detalhe':name,'acao':'Conferir documento ou contacto para validar correspondencia; nao unir por nome apenas'})
        pid=''; match='CORRESPONDENCIA_NOME_LOCALIDADE_POR_VALIDAR'
    # Do not create one PAP for every compensation if document + name match other new person.
    if not pid:
        if name and match!='MULTIPLAS_CORRESPONDENCIAS':
            new_counter+=1
            pid=f'NOVO-PCN-{new_counter:06}'
            profiles[pid]={'id_pap':pid,'nome':name,'name':src['name'],'loc':src['loc'],'localidade':loc,'regiao':clean(rr.get('regiao')),'sector':clean(rr.get('sector')),'doc':doc,'phone':phone,'alias':'','estado_identidade':'LISTA_2026_PENDENTE_DE_CONFIRMACAO','n_atualizacoes':0,'n_referencias_2026':0,'montante_previsto_2026':0,'origem_compensacao':'','responsavel_pagamento':'PCN','confianca_id':'PENDENTE','nota':'Nao consta de atualizacao PAR reconciliada; verifique no terreno'}
            by_doc,by_name_loc,by_phone=make_indexes()
            match='NOVO_CANDIDATO_2026' if match=='SEM_CORRESPONDENCIA_FORTE' else 'POSSIVEL_PAP_EXISTENTE_POR_VALIDAR'
        else:
            new_counter+=1
            pid=f'NOVO-PCN-{new_counter:06}'
            profiles[pid]={'id_pap':pid,'nome':name or '(SEM NOME)','name':src['name'],'loc':src['loc'],'localidade':loc,'regiao':clean(rr.get('regiao')),'sector':clean(rr.get('sector')),'doc':doc,'phone':phone,'alias':'','estado_identidade':'LISTA_2026_AMBIGUA','n_atualizacoes':0,'n_referencias_2026':0,'montante_previsto_2026':0,'origem_compensacao':'','responsavel_pagamento':'PCN','confianca_id':'PENDENTE','nota':'Correspondencia nao segura, sem fusao automatica'}
            match='IDENTIDADE_AMBIGUA'
    pro=profiles[pid]
    if pro['estado_identidade'].startswith('LISTA_2026') and pro['n_referencias_2026']>0:
        # do not reuse same person if name conflicts with existing profile, even though strong doc, flagged
        pass
    pro['n_referencias_2026']+=1
    try: val=int(float(r.get('TOTAL_FONTE_FCFA') or 0))
    except:val=0
    pro['montante_previsto_2026']+=val
    orig=clean(r.get('ORIGEM'))
    oset=set(filter(None,pro['origem_compensacao'].split(' / ')))
    oset.add(orig)
    pro['origem_compensacao']=' / '.join(sorted(oset))
    entry={'id_compensacao':r['ID_COMPENSACAO'],'id_pap':pid,'codigo_recibo':code,'projeto_origem':orig,'entidade_pagadora':'PCN','categoria':clean(r.get('CATEGORIA_ORIGEM')),'montante_avaliado_fcfa':val,'localidade':loc,'fonte':'LISTAS_REAVALIADAS_2026','estado_identidade':pro['estado_identidade'],'regra_ligacao':match,'pagamento_confirmado_fcfa':'','saldo_validado_fcfa':'','situacao':'VALOR_AVALIADO_PAGAMENTO_POR_CONCILIAR'}
    source_comp.append(entry); comp_map[r['ID_COMPENSACAO']]=pid
    aliases.append({'id_pap':pid,'fonte':'LISTA_COMPENSACAO_2026','codigo_origem':code,'uuid':r['ID_COMPENSACAO'],'nome':name,'regra':match})
    if pro['estado_identidade'].startswith('LISTA_2026'):
        pending.append({'tipo':'PAP_2026_NAO_CONFIRMADO_PAR','referencia':code,'id_pap':pid,'detalhe':name,'acao':'Confirmar identidade antes de tratar como PAP validado'})

# roster from UPDATE group, never lost when deduplicating PAP
assets=[]; dup_asset=collections.defaultdict(list)
for r in roster:
    u=clean(r.get('_submission__uuid'))
    pid=uuid_to_id.get(u,'')
    typ=clean(r.get('Tipos de bens impactados'))
    desc=clean(r.get('Especificar'))
    area=clean(r.get('Superficie em m²'))
    qty=clean(r.get('Quantidade'))
    gps=clean(r.get('GPS bem afetado'))
    photo=clean(r.get('Foto bem afetado'))
    signature=(pid,compensation_family(typ),text_norm(desc),qty,area)
    dup_asset[signature].append((u,r.get('_index','')))
    assets.append({'id_bem':f'BEM-VAL-{len(assets)+1:06}','id_pap':pid,'uuid_registo':u,'ordem_roster':clean(r.get('_index')),'categoria_bem':compensation_family(typ),'tipo_original':typ,'especificacao':desc,'quantidade':qty,'area_m2':area,'gps':gps,'foto':photo,'observacao':clean(r.get('Observação')),'estado':'REGISTADO_ATUALIZACAO_PAR','possivel_repeticao':'NAO'})
assert len(assets)==290
for a in assets:
    signature=(a['id_pap'],a['categoria_bem'],text_norm(a['especificacao']),a['quantidade'],a['area_m2'])
    vals=dup_asset.get(signature,[])
    if len({x[0] for x in vals})>1:
        a['possivel_repeticao']='SIM_MESMA_DESCRICAO_EM_SUBMISSOES_DIFERENTES'

# split assessed components, join to now-validated canonical profiles
assessed=[]
for r in rows(OLD/'COMPONENTES_COMPENSACAO_V2.csv'):
    pid=comp_map.get(r['ID_COMPENSACAO'],'')
    assessed.append({'id_componente':r['ID_COMPONENTE'],'id_compensacao':r['ID_COMPENSACAO'],'id_pap':pid,'projeto_origem':clean(r['ORIGEM_COMPENSACAO']),'categoria':compensation_family(r['TIPO_COMPONENTE']),'tipo_componente':clean(r['TIPO_COMPONENTE']),'descricao':clean(r['DESCRICAO']),'quantidade':clean(r['QUANTIDADE']),'valor_avaliado_fcfa':clean(r['VALOR_COMPONENTE_FCFA']),'valor_pago_validado_fcfa':'','saldo_validado_fcfa':'','estado_validacao':'POR_CONCILIAR','fonte':clean(r['FICHEIRO_FONTE'])})

# historical submitted payments: never deduct without approval
payments=[]; paid_duplicates=collections.defaultdict(list)
by_doc,by_name_loc,by_phone=make_indexes()
for j,r in enumerate(oldpay,1):
    uid=clean(r.get('_uuid'))
    name=clean(r.get('nomePAP') or r.get('nome'))
    doc=doc_norm(r.get('referencia_id') or r.get('ndoc'))
    loc=clean(r.get('localidade') or r.get('novalocalidade'))
    phone=phone_norm(r.get('Contatoto'))
    s={'name':name_norm(name),'loc':loc_norm(loc),'doc':doc,'phone':phone,'alias':'','nome':name}
    pid,method=anchor_match(s,profiles,by_doc,by_name_loc,by_phone)
    if method=='NOME_LOCALIDADE_SEM_CONFLITO_DOC':
        pending.append({'tipo':'POSSIVEL_PAGAMENTO_LIGADO_POR_NOME','referencia':uid,'id_pap':pid,'detalhe':name,'acao':'Confirmar documento ou outro elemento antes de associar pagamento'})
        pid=''; method='CORRESPONDENCIA_FRACA_POR_VALIDAR'
    amt=clean(r.get('Montante_pago'))
    familia=compensation_family(r.get('Tipos_de_ativos_compensados'))
    if not pid:
        pending.append({'tipo':'PAGAMENTO_SEM_PAP_CONFIRMADO','referencia':uid,'id_pap':'','detalhe':f'{name} / {amt} FCFA','acao':'Verificar identidade e codigo anterior, nao descontar saldo'})
    entry={'id_pagamento':f'PAG-HIST-{j:04}','id_pap':pid,'uuid_kobo':uid,'id_kobo':clean(r.get('_id')),'codigo_historico':clean(r.get('idpap') or r.get('id')),'nome_recolhido':name,'documento_recolhido':doc,'localidade':loc,'tipos_de_ativos':clean(r.get('Tipos_de_ativos_compensados')),'familia':familia,'montante_submetido_fcfa':amt,'modalidade':clean(r.get('Forma_de_pagamento')),'foto_recibo':clean(r.get('foto_recibo')),'data_submissao':clean(r.get('_submission_time')),'formulario':'PAGAMENTOS_ORIGINAL','vaga':'MOMENTO_POR_CLARIFICAR','estado_ligacao':method if pid else 'SEM_LIGACAO_SEGURA','validacao_financeira':'PENDENTE','montante_pago_validado_fcfa':'','nota':'Submissao nao equivale a pagamento aprovado; vaga antiga nao identificada'}
    payments.append(entry)
    paid_duplicates[(pid or doc or name_norm(name),amt,familia)].append(uid)

# Planned wave 2 = plan, NOT evidence of payment
planned_out=[]
for r in planned:
    code=clean(r['codigo_recibo']);comp=next((c for c in source_comp if c['codigo_recibo']==code),None)
    if not comp: continue
    planned_out.append({'codigo_recibo':code,'id_pap':comp['id_pap'],'id_compensacao':comp['id_compensacao'],'projeto_origem':comp['projeto_origem'],'categoria':comp['categoria'],'montante_previsto_fcfa':clean(r.get('total_previsto_fcfa')),'vaga_prevista':'2','estado':'PREVISTO_NAO_PAGO_NEM_CONFIRMADO','fonte':'LISTA_RECIBOS_2VAGA'})

# complaints: linked when unique exact-name + locality and public, otherwise separate; no data loss.
complaints=[]; treatments=[]
reg=rows(WEB/'reclamacoes_registo.csv'); trs=rows(WEB/'reclamacoes_tratamentos.csv')
claim_codes=set()
for r in reg:
    code=clean(r.get('id_reclamacao'));claim_codes.add(code)
    src={'name':name_norm(r.get('nome_reclamante')),'loc':loc_norm(r.get('localidade')),'doc':'','phone':phone_norm(r.get('contacto_reclamante')),'alias':''}
    if clean(r.get('confidencial')).lower() in {'sim','true','1'}:
        pid='';method='CONFIDENCIAL_NAO_LIGADO_AUTOMATICAMENTE'
    else:
        pid,method=anchor_match(src,profiles,by_doc,by_name_loc,by_phone)
        if method=='NOME_LOCALIDADE_SEM_CONFLITO_DOC': pid='';method='CORRESPONDENCIA_FRACA_POR_VALIDAR'
    complaints.append({'id_reclamacao':code,'uuid_kobo':clean(r.get('_uuid')),'id_pap':pid,'nome_reclamante':clean(r.get('nome_reclamante')),'localidade':clean(r.get('localidade')),'data_registo':clean(r.get('data_registo')),'categoria':clean(r.get('categoria_principal')),'prioridade':clean(r.get('prioridade_nivel')),'confidencial':clean(r.get('confidencial')),'estado_vinculo':method if pid else 'SEM_LIGACAO_CONFIRMADA','tem_tratamento':'NAO'})
for r in trs:
    code=clean(r.get('id_reclamacao'))
    treatments.append({'id_reclamacao':code,'uuid_kobo':clean(r.get('_uuid')),'estado':clean(r.get('estado')),'resultado':clean(r.get('resultado')),'responsavel':clean(r.get('responsavel_cgr')),'data_atribuicao':clean(r.get('data_atribuicao')),'data_resolucao':clean(r.get('data_resolucao')),'sla_cumprido':clean(r.get('sla_cumprido')),'reclamacao_localizada':'SIM' if code in claim_codes else 'NAO'})
    if code not in claim_codes:pending.append({'tipo':'TRATAMENTO_SEM_RECLAMACAO','referencia':code,'id_pap':'','detalhe':'Tratamento com codigo nao encontrado no registo','acao':'Rever identificador original'})
follow_counts=collections.Counter(t['id_reclamacao'] for t in treatments)
for c in complaints:c['tem_tratamento']='SIM' if c['id_reclamacao'] in follow_counts else 'NAO'

# Write tables
TABLES={
 'PAP_MESTRE.csv':list(profiles.values()),
 'CONFIRMACOES_PAR.csv':registration,
 'CORRESPONDENCIAS.csv':aliases,
 'BENS_AFETADOS.csv':assets,
 'COMPENSACOES.csv':source_comp,
 'COMPONENTES.csv':assessed,
 'PAGAMENTOS_HISTORICOS.csv':payments,
 'PAGAMENTOS_PREVISTOS_VAGA2.csv':planned_out,
 'RECLAMACOES.csv':complaints,
 'TRATAMENTOS.csv':treatments,
 'EXCECOES.csv':pending,
 'GRUPOS_ATUALIZACAO_REPETIDA.csv':candidates,
 'CONFLITOS_DE_IDENTIDADE.csv':conflict,
}
for name,rr in TABLES.items():wr(name,rr,list(rr[0]) if rr else ['sem_registos'])

# Create self-contained SQLite data mart with indexes for fast Streamlit views.
sqlite=OUT/'PCN_Seguimento_Integrado_V3.sqlite'
if sqlite.exists():sqlite.unlink()
con=sqlite3.connect(sqlite)
for filename, rr in TABLES.items():
    table=filename.removesuffix('.csv')
    if not rr:continue
    cols=list(rr[0]);q='CREATE TABLE "'+table+'" ('+', '.join('"'+c+'" TEXT' for c in cols)+')'
    con.execute(q)
    con.executemany('INSERT INTO "'+table+'" VALUES ('+','.join('?' for c in cols)+')',[[x.get(k,'') for k in cols] for x in rr])
for table,col in [('PAP_MESTRE','id_pap'),('BENS_AFETADOS','id_pap'),('PAGAMENTOS_HISTORICOS','id_pap'),('COMPENSACOES','id_pap'),('COMPONENTES','id_pap'),('RECLAMACOES','id_pap'),('CORRESPONDENCIAS','codigo_origem'),('TRATAMENTOS','id_reclamacao')]:
    con.execute(f'CREATE INDEX IF NOT EXISTS idx_{table.lower()}_{col} ON "{table}"("{col}")')
con.commit();con.close()
summary={
    'submissoes_atualizacao':len(base),
    'pessoas_confirmadas_atualizacao':len(ordered),
    'submissoes_atualizacao_unificadas':len(base)-len(ordered),
    'conflitos_atualizacao':len(conflict),
    'bens_roster':len(assets),
    'tipos_bens_roster':dict(collections.Counter(x['categoria_bem'] for x in assets)),
    'compensacoes_2026':len(source_comp),
    'pessoas_novas_2026_ou_pendentes':sum(1 for p in profiles.values() if p['estado_identidade'].startswith('LISTA_2026')),
    'pessoas_total_atuais_e_candidatos':len(profiles),
    'componentes_financeiros':len(assessed),
    'pagamentos_original':len(payments),
    'pagamentos_original_ligados':sum(bool(p['id_pap']) for p in payments),
    'pagamentos_original_nao_ligados':sum(not bool(p['id_pap']) for p in payments),
    'recibos_previstos_vaga2':len(planned_out),
    'pagamentos_vaga2_recebidos':None,
    'reclamacoes':len(complaints),
    'tratamentos':len(treatments),
    'reclamacoes_com_tratamento':sum(c['tem_tratamento']=='SIM' for c in complaints),
    'tratamentos_sem_reclamacao':sum(t['reclamacao_localizada']=='NAO' for t in treatments),
    'montantes_2026_aprovados_na_lista_fcfa':sum(int(float(c['montante_avaliado_fcfa'] or 0)) for c in source_comp),
    'alerta':'IDs e montantes sujeitos a validacao; pagamentos submetidos nao significam pagos confirmados; as vagas antigas nao estao identificadas',
}
(OUT/'RESUMO.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(summary,ensure_ascii=False,indent=2))
