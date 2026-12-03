"""Camada V4: ficha por PAP, pendências de identidade e pagamentos Kobo já liquidados.
Executar após construir_base.py. Não altera Kobo.
"""
import csv, collections, re, unicodedata, json, sqlite3
from pathlib import Path
OUT=Path(__file__).resolve().parent
D=OUT/'data'
def read(file):
 with (D/file).open('r',encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f,delimiter=';'))
def write(file, rows, fields=None):
 rows=list(rows)
 fields=fields or (list(rows[0]) if rows else [])
 with (D/file).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=fields,delimiter=';',extrasaction='ignore');w.writeheader();w.writerows(rows)
def clean(s): return str(s or '').strip()
def norm(s):
 s=unicodedata.normalize('NFKD',clean(s)).encode('ascii','ignore').decode().upper()
 return re.sub(r'[^A-Z0-9]+',' ',s).strip()
def money(v):
 try:return int(round(float(clean(v).replace(',','.'))))
 except:return 0
P=read('PAP_MESTRE.csv'); C=read('COMPENSACOES.csv'); A=read('BENS_AFETADOS.csv'); H=read('PAGAMENTOS_HISTORICOS.csv'); PL=read('PAGAMENTOS_PREVISTOS_VAGA2.csv'); R=read('RECLAMACOES.csv'); F=read('TRATAMENTOS.csv'); AL=read('CORRESPONDENCIAS.csv')
by_pid={p['id_pap']:p for p in P}
comp=collections.defaultdict(list);pay=collections.defaultdict(list);assets=collections.defaultdict(list);claim=collections.defaultdict(list);refs=collections.defaultdict(list);planned=collections.defaultdict(list)
for x in C: comp[x['id_pap']].append(x)
for x in H: pay[x['id_pap']].append(x)
for x in A: assets[x['id_pap']].append(x)
for x in R: claim[x['id_pap']].append(x)
for x in AL: refs[x['id_pap']].append(x)
for x in PL:planned[x['id_pap']].append(x)
# Published payment records are settled: by user-confirmed field protocol.
paid=[]
for x in H:
 x=x.copy();x['estado_pagamento_v4']='LIQUIDADO_REGISTADO_KOBO' if money(x['montante_submetido_fcfa'])>0 else 'SEM_MONTANTE_POSITIVO_VERIFICAR'
 x['montante_liquidado_fcfa']=money(x['montante_submetido_fcfa']) if money(x['montante_submetido_fcfa'])>0 else 0
 x['ligacao_pap']= 'ASSOCIADO_ID_MESTRE' if x['id_pap'] else 'IDENTIDADE_POR_CONCILIAR'
 x['componente_associada']='POR_CONCILIAR'
 x['vaga_reconciliada']='POR_CLARIFICAR'  # original used in multiple moments
 paid.append(x)
write('PAGAMENTOS_LIQUIDADOS_V4.csv',paid)
# Index confirmed PAR identities; never merge review queue from weak matches.
confirmed=[p for p in P if p['estado_identidade']=='CONFIRMADO_ATUALIZACAO_PAR']
by_doc=collections.defaultdict(list);by_phone_name=collections.defaultdict(list);by_name_loc=collections.defaultdict(list)
for p in confirmed:
 if clean(p['doc']):by_doc[norm(p['doc'])].append(p)
 if clean(p['phone']) and clean(p['nome']):by_phone_name[(norm(p['phone']),norm(p['nome']))].append(p)
 if clean(p['nome']) and clean(p['localidade']):by_name_loc[(norm(p['nome']),norm(p['localidade']))].append(p)
review=[]
for p in P:
 if not p['estado_identidade'].startswith('LISTA_2026'):continue
 pid=p['id_pap']; matches=[]; reasons=[]
 if clean(p['doc']):
  for c in by_doc.get(norm(p['doc']),[]):
   reason='DOCUMENTO_IGUAL_NOME_COMPATIVEL' if norm(c['nome'])==norm(p['nome']) else 'DOCUMENTO_IGUAL_NOME_DIFERENTE'
   matches.append((c['id_pap'],reason))
 if clean(p['phone']) and clean(p['nome']):
  matches.extend((c['id_pap'],'NOME_E_TELEFONE_IGUAIS') for c in by_phone_name.get((norm(p['phone']),norm(p['nome'])),[]))
 if clean(p['nome']) and clean(p['localidade']):
  matches.extend((c['id_pap'],'NOME_E_LOCALIDADE_IGUAIS_VERIFICAR') for c in by_name_loc.get((norm(p['nome']),norm(p['localidade'])),[]))
 candidates=sorted(set(m[0] for m in matches)); evidence=sorted(set(m[1] for m in matches))
 if any(e.startswith('DOCUMENTO_IGUAL_NOME_DIFERENTE') for e in evidence):priority='ALTA — documento coincide, nome difere'
 elif candidates: priority='ALTA — possível PAP já confirmado' if any('DOCUMENTO_IGUAL_NOME_COMPATIVEL' in e or 'TELEFONE_IGUAIS' in e for e in evidence) else 'MÉDIA — nome e localidade coincidem'
 elif not clean(p['doc']) and not clean(p['phone']):priority='MÉDIA — sem documento e telefone'
 else:priority='NORMAL — validar como novo PAP'
 source=comp[pid]
 review.append({'prioridade':priority,'estado_revisao':'POR_VALIDAR','id_provisorio':pid,'nome':p['nome'],'localidade':p['localidade'],'regiao':p['regiao'],'sector':p['sector'],'documento':p['doc'],'telefone':p['phone'],'codigos_recibo':' | '.join(sorted(set(r['codigo_recibo'] for r in source))), 'tipo_compensacao':' | '.join(sorted(set(r['categoria'] for r in source))), 'origem_pcn_prae':' | '.join(sorted(set(r['projeto_origem'] for r in source))), 'n_compensacoes':len(source),'montante_previsto_2026_fcfa':sum(money(r['montante_avaliado_fcfa']) for r in source),'possiveis_ids_par_confirmado':' | '.join(candidates),'indicadores_correspondencia':' | '.join(evidence), 'acao_sugerida':('Conferir identidade e unificar com o ID confirmado se for a mesma pessoa' if candidates else 'Confirmar dados do novo PAP; manter este ID até validação'), 'decisao_equipa':'', 'id_pap_definitivo':'', 'observacoes_validacao':''})
