import unittest, pathlib, sqlite3, json
ROOT=pathlib.Path(__file__).resolve().parents[1]
class TestV4(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db=sqlite3.connect(ROOT/'data/PCN_Seguimento_Integrado_V3.sqlite')
        cls.summary=json.loads((ROOT/'data/RESUMO_V4.json').read_text(encoding='utf-8'))
    @classmethod
    def tearDownClass(cls):cls.db.close()
    def count(self,table):return self.db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]
    def test_legacy_payments_preserved(self):self.assertEqual(self.count('PAGAMENTOS_LIQUIDADOS_V4'),297)
    def test_positive_payments_are_paid(self):
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM PAGAMENTOS_LIQUIDADOS_V4 WHERE estado_pagamento_v4<>'LIQUIDADO_REGISTADO_KOBO'").fetchone()[0],0)
    def test_total_paid(self):
        amt=sum(int(r[0]) for r in self.db.execute('SELECT montante_liquidado_fcfa FROM PAGAMENTOS_LIQUIDADOS_V4'))
        self.assertEqual(amt,self.summary['montante_kobo_efetivamente_registado_fcfa'])
        self.assertEqual(amt,81005142)
    def test_review_count(self):self.assertEqual(self.count('NOVOS_A_CONFIRMAR_V4'),351)
    def test_profiles(self):self.assertEqual(self.count('FICHA_PAP_RESUMO_V4'),573)
    def test_unlinked_payments_retained(self):
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM PAGAMENTOS_LIQUIDADOS_V4 WHERE id_pap = ''").fetchone()[0],152)
    def test_asset_preservation(self):self.assertEqual(self.count('BENS_AFETADOS'),290)
if __name__=='__main__':unittest.main()
