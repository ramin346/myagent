import tempfile,unittest
from pathlib import Path
from genesis import Store,Engine,DemoProvider,INITIAL,DAILY,Blocked,parse

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.path=Path(self.tmp.name)/'test.sqlite3'; self.s=Store(self.path,'demo'); self.e=Engine(self.s,DemoProvider())
    def tearDown(self): self.tmp.cleanup()
    def test_birth_once_and_restart_pauses(self):
        self.s.control('start'); self.assertEqual(self.e.cycle(),'search'); before=self.s.snapshot()['balance']; self.assertLess(before,INITIAL)
        other=Store(self.path,'demo'); self.assertEqual(other.snapshot()['balance'],before); self.assertEqual(other.snapshot()['state'],'paused')
    def test_budget_and_death(self):
        self.s.control('start'); self.s.reserve('api',DAILY)
        with self.assertRaises(Blocked): self.s.reserve('api',1)
        self.s.owner({'action':'expense','amount':'9.95','detail':'test'}); self.assertEqual(self.s.snapshot()['state'],'closed'); self.assertEqual(self.s.control('start'),'closed')
        with self.assertRaises(Blocked): self.s.owner({'action':'income','amount':'1','detail':'test'})
    def test_specialist_requires_approval(self):
        self.s.control('start'); self.e.cycle(); self.e.cycle(); self.e.cycle(); snap=self.s.snapshot(); self.assertEqual(snap['jobs'],[]); p=next(x for x in snap['journal'] if x['kind']=='specialist'); self.s.owner({'action':'accept','id':p['id']}); self.assertEqual(self.e.cycle(),'note'); self.assertEqual(self.s.snapshot()['jobs'][0]['status'],'done')
    def test_invalid_actions(self):
        with self.assertRaises(ValueError): parse('{"action":"shell","title":"x","summary":"x","content":"x"}')
        with self.assertRaises(ValueError): self.s.owner({'action':'expense','amount':'11','detail':'test'})
    def test_error_stops_and_reserves(self):
        class Bad:
            def chat(self,messages): raise RuntimeError('test timeout')
        self.s.control('start'); self.assertTrue(Engine(self.s,Bad()).cycle().startswith('paused')); self.assertLess(self.s.snapshot()['balance'],INITIAL); self.assertEqual(self.s.snapshot()['state'],'paused')
    def test_demo_live_separated(self):
        with self.assertRaises(ValueError): Store(self.path,'live')
    def test_close(self):
        self.s.control('close'); self.assertEqual(self.s.control('start'),'closed'); self.assertEqual(self.e.cycle(),'paused')
if __name__=='__main__': unittest.main()
