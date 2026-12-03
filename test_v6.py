import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from motor import consolidar, enriquecer_previsoes
from analise import construir_indice, resumo_por_pessoa, estado_reclamacoes
from kobo_api import FORMULARIOS


def base():
    return {'par':[
       {'_uuid':'a','nome_pap':'Ana Jau','n_doc':'AB12345','telefone':'955222111', 'bens_afetados':[{'tipo_bem':'Árvores','quantidade':3},{'tipo_bem':'Infraestrutura','quantidade':1}]},
       {'_uuid':'b','nome_pap':'Ana Jau','n_doc':'AB12345','telefone':'955222111','bens_afetados':[{'tipo_bem':'Terreno','quantidade':1}]},
       {'_uuid':'c','nome_pap':'Outra Pessoa','n_doc':'CD9876','bens_afetados':[{'tipo_bem':'Árvores','quantidade':2}]}],
       'pagamentos_anteriores':[{'_uuid':'pay1','nome':'Ana Jau','ndoc':'AB12345','Montante_pago':'25000'}],
       'pagamentos_recentes':[{'_uuid':'pay2','nome':'Ana Jau','ndoc':'AB12345','Montante_pago':'75000','vaga_pagamento':'3'}],
       'reclamacoes':[{'_uuid':'recl1','id_reclamacao':'PCN_22'}],
       'tratamentos':[{'_uuid':'tr1','id_reclamacao':'PCN_22','estado':'Resolvido'}]}


def test_pap_unico_com_varios_bens():
    r=consolidar(base())
    assert len(r['pessoas'])==2
    assert len(r['bens'])==4
    ana=next(x for x in r['pessoas'] if x['Nome']=='Ana Jau')
    assert sum(x['PAP']==ana['ID'] for x in r['bens'])==3
    assert sum(x['PAP']==ana['ID'] for x in r['pagamentos'])==2


def test_pagamentos_nao_deduplicados_por_pap():
    r=consolidar(base())
    assert r['stats']['pagamentos_positivos']==2
    assert r['stats']['pago']==100000
    assert {x['Vaga'] for x in r['pagamentos']}=={'3','Por identificar'}


def test_compensacao_prevista_nao_e_saldo():
    r=consolidar(base())
    enriquecer_previsoes(r,[{'codigo_recibo':'R-1','nome_pap':'Ana Jau','origem_compensacao':'PRAE','total_previsto_fcfa':'150000'}])
    p=construir_indice(r)
    assert p[0]['Previsto (FCFA)']==150000
    assert p[0]['Montante por código (FCFA)']==0
    assert p[0]['Situação obrigação']=='Sem pagamento associado por código'


def test_reclamacoes_por_codigo():
    r=consolidar(base());s=estado_reclamacoes(r)
    assert s['registadas']==1 and s['com_tratamento']==1


def test_configuracao_cinco_formularios():
    assert len(FORMULARIOS)==5
    assert FORMULARIOS['pagamentos_recentes'][1]=='agy224ftGKYtHtwxx6VMUe'


def test_pap_recente_sem_atualizacao_permanece_visivel():
    from analise import incluir_identidades_das_listas
    r=consolidar(base())
    enriquecer_previsoes(r,[{'codigo_recibo':'NOVO-22','nome_pap':'Pessoa Nova','origem_compensacao':'PCN','numero_documento':'99887766','total_previsto_fcfa':'75000'}])
    p=construir_indice(r)
    incluir_identidades_das_listas(r,p)
    assert p[0]['PAP associado'].startswith('PAP-LISTA-')
    assert any(x['ID']==p[0]['PAP associado'] and x['PAR']=='Sem atualização PAR' for x in r['pessoas'])
