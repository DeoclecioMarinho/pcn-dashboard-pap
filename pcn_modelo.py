"""Camada de dados normalizada, independente da interface. Não altera fontes Kobo."""
from __future__ import annotations
from collections import Counter, defaultdict
from datetime import datetime
from hashlib import sha256
from copy import deepcopy
import re
from pcn_core import (consolidar, enriquecer_previsoes, construir_indice,
                      incluir_identidades_das_listas, preparar_vagas,
                      dinheiro, norm, nome, telefone, documento, txt, procurar, interpretar_data)

CATEGORIAS=('Árvores','Infraestruturas','Terrenos','Outros bens','Não especificado')

def categoria(texto):
    s=norm(texto)
    if any(w in s for w in ('arvor','mangueir','cajueir','palmeir','laranjeir','fruteir')):return 'Árvores'
    if any(w in s for w in ('infra','casa','edific','muro','vedac','estrutura','constru','loja','quiosq')):return 'Infraestruturas'
    if any(w in s for w in ('terren','parcela','pedreira','solo')):return 'Terrenos'
    if any(w in s for w in ('subsist','rendiment','inquilin','aluguer','arrend')):return 'Subsistência'
    return 'Outros bens' if s else 'Não especificado'

def _data(s):
    """Inclui datas Excel serializadas, ISO e dd/mm/aaaa."""
    return interpretar_data(s).isoformat() if interpretar_data(s) else None

def _id_componente(x):return x.get('ID componente','')

def _fingerprint(x):
    return sha256('|'.join(str(x.get(k,'')) for k in ('PAP','Tipo','Especificação','Quantidade','Área (m²)','Origem')).encode()).hexdigest()[:14]

def _identidades_aprovadas(pessoas, bens, pagamentos, previsoes, decisoes):
    """Associa referências de SUBMISSÃO a um ID mestre persistente.

    Não funde grupos que possuam documentos contraditórios; em caso de
    conflito preserva as pessoas separadas para revisão.
    """
    decisoes=decisoes or {}
    agrupadas={};redir={};conflitos=[];aplicadas=0
    for p in pessoas:
        refs=p.get('Observações',[])
        destinos={decisoes[r] for r in refs if r in decisoes and decisoes[r]}
        if len(destinos)>1:
            conflitos.append({'ID':p['ID'],'Motivo':'Referências da mesma pessoa com IDs mestre contraditórios'})
            destino=p['ID']
        elif destinos:
            destino=next(iter(destinos));aplicadas+=1
        else:destino=p['ID']
        if destino in agrupadas:
            x=agrupadas[destino]
            doc1=documento(x.get('Documento'));doc2=documento(p.get('Documento'))
            if doc1 and doc2 and doc1!=doc2:
                conflitos.append({'ID':p['ID'],'Motivo':'Documentos distintos para mesmo ID mestre'})
                destino=p['ID']
        redir[p['ID']]=destino
        if destino not in agrupadas:
            agrupadas[destino]=dict(p);agrupadas[destino]['ID']=destino
            agrupadas[destino]['aliases']=[p['ID']]
        else:
            x=agrupadas[destino];x['aliases'].append(p['ID'])
            x['Observações']=list(dict.fromkeys(x.get('Observações',[])+p.get('Observações',[])))
            if p.get('PAR')=='Atualizado':x['PAR']='Atualizado'
            for campo in ('Nome','Código PAP','Região','Sector','Localidade'):
                if not x.get(campo) and p.get(campo):x[campo]=p[campo]
    for item in bens:item['PAP']=redir.get(item.get('PAP'),item.get('PAP'))
    for item in pagamentos:
        if item.get('PAP') not in ('Por conciliar','',None):item['PAP']=redir.get(item['PAP'],item['PAP'])
    for item in previsoes:
        if item.get('PAP associado'):item['PAP associado']=redir.get(item['PAP associado'],item['PAP associado'])
    return list(agrupadas.values()),aplicadas,conflitos

