import csv,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pcn_modelo import construir_modelo,linhas_pap
root=Path('/mnt/data')
def ler(path, delim=','):
 with open(path,encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f,delimiter=delim))
par=ler(root/'PCN_Sistema_Integrado_V3/atualizacao_par.csv',';')
old=ler(root/'PCN_Sistema_Integrado_V3/pagamentos_original.csv',';')
lista=ler(root/'PCN_Pagamentos_2Vaga_Operacional/lista_pagamentos_vaga2.csv')
assert len(par)==234 and len(old)==297 and len(lista)==378,(len(par),len(old),len(lista))
m=construir_modelo({'par':par,'pagamentos_anteriores':old,'pagamentos_recentes':[],
  'reclamacoes':[],'tratamentos':[]},lista)
i=m['indicadores']
assert i['pagamentos']==297
assert i['componentes_previstas']>=378
assert i['pap_compensados_identificados']<=i['pap']
assert len(linhas_pap(m))==i['pap']
print('Historico validado:',i)
