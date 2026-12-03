import sqlite3, json, pathlib, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
class Integridade(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c=sqlite3.connect(ROOT/'data/PCN_Seguimento_Integrado_V3.sqlite')
        cls.m=json.loads((ROOT/'data/RESUMO.json').read_text(encoding='utf-8'))
    @classmethod
    def tearDownClass(cls):cls.c.close()
    def count(self,t):return self.c.execute('select count(*) from '+t).fetchone()[0]
    def test_todas_submissoes_atualizacao(self):self.assertEqual(self.count('CONFIRMACOES_PAR'),234)
    def test_roster_inteiro(self):self.assertEqual(self.count('BENS_AFETADOS'),290)
    def test_pagamentos_historicos_inteiros(self):self.assertEqual(self.count('PAGAMENTOS_HISTORICOS'),297)
    def test_compensacoes_inteiras(self):self.assertEqual(self.count('COMPENSACOES'),384)
    def test_componentes_inteiras(self):self.assertEqual(self.count('COMPONENTES'),504)
    def test_recibos_previstos_inteiros(self):self.assertEqual(self.count('PAGAMENTOS_PREVISTOS_VAGA2'),378)
    def test_reclamacoes_e_tratamentos(self):
        self.assertEqual(self.count('RECLAMACOES'),145);self.assertEqual(self.count('TRATAMENTOS'),81)
    def test_id_unico(self):
        self.assertEqual(self.c.execute('select count(*) from (select id_pap from PAP_MESTRE group by id_pap having count(*)>1)').fetchone()[0],0)
    def test_rosters_sem_orfaos(self):
        self.assertEqual(self.c.execute('select count(*) from BENS_AFETADOS where id_pap not in (select id_pap from PAP_MESTRE)').fetchone()[0],0)
    def test_compensacoes_sem_orfaos(self):
        self.assertEqual(self.c.execute('select count(*) from COMPENSACOES where id_pap not in (select id_pap from PAP_MESTRE)').fetchone()[0],0)
    def test_valores_nao_subtraidos_sem_validacao(self):
        self.assertEqual(self.c.execute("select count(*) from COMPENSACOES where pagamento_confirmado_fcfa<>'' or saldo_validado_fcfa<>''").fetchone()[0],0)
    def test_vagas_antigas_nao_inventadas(self):
        self.assertEqual(self.c.execute("select count(*) from PAGAMENTOS_HISTORICOS where vaga<>'MOMENTO_POR_CLARIFICAR'").fetchone()[0],0)
if __name__=='__main__':unittest.main()