def construir_modelo(fontes, lista, vagas=None, decisoes=None):
    """Reconciliador para leituras API em tempo real. Sem escrita nas fontes originais."""
    bruto=consolidar(fontes)
    bruto=enriquecer_previsoes(bruto,lista)
    previsoes=construir_indice(bruto)
    previsoes=incluir_identidades_das_listas(bruto,previsoes)
    pessoas=deepcopy(bruto['pessoas'])
    bens=deepcopy(bruto['bens'])
    pagamentos=deepcopy(bruto['pagamentos'])
    previsoes=deepcopy(previsoes)
    pessoas,n_decisoes,conflitos_ids=_identidades_aprovadas(pessoas,bens,pagamentos,previsoes,decisoes)
    # Normalized physical inventory; do not treat subsistence as a physical good.
    bem_rows=[]
    for b in bens:
        cat=categoria(str(b.get('Tipo',''))+' '+str(b.get('Especificação','')))
        q=dinheiro(b.get('Quantidade'))
        bem_rows.append({'id_bem':'BEM-'+_fingerprint(b),'pap_id':b.get('PAP',''),
            'categoria':cat,'descricao':b.get('Especificação') or b.get('Tipo'),
            'quantidade':q if q and q>0 else None,'area_m2':dinheiro(b.get('Área (m²)')),
            'localizacao_fonte':b.get('Origem',''),'origem_registo':'Atualização PAR',
            'ref_fonte':b.get('Origem','')})
    # Recent compensations remain obligations until payments can be linked by a UNIQUE reference.
    comp_rows=[]
    for c in previsoes:
        comp_rows.append({'id_componente':_id_componente(c),'pap_id':c.get('PAP associado') or '',
            'codigo_recibo':c.get('Código recibo') or '', 'codigo_pap_origem':c.get('Código mestre origem') or '',
            'nome_lista':c.get('Nome',''),'categoria':categoria(str(c.get('Categoria',''))+' '+str(c.get('Bem',''))),
            'tipo_compensacao':c.get('Categoria') or '',
            'descricao':c.get('Bem',''),'origem':(c.get('Origem') or 'Não indicada').upper(),
            'pagador':c.get('Pagador') or 'PCN', 'previsto':c.get('Previsto (FCFA)'),
            'valor_bem':c.get('Valor bem'),'subsistencia':c.get('Subsistência'),
            'regiao':c.get('Região',''),'sector':c.get('Sector',''),'localidade':c.get('Localidade',''),
            'estado_identidade':c.get('Estado associação','')})
    comp_codigo=defaultdict(list)
    for x in comp_rows:
        if x['codigo_recibo']:comp_codigo[x['codigo_recibo']].append(x)
    pag_rows=[]; visto=set()
    for p in pagamentos:
        ref=p.get('Referência') or ''
        if ref in visto:continue
        visto.add(ref)
        v=dinheiro(p.get('Montante (FCFA)'))
        dt=_data(p.get('Data efetiva declarada')) or _data(p.get('Data do registo')) or _data(p.get('Data'))
        cod=p.get('Código recibo') or ''
        cands=comp_codigo.get(cod,[]) if cod else []
        link='';quality='Sem código de obrigação inequívoco'
        if len(cands)==1 and v and v>0:
            c=cands[0]
            if c.get('pap_id') and c['pap_id']==p.get('PAP'):
                link=c['id_componente'];quality='Código único e PAP concordante'
            else:quality='Código único, identidade por verificar'
        elif len(cands)>1:quality='Código partilhado por várias componentes'
        pag_rows.append({'id_pagamento':ref,'pap_id':p.get('PAP') if p.get('PAP')!='Por conciliar' else '',
            'data':dt,'data_declarada':p.get('Data efetiva declarada'),'montante':v,
            'liquidado':bool(v is not None and v>0),'origem_formulario':p.get('Fonte',''),
            'vaga':p.get('Vaga') or 'Por identificar','codigo_recibo':cod,
            'id_componente_vinculada':link,'qualidade_vinculo':quality,
            'tipo_declarado':p.get('Bens/Componentes') or ''})
    # Use the same dated classifier as the previous production version.
    pag_dict=[{'Referência':p['id_pagamento'],'Data':p['data'] or '',
       'Data efetiva declarada':p['data_declarada'] or '', 'Vaga':p['vaga']} for p in pag_rows]
    periodos, conflitos=preparar_vagas(pag_dict,vagas)
    byref={r['Referência']:r['Vaga'] for r in pag_dict}
    for p in pag_rows:p['vaga']=byref.get(p['id_pagamento'],p['vaga'])
    # Unclassified payments stay in totals and are never silently filtered out.
    pessoas_id={x['ID'] for x in pessoas}
    pagos={x['pap_id'] for x in pag_rows if x['liquidado'] and x['pap_id'] in pessoas_id}
    outros={x['pap_id'] for x in pag_rows if x['liquidado'] and x['pap_id'] and x['pap_id'] not in pessoas_id}
    if outros:raise AssertionError('Pagamento atribuído a PAP fora do universo operacional: '+str( list(outros)[:3]))
    total=sum(x['montante'] for x in pag_rows if x['liquidado'])
    bad_paid=[x for x in pag_rows if x['liquidado'] and not x['pap_id']]
    resumo={'pap':len(pessoas),'pap_atualizados':sum(x.get('PAR')=='Atualizado' for x in pessoas),
        'pap_adicionais':sum(x.get('PAR')!='Atualizado' for x in pessoas),
        'pap_compensados_identificados':len(pagos),'pagamentos':len(pag_rows),
        'pagamentos_liquidados':sum(x['liquidado'] for x in pag_rows),
        'pagamentos_sem_identidade':len(bad_paid),'montante_liquidado':total,
        'montante_sem_identidade':sum(x['montante'] for x in bad_paid),
        'registos_bens':len(bem_rows),'bens_quantidade_conhecida':sum(x['quantidade'] is not None for x in bem_rows),
        'componentes_previstas':len(comp_rows),
        'montante_previsto':sum(x['previsto'] or 0 for x in comp_rows),
        'pagamentos_vinculados_obrigacao':sum(bool(x['id_componente_vinculada']) for x in pag_rows),
        'reclamacoes':len(bruto['reclamacoes']),'tratamentos':len(bruto['tratamentos']),
        'decisoes_de_identidade_aplicadas':n_decisoes,'conflitos_identidade':len(conflitos_ids), 'conflitos_vaga':len(conflitos)}
    assert resumo['pap_compensados_identificados']<=resumo['pap']
    return {'pessoas':pessoas,'bens':bem_rows,'compensacoes':comp_rows,
        'pagamentos':pag_rows,'reclamacoes':bruto['reclamacoes'],'tratamentos':bruto['tratamentos'],
        'possiveis_duplicados':bruto['duplicados'],'conflitos_identidade':conflitos_ids,'pendencias':bruto['pendencias'], 'periodos':periodos,'conflitos_vaga':conflitos,
        'indicadores':resumo}


