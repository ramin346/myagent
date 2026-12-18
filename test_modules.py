import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import modules
from genesis import Store, Engine, DemoProvider

ADDR="0x"+"1"*40
SENDER="0x"+"2"*40
HASH="0x"+"3"*64
BLOCK="0x"+"4"*64

class ModulesTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.s=Store(Path(self.tmp.name)/"live.db","live")
    def tearDown(self):
        self.tmp.cleanup()
    def record(self,kind,content):
        with self.s.db() as c:
            return modules.model_action(c,dict(action=kind,title="test",summary="test",content=content))
    def test_address_validation(self):
        self.assertEqual(modules.address(ADDR),ADDR)
        for x in ["seed words", "0x"+"1"*64, modules.ZERO]:
            with self.assertRaises(ValueError): modules.address(x)
    def test_workspace_website_safe(self):
        i=self.record("website",json.dumps(dict(headline="<script>alert(1)</script>",description="<img src=x>",offer="test")))
        with self.s.db() as c:
            html=modules.row(c,i)["body"]["preview_html"]
        self.assertIn("&lt;script&gt;",html)
        self.assertNotIn("<script>",html)
        self.s.owner({"action":"module_review","id":i,"decision":"approved"})
        self.assertEqual(self.s.snapshot()["workspace"]["records"][0]["status"],"approved")
    def test_memory_and_business_persistence(self):
        self.record("experience","lesson")
        self.record("business","hypothesis")
        with self.s.db() as c:
            ctx=modules.context(c)
        self.assertEqual(len(ctx["lessons"]),1)
        self.assertEqual(len(ctx["workspace"]),2)
    def test_backtest_is_virtual(self):
        self.s.owner({"action":"prices_set","prices":",".join(map(str,range(1,31)))})
        initial=self.s.snapshot()["balance"]
        i=self.record("backtest",json.dumps({"fast":2,"slow":5}))
        with self.s.db() as c:
            self.assertTrue(modules.row(c,i)["body"]["virtual_only"])
        self.assertEqual(self.s.snapshot()["balance"],initial)
        with self.assertRaises(ValueError): modules.backtest(["1"]*30,5,2)
    def test_invoice_verification_and_replay(self):
        self.s.owner({"action":"wallet_set","address":ADDR})
        i=self.record("invoice",json.dumps({"amount":"1.00","description":"test"}))
        j=self.record("invoice",json.dumps({"amount":"1.00","description":"test"}))
        with patch("modules.chain"),patch("modules.rpc",return_value="0x10"):
            for id in (i,j): self.s.owner({"action":"invoice_issue","id":id})
        with patch("modules.verify_receipt",return_value={"tx":HASH,"log":1,"block":20}):
            self.s.owner({"action":"invoice_verify","id":i,"tx":HASH})
            with self.assertRaises(ValueError): self.s.owner({"action":"invoice_verify","id":j,"tx":HASH})
        self.assertEqual(self.s.snapshot()["balance"],11000000)
    def test_receipt_requires_finalized_native_exact_amount(self):
        receipt={"status":"0x1","transactionHash":HASH,"blockNumber":"0x20","blockHash":BLOCK,"logs":[{"address":modules.USDC,"topics":[modules.TRANSFER,"0x"+SENDER[2:].zfill(64),"0x"+ADDR[2:].zfill(64)],"data":hex(1000000),"logIndex":"0x1"}]}
        def rpc(method,args):
            if method=="eth_chainId": return "0x2105"
            if method=="eth_getTransactionReceipt": return receipt
            if method=="eth_getBlockByNumber":
                return {"number":"0x30","hash":BLOCK}
            raise AssertionError(method)
        with patch("modules.rpc",side_effect=rpc):
            self.assertEqual(modules.verify_receipt(ADDR,1000000,HASH,16)["log"],1)
            with self.assertRaises(ValueError): modules.verify_receipt(ADDR,2000000,HASH,16)
            with self.assertRaises(ValueError): modules.verify_receipt(ADDR,1000000,HASH,32)
            receipt["logs"][0]["address"]=SENDER
            with self.assertRaises(ValueError): modules.verify_receipt(ADDR,1000000,HASH,16)
    def test_demo_cannot_access_financial_network(self):
        demo=Store(Path(self.tmp.name)/"demo.db","demo")
        with patch("modules.wallet_balance") as api:
            with self.assertRaises(ValueError): demo.owner({"action":"wallet_refresh"})
            api.assert_not_called()
    def test_economic_sleep(self):
        self.s.owner({"action":"expense","amount":"9.95","detail":"test expense"})
        self.s.control("start")
        p=DemoProvider()
        with patch.object(p,"chat") as chat:
            self.assertTrue(Engine(self.s,p).cycle().startswith("paused"))
            chat.assert_not_called()
        self.assertEqual(self.s.snapshot()["state"],"paused")
    def test_topup_never_transfers_money(self):
        i=self.record("topup",json.dumps({"amount":"0.5","reason":"test"}))
        initial=self.s.snapshot()["balance"]
        self.s.owner({"action":"module_review","id":i,"decision":"approved"})
        self.assertEqual(self.s.snapshot()["balance"],initial)
    def test_closed_rejects_module_controls(self):
        self.s.control("close")
        with self.assertRaises(ValueError): self.s.owner({"action":"wallet_set","address":ADDR})

if __name__=="__main__": unittest.main()
