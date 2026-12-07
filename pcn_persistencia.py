"""Decisões de identidade validadas, em PostgreSQL externo privado.
Nunca publicar uma ligação com escrita no portal público.
"""
import csv
import re
from datetime import datetime

SQL_SCHEMA="""
CREATE TABLE IF NOT EXISTS pcn_identidades_validadas (
  ref_fonte TEXT PRIMARY KEY,
  id_mestre TEXT NOT NULL,
  decisao_por TEXT NOT NULL,
  motivo TEXT NOT NULL,
  validado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""

def ler_decisoes(url):
    if not url:return {},'Não configurado — IDs provisórios'
    import psycopg
    try:
        with psycopg.connect(url,connect_timeout=8) as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT ref_fonte,id_mestre FROM pcn_identidades_validadas')
                return dict(cur.fetchall()),'Base de identidades ligada'
    except Exception as exc:
        return {},'Erro na base de identidades — decisões não aplicadas'

def gravar_decisoes(url, csv_path):
    """CLI local, fora do portal. Exige PostgreSQL com permissões de escrita."""
    import psycopg
    with open(csv_path,encoding='utf-8-sig',newline='') as f:
        rows=list(csv.DictReader(f))
    required={'ref_fonte','id_mestre','decisao_por','motivo'}
    if any(not required.issubset(row) for row in rows):raise ValueError('Faltam colunas obrigatórias')
    if any(not all(str(r.get(k,'')).strip() for k in required) for r in rows):raise ValueError('Existem decisões incompletas')
    with psycopg.connect(url,connect_timeout=12) as conn:
        with conn.cursor() as cur:
            cur.execute(SQL_SCHEMA)
            for r in rows:
                cur.execute('''INSERT INTO pcn_identidades_validadas
                  (ref_fonte,id_mestre,decisao_por,motivo) VALUES (%s,%s,%s,%s)
                  ON CONFLICT (ref_fonte) DO UPDATE SET
                  id_mestre=EXCLUDED.id_mestre,decisao_por=EXCLUDED.decisao_por,
                  motivo=EXCLUDED.motivo, validado_em=NOW()''',
                  tuple(r[k].strip() for k in ('ref_fonte','id_mestre','decisao_por','motivo')))
        conn.commit()
    return len(rows)