def linhas_pap(modelo):
    """Uma linha por pessoa, filtros coesos para todas as secções."""
    bens=defaultdict(list);comps=defaultdict(list);pays=defaultdict(list)
    for b in modelo['bens']:bens[b['pap_id']].append(b)
    for c in modelo['compensacoes']:comps[c['pap_id']].append(c)
    for p in modelo['pagamentos']:pays[p['pap_id']].append(p)
    out=[]
    for p in modelo['pessoas']:
        pid=p['ID']; bs=bens[pid];cs=comps[pid];ps=pays[pid]
        # count distinct asset entries, not physical units; no invented quantities
        out.append({'pap_id':pid,'nome':p.get('Nome',''),'codigo_par':p.get('Código PAP',''),
          'origem_pap':'Atualização PAR' if p.get('PAR')=='Atualizado' else 'Fontes adicionais',
          'regiao':p.get('Região',''),'sector':p.get('Sector',''),'localidade':p.get('Localidade',''),
          'registos_bens':len(bs),'categorias_bens':', '.join(sorted(set(b['categoria'] for b in bs))),
          'componentes':len(cs),'operacoes':len(ps),
          'pago':sum(q['montante'] for q in ps if q['liquidado']),
          'previsto':sum(c['previsto'] or 0 for c in cs),
          'compensado':any(q['liquidado'] for q in ps),
          'saldo_validado':None})
    return out
