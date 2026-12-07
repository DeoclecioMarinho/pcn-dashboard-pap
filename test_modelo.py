import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pcn_modelo import construir_modelo,linhas_pap

def par(nome,idp,uuid,reg='Bula',n=1):
 return {'_uuid':uuid,'Nome completo do PAP':nome,'idpap':idp,'regiao':reg,
         'bens_afetados':[{'Tipos de bens impactados':'Árvores','Quantidade':n}]}
def pay(nome,idp,uuid,amount,dt,receipt=''):
 return {'_uuid':uuid,'nomePAP':nome,'idpap':idp,'Montante_pago':amount,
         'data_pagamento':dt,'codigo_recibo':receipt}

def test_principal():
 fontes={'par':[par('MARIAMA TESTE','A1','par-1',n=3)],
         'pagamentos_anteriores':[pay('MARIAMA TESTE','A1','pay-1',1000,'2025-09-18'),pay('MARIAMA TESTE','A1','pay-2',1500,'2026-04-18'),pay('BRAIMA TESTE','B2','pay-3',2000,'2026-04-19')],
         'pagamentos_recentes':[pay('BRAIMA TESTE','B2','pay-4',3000,'2026-06-20')],
         'reclamacoes':[],'tratamentos':[]}
 lista=[{'codigo_recibo':'R1','id_pap_v2':'A1','nome_pap':'MARIAMA TESTE','total_previsto_fcfa':'4500','categoria':'ARVORES','origem_compensacao':'PCN'}]
 m=construir_modelo(fontes,lista,[{'nome':'1.ª vaga','inicio':'2025-09-01','fim':'2025-10-01'},
                                      {'nome':'2.ª vaga','inicio':'2026-04-01','fim':'2026-05-31'}])
 i=m['indicadores'];assert i['pap']==2,i
 assert i['pap_compensados_identificados']==2
 assert i['pagamentos_liquidados']==4
 assert i['montante_liquidado']==7500
 assert m['pagamentos'][0]['vaga']=='1.ª vaga'
 assert m['pagamentos'][1]['vaga']=='2.ª vaga'
 assert len(m['bens'])==1 and m['bens'][0]['quantidade']==3
 assert len(linhas_pap(m))==2
 assert sum(x['operacoes'] for x in linhas_pap(m))==4
 assert i['pagamentos_vinculados_obrigacao']==0

def test_codigo_recibo_partilhado():
 f={'par':[],'pagamentos_anteriores':[pay('PAP TESTE','K1','x1',2500,'2026-04-20','REC1')],
    'pagamentos_recentes':[],'reclamacoes':[],'tratamentos':[]}
 lista=[{'codigo_recibo':'REC1','nome_pap':'PAP TESTE','categoria':'Arvores','total_previsto_fcfa':'2000'},
        {'codigo_recibo':'REC1','nome_pap':'PAP TESTE','categoria':'Infraestruturas','total_previsto_fcfa':'4000'}]
 m=construir_modelo(f,lista)
 assert len(m['compensacoes'])==2
 assert m['indicadores']['pagamentos_vinculados_obrigacao']==0

def test_sem_pagamento_mais_pap():
 f={'par':[],'pagamentos_anteriores':[],'pagamentos_recentes':[pay('Novo PAP','NOVO','rec1',123,'2026-06-20')],
    'reclamacoes':[],'tratamentos':[]}
 m=construir_modelo(f,[])
 assert m['indicadores']['pap']>=m['indicadores']['pap_compensados_identificados']


def test_decisao_persistente_por_referencia():
 f={'par':[par('PESSOA UM','X1','uuid-1'),par('PESSOA UM','X2','uuid-2')],
   'pagamentos_anteriores':[],'pagamentos_recentes':[], 'reclamacoes':[],'tratamentos':[]}
 m=construir_modelo(f,[],decisoes={'par:uuid-1':'PAPM-001','par:uuid-2':'PAPM-001'})
 assert m['indicadores']['pap']==1,m['indicadores']
 assert len(m['bens'])==2
 assert m['pessoas'][0]['ID']=='PAPM-001'

if __name__=='__main__':
 for name in ('test_principal','test_codigo_recibo_partilhado','test_sem_pagamento_mais_pap','test_decisao_persistente_por_referencia'):
  globals()[name]();print(name,'OK')
