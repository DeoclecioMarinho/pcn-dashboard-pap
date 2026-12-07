"""Executar localmente, nunca dentro da interface pública."""
import os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pcn_persistencia import gravar_decisoes
if __name__=='__main__':
    if len(sys.argv)!=2 or not os.getenv('PCN_DATABASE_WRITE_URL'):
        sys.exit('Uso: PCN_DATABASE_WRITE_URL=... python scripts/importar_decisoes.py decisoes.csv')
    print('Decisões gravadas:',gravar_decisoes(os.environ['PCN_DATABASE_WRITE_URL'],sys.argv[1]))
