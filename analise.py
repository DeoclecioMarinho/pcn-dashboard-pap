"""Camada de apresentação/reconciliação explicável da V6.
Não altera as fontes Kobo; não funde PAP apenas por nome.
"""
from collections import defaultdict, Counter
from hashlib import sha256
from motor import norm, nome, documento, dinheiro, txt


def _n(v):
    return str(v or '').strip().upper().replace('/2026','').strip()


def construir_indice(resultado):
    """Liga obrigações a PAP apenas por códigos de referência ou documento inequívocos."""
    pessoas = resultado.get('pessoas', [])
    por_codigo, por_doc = defaultdict(set), defaultdict(list)
    for p in pessoas:
        for token in [_n(p.get('Código PAP'))]:
            if token: por_codigo[token].add(p['ID'])
        d = documento(p.get('Documento'))
        if d: por_doc[d].append(p)
    previsoes=[]
    for r in resultado.get('previsoes', []):
        x=dict(r)
        refs=[_n(x.get('Código recibo')), _n(x.get('Código mestre origem'))]
        candidates=set()
        for c in refs:
            candidates.update(por_codigo.get(c,set()))
        if not candidates:
            # Documento isolado não basta se os nomes contradizem.
            doc=documento(x.get('Documento'))
            if doc and nome(x.get('Nome')):
                candidates.update(p['ID'] for p in por_doc.get(doc,[]) if nome(p.get('Nome'))==nome(x.get('Nome')))
        x['PAP associado'] = next(iter(candidates)) if len(candidates)==1 else ''
        x['Estado associação'] = 'Associação por referência/documento' if len(candidates)==1 else ('Referências ambíguas' if len(candidates)>1 else 'Sem correspondência demonstrada')
        # Comparação conservadora por código de recibo; não descontar outros pagamentos do mesmo PAP.
        previsto=x.get('Previsto (FCFA)')
        recebido=x.get('Pagamento registado com mesmo código') or 0
        x['Montante por código (FCFA)']=recebido
        if previsto is None:
            x['Situação obrigação']='Avaliação não disponível'
        elif recebido>previsto:
            x['Situação obrigação']='Rever valor superior ao previsto'
        elif recebido==previsto and recebido>0:
            x['Situação obrigação']='Coincidência total por código — validar'
        elif recebido>0:
            x['Situação obrigação']='Pagamento parcial por código — validar'
        else:
            x['Situação obrigação']='Sem pagamento associado por código'
        previsoes.append(x)
    return previsoes


def resumo_por_pessoa(resultado, previsoes):
    por_bens=defaultdict(list); por_pag=defaultdict(list); por_prev=defaultdict(list)
    for b in resultado.get('bens',[]):por_bens[b.get('PAP','')].append(b)
    for p in resultado.get('pagamentos',[]):por_pag[p.get('PAP','')].append(p)
    for c in previsoes:
        if c.get('PAP associado'):por_prev[c['PAP associado']].append(c)
    saida=[]
    for p in resultado.get('pessoas', []):
        pid=p['ID']; pp=por_pag[pid]; cc=por_prev[pid]
        x={k:v for k,v in p.items() if k!='Observações'}
        x['N.º bens PAR']=len(por_bens[pid]);x['N.º pagamentos']=len(pp)
        x['Liquidado registado (FCFA)']=sum((d.get('Montante (FCFA)') or 0) for d in pp if (d.get('Montante (FCFA)') or 0)>0)
        x['Referências financeiras associadas']=len(cc)
        x['Previsto associado (FCFA)']=sum((c.get('Previsto (FCFA)') or 0) for c in cc)
        saida.append(x)
    return saida


def estado_reclamacoes(resultado):
    recl=resultado.get('reclamacoes', [])
    tratamentos=resultado.get('tratamentos', [])
    tratados={str(t.get('ID reclamação','')).strip() for t in tratamentos if str(t.get('ID reclamação','')).strip()}
    ids={str(x.get('ID reclamação','')).strip() for x in recl if str(x.get('ID reclamação','')).strip()}
    return {'registadas':len(recl),'com_tratamento':sum(bool(str(x.get('ID reclamação','')).strip() in tratados) for x in recl),
            'sem_tratamento':sum(str(x.get('ID reclamação','')).strip() not in tratados for x in recl),
            'tratamentos_orfaos':sum(str(t.get('ID reclamação','')).strip() not in ids for t in tratamentos)}


def agregados(resultado, previstos):
    pag=resultado.get('pagamentos',[])
    pag_por_fonte=defaultdict(lambda:{'operacoes':0,'total':0.0})
    for x in pag:
        k=x.get('Fonte') or 'Não indicado'; pag_por_fonte[k]['operacoes']+=1
        v=x.get('Montante (FCFA)') or 0
        if v>0:pag_por_fonte[k]['total']+=v
    previstos_cat=defaultdict(lambda:{'referencias':0,'total':0.0})
    for p in previstos:
        key=(p.get('Origem') or 'Origem não indicada', p.get('Categoria') or 'Outro')
        previstos_cat[key]['referencias']+=1
        previstos_cat[key]['total']+=(p.get('Previsto (FCFA)') or 0)
    return pag_por_fonte, previstos_cat


def incluir_identidades_das_listas(resultado, previsoes):
    """Exibe PAP recentes não atualizados sem os declarar confirmados no PAR.

    Associa apenas registos com documento+nome ou telefone+nome idênticos;
    sem isso, conserva uma identidade provisória por recibo.
    """
    created={}
    for rec in previsoes:
        if rec.get('PAP associado'):
            continue
        name=nome(rec.get('Nome'))
        doc=documento(rec.get('Documento'))
        phone=str(rec.get('Telefone') or '')
        code=str(rec.get('Código recibo') or '')
        if name and doc: key='DOC|'+doc+'|'+name
        elif name and phone: key='TEL|'+phone+'|'+name
        else: key='REC|'+code
        if key not in created:
            uid='PAP-LISTA-'+sha256(key.encode('utf-8')).hexdigest()[:10].upper()
            person={'ID':uid,'Nome':rec.get('Nome') or '(sem nome)',
                'Documento':doc,'Telefone':phone,'Código PAP':code,
                'Região':rec.get('Região') or '','Sector':rec.get('Sector') or '',
                'Localidade':rec.get('Localidade') or '',
                'PAR':'Sem atualização PAR','Registos fonte':0,'Observações':[]}
            created[key]=person
            resultado['pessoas'].append(person)
        pers=created[key]
        pers['Registos fonte']+=1
        pers['Observações'].append('lista_recibos:'+code)
        rec['PAP associado']=pers['ID']
        rec['Estado associação']='Identidade provisória — somente lista recente'
    resultado['stats']['pap']=len(resultado['pessoas'])
    resultado['stats']['pap_sem_par']=sum(p.get('PAR')!='Atualizado' for p in resultado['pessoas'])
    return previsoes