priority={'ALTA':0,'MÉDIA':1,'NORMAL':2}
review.sort(key=lambda a:(priority.get(a['prioridade'].split(' —')[0],9),norm(a['nome']),a['id_provisorio']))
assert len(review)==351
write('NOVOS_A_CONFIRMAR_V4.csv',review)
# per-PAP linked reality: historic paid linked to profile, separate planned from paid
profiles=[]
for p in P:
 pid=p['id_pap']; hist=pay[pid]; candidates=comp[pid]; a=assets[pid]
 amt_paid=sum(money(x['montante_submetido_fcfa']) for x in hist)
 assessed=sum(money(x['montante_avaliado_fcfa']) for x in candidates)
 profiles.append({'id_pap':pid,'nome':p['nome'],'localidade':p['localidade'],'estado_identidade':p['estado_identidade'],'n_atualizacoes':p['n_atualizacoes'],'n_bens_confirmados_par':len(a),'n_compensacoes_reavaliadas':len(candidates),'origem_compensacoes': ' / '.join(sorted(set(x['projeto_origem'] for x in candidates))),'total_avaliado_listas_2026_fcfa':assessed,'n_pagamentos_kobo_associados':len(hist),'valor_liquidado_kobo_associado_fcfa':amt_paid,'n_reclamacoes_associadas':len(claim[pid]),'saldo_total_por_bem':'POR_CONCILIAR — nao subtrair obrigacoes distintas','codigos_recibos':' | '.join(sorted(set(x['codigo_recibo'] for x in candidates))),'codigo_antigo':' | '.join(sorted(set(x['codigo_origem'] for x in refs[pid] if x['codigo_origem']))),'estado_validacao': 'CONFIRMADO NO PAR' if p['estado_identidade']=='CONFIRMADO_ATUALIZACAO_PAR' else 'LISTA RECENTE — IDENTIDADE A CONFIRMAR'})
write('FICHA_PAP_RESUMO_V4.csv',profiles)
summary={'pap_par_confirmados':len(confirmed),'pap_listas_recentes_a_confirmar':len(review),'pagamentos_kobo_efetuados':sum(1 for x in paid if x['montante_liquidado_fcfa']>0),'montante_kobo_efetivamente_registado_fcfa':sum(x['montante_liquidado_fcfa'] for x in paid),'pagamentos_kobo_com_pap_associado':sum(bool(x['id_pap']) for x in paid),'pagamentos_kobo_sem_pap_associado':sum(not x['id_pap'] for x in paid),'montante_kobo_com_pap_associado_fcfa':sum(x['montante_liquidado_fcfa'] for x in paid if x['id_pap']),'montante_kobo_sem_pap_associado_fcfa':sum(x['montante_liquidado_fcfa'] for x in paid if not x['id_pap']),'recibos_planeados_2vaga':len(PL),'pagamentos_2vaga_confirmados_nesta_fotografia':None,'reclamacoes':len(R),'tratamentos':len(F),'identidades_para_revisao_com_possivel_match':sum(bool(x['possiveis_ids_par_confirmado']) for x in review),'identidades_prioridade_alta':sum(x['prioridade'].startswith('ALTA') for x in review),'identidades_prioridade_media':sum(x['prioridade'].startswith('MÉDIA') for x in review),'identidades_prioridade_normal':sum(x['prioridade'].startswith('NORMAL') for x in review)}
(D/'RESUMO_V4.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
with sqlite3.connect(D/'PCN_Seguimento_Integrado_V3.sqlite') as conn:
 for table,contents in [('PAGAMENTOS_LIQUIDADOS_V4',paid),('FICHA_PAP_RESUMO_V4',profiles),('NOVOS_A_CONFIRMAR_V4',review)]:
  cols=list(contents[0]);conn.execute('DROP TABLE IF EXISTS "'+table+'"')
  conn.execute('CREATE TABLE "'+table+'" ('+','.join('"'+c+'" TEXT' for c in cols)+')')
  conn.executemany('INSERT INTO "'+table+'" VALUES ('+','.join('?' for _ in cols)+')',[[str(x.get(c,'')) for c in cols] for x in contents])
 conn.commit()
print('SUMMARY',json.dumps(summary,ensure_ascii=False));print('FILES',OUT)
