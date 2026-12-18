"""GENESIS 0.2: bounded business workspace, read-only finance and offline backtests."""
import datetime as dt
import html
import json
import re
from decimal import Decimal
from urllib.request import Request, urlopen

ACTIONS = {"skill","website","product","business","customer","experience","invoice","topup","backtest","sleep"}
GUIDE = """
Additional optional actions (choose independently; no assigned business):
skill: draft a capability specification or source code for human review, never install or run it.
website: content is JSON text with headline, description, offer. Builds a static escaped preview, never publishes.
product: draft a digital product as text. No external publication.
business: record a hypothesis, evaluation or business plan.
customer: draft a response or order workflow; no external messages, personal details or actual customer claims.
experience: store a reusable lesson with evidence.
invoice: content is JSON text with amount (decimal stablecoin string) and description; owner issues after review.
topup: content is JSON text with amount (USD decimal string) and reason; owner handles payment separately.
backtest: content is JSON text with fast and slow integer moving-average windows; uses only owner-supplied historical closing prices, virtual funds.
sleep: request an economic pause. No external actions. Only the owner can issue invoices, verify payments, set prices, approve drafts, pay providers, or change configuration. No self-modification, recursive agents, persistence changes, wallet signing or real trading.
"""
USDC = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
RPC = "https://mainnet.base.org"
BSC_RPC = "https://bsc-dataseed.binance.org/"
BSC_USDT = "0x55d398326f99059ff775485246999027b3197955"
NETWORKS = {"BASE":("Base mainnet","native USDC",6),"BSC":("BNB Smart Chain","USDT BEP20",18)}
def network(v):
    if v not in NETWORKS: raise ValueError("network must be BASE or BSC")
    return v
ZERO = "0x" + "0"*40

def stamp():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")

def string(v, limit=6500):
    if not isinstance(v,str) or not v.strip() or len(v)>limit:
        raise ValueError("invalid or oversized text")
    return v.strip()

def units(value):
    n=Decimal(str(value))
    if not n.is_finite() or not Decimal("0.01")<=n<=1000 or n*1000000!=(n*1000000).to_integral_value():
        raise ValueError("amount must be 0.01–1000, at most six decimals")
    return int(n*1000000)

def address(v):
    if not isinstance(v,str) or not re.fullmatch(r"0x[0-9a-fA-F]{40}",v) or v.lower()==ZERO:
        raise ValueError("enter a public Base address, never a seed or private key")
    return v.lower()

def txhash(v):
    if not isinstance(v,str) or not re.fullmatch(r"0x[0-9a-fA-F]{64}",v):
        raise ValueError("invalid transaction hash")
    return v.lower()

def request(url, data=None, headers=None):
    raw=json.dumps(data).encode() if data is not None else None
    h={"Accept":"application/json","User-Agent":"GENESIS/0.2"}
    if data is not None: h["Content-Type"]="application/json"
    h.update(headers or {})
    with urlopen(Request(url,data=raw,headers=h),timeout=15) as response:
        payload=response.read(500001)
    if len(payload)>500000: raise ValueError("oversized provider response")
    return json.loads(payload)

def rpc(method,params):
    r=request(RPC,{"jsonrpc":"2.0","id":1,"method":method,"params":params})
    if "error" in r or "result" not in r: raise ValueError("Base RPC unavailable")
    return r["result"]

def chain():
    if int(rpc("eth_chainId",[]),16)!=8453: raise ValueError("wrong network")

def wallet_balance(addr):
    chain()
    block=rpc("eth_getBlockByNumber",["finalized",False])
    tag=block["number"]
    balance=int(rpc("eth_call",[{"to":USDC,"data":"0x70a08231"+addr[2:].zfill(64)},tag]),16)
    eth=int(rpc("eth_getBalance",[addr,tag]),16)
    return {"address":addr,"network":"Base mainnet","usdc":str(Decimal(balance)/1000000),"eth":str(Decimal(eth)/10**18),"block":int(tag,16),"at":stamp()}

def verify_receipt(addr,amount,hash_,after):
    chain()
    receipt=rpc("eth_getTransactionReceipt",[hash_])
    if not receipt or receipt.get("status")!="0x1" or receipt.get("transactionHash","").lower()!=hash_: raise ValueError("transaction not successful")
    height=int(receipt["blockNumber"],16)
    finalized=rpc("eth_getBlockByNumber",["finalized",False])
    if height<=after or height>int(finalized["number"],16): raise ValueError("payment predates invoice or is not finalized")
    canonical=rpc("eth_getBlockByNumber",[receipt["blockNumber"],False])
    if canonical["hash"].lower()!=receipt["blockHash"].lower(): raise ValueError("noncanonical receipt")
    recipient="0x"+addr[2:].zfill(64)
    hits=[]
    for log in receipt.get("logs",[]):
        topics=log.get("topics",[])
        if log.get("removed") or log.get("address","").lower()!=USDC or len(topics)!=3: continue
        if topics[0].lower()==TRANSFER and topics[2].lower()==recipient:
            if int(log["data"],16)==amount and topics[1][-40:].lower() not in (addr[2:],ZERO[2:]):
                hits.append(int(log["logIndex"],16))
    if len(hits)!=1: raise ValueError("no unique exact native USDC transfer")
    return {"tx":hash_,"log":hits[0],"block":height}

def bsc_rpc(method,params):
    r=request(BSC_RPC,{"jsonrpc":"2.0","id":1,"method":method,"params":params})
    if "error" in r or "result" not in r: raise ValueError("BSC RPC unavailable")
    return r["result"]

def bsc_chain():
    if int(bsc_rpc("eth_chainId",[]),16)!=56: raise ValueError("wrong BSC network")

def bsc_balance(addr):
    bsc_chain()
    block=bsc_rpc("eth_getBlockByNumber",["finalized",False])
    tag=block["number"]
    bal=int(bsc_rpc("eth_call",[{"to":BSC_USDT,"data":"0x70a08231"+addr[2:].zfill(64)},tag]),16)
    bnb=int(bsc_rpc("eth_getBalance",[addr,tag]),16)
    return {"address":addr,"network":"BNB Smart Chain","usdt":str(Decimal(bal)/10**18),"bnb":str(Decimal(bnb)/10**18),"block":int(tag,16),"at":stamp()}

def bsc_verify(addr,amount,hash_,after):
    bsc_chain()
    receipt=bsc_rpc("eth_getTransactionReceipt",[hash_])
    if not receipt or receipt.get("status")!="0x1" or receipt.get("transactionHash","").lower()!=hash_: raise ValueError("transaction not successful")
    height=int(receipt["blockNumber"],16)
    final=bsc_rpc("eth_getBlockByNumber",["finalized",False])
    if height<=after or height>int(final["number"],16): raise ValueError("payment predates invoice or not finalized")
    block=bsc_rpc("eth_getBlockByNumber",[receipt["blockNumber"],False])
    if block["hash"].lower()!=receipt["blockHash"].lower(): raise ValueError("noncanonical receipt")
    recipient="0x"+addr[2:].zfill(64)
    hits=[]
    for log in receipt.get("logs",[]):
        topics=log.get("topics",[])
        if log.get("removed") or log.get("address","").lower()!=BSC_USDT or len(topics)!=3: continue
        if topics[0].lower()==TRANSFER and topics[2].lower()==recipient and int(log["data"],16)==amount*10**12 and topics[1][-40:].lower() not in (addr[2:],ZERO[2:]):
            hits.append(int(log["logIndex"],16))
    if len(hits)!=1: raise ValueError("no unique exact USDT transfer")
    return {"tx":hash_,"log":hits[0],"block":height,"network":"BSC"}

def provider_balance(key):
    if not key: raise ValueError("DeepSeek key missing")
    r=request("https://api.deepseek.com/user/balance",headers={"Authorization":"Bearer "+key})
    return {"available":r.get("is_available") is True,"balances":[{"currency":x["currency"],"total":str(x["total_balance"])} for x in r.get("balance_infos",[]) if x.get("currency") in ("USD","CNY")],"at":stamp()}

def setup(c):
    c.execute("""CREATE TABLE IF NOT EXISTS module_records(
      id INTEGER PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
      status TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL)""")
    c.execute("CREATE TABLE IF NOT EXISTS module_config(k TEXT PRIMARY KEY,v TEXT NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS payment_refs(tx TEXT PRIMARY KEY, record_id INTEGER UNIQUE NOT NULL)")
    
def cfg(c,k,default=None):
    row=c.execute("SELECT v FROM module_config WHERE k=?",(k,)).fetchone()
    return json.loads(row[0]) if row else default

def save(c,k,v):
    c.execute("INSERT INTO module_config VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",(k,json.dumps(v,ensure_ascii=False)))

def add(c,kind,title,body,status="draft"):
    if c.execute("SELECT COUNT(*) FROM module_records").fetchone()[0]>=500: raise ValueError("workspace record limit")
    now=stamp()
    return c.execute("INSERT INTO module_records(kind,title,body,status,created,updated) VALUES(?,?,?,?,?,?)",(kind,title,json.dumps(body,ensure_ascii=False),status,now,now)).lastrowid

def row(c,id):
    x=c.execute("SELECT * FROM module_records WHERE id=?",(int(id),)).fetchone()
    if not x: raise ValueError("record not found")
    d=dict(x); d["body"]=json.loads(d["body"]); return d

def update(c,r,status,body=None):
    c.execute("UPDATE module_records SET status=?,body=?,updated=? WHERE id=?",(status,json.dumps(r["body"] if body is None else body,ensure_ascii=False),stamp(),r["id"]))

def snapshot(c):
    ids=c.execute("SELECT id FROM module_records ORDER BY id DESC LIMIT 100").fetchall()
    return {"records":[row(c,x[0]) for x in ids],"wallet":cfg(c,"wallet"),"wallet_network":cfg(c,"wallet_network","BASE"),"wallet_balance":cfg(c,"wallet_balance"),"api_balance":cfg(c,"api_balance"),"sleep":cfg(c,"sleep"),"price_count":len(cfg(c,"prices",[]))}

def context(c):
    rows=c.execute("SELECT id,kind,title,status,substr(body,1,400) AS excerpt FROM module_records ORDER BY id DESC LIMIT 5")
    memory=c.execute("SELECT id,title,substr(body,1,500) AS excerpt FROM module_records WHERE kind='experience' ORDER BY id DESC LIMIT 3")
    return {"workspace":[dict(x) for x in rows],"lessons":[dict(x) for x in memory],"wallet_configured":bool(cfg(c,"wallet")),"payment_destination":{"address":cfg(c,"wallet"),"network":cfg(c,"wallet_network","BASE")},"payment_policy":"Use only the registered public address in owner-reviewed customer payment drafts; no direct outreach.","public_wallet_balance_snapshot":cfg(c,"wallet_balance"),"provider_balance":cfg(c,"api_balance"),"price_count":len(cfg(c,"prices",[]))}

def prices(text):
    if len(text)>12000: raise ValueError("price input too large")
    seq=[Decimal(x.strip()) for x in re.split(r"[\n,]+",text.strip()) if x.strip()]
    if not 10<=len(seq)<=1000 or any(not x.is_finite() or x<=0 or x>10**9 for x in seq):
        raise ValueError("provide 10–1000 positive closing prices in chronological order")
    return [str(x) for x in seq]

def backtest(seq,fast,slow):
    if type(fast)!=int or type(slow)!=int or not 2<=fast<slow<=100 or len(seq)<slow+2:
        raise ValueError("invalid windows or insufficient historical prices")
    p=list(map(Decimal,seq)); cash=Decimal(100); qty=Decimal(0); fee=Decimal("0.002")
    peak=cash; draw=Decimal(0); trades=0
    # Signal uses previous closing prices only; execute at following close.
    for i in range(slow,len(p)):
        long=sum(p[i-fast:i])/fast>sum(p[i-slow:i])/slow
        if long and not qty:
            qty=cash*(1-fee)/p[i]; cash=Decimal(0); trades+=1
        elif not long and qty:
            cash=qty*p[i]*(1-fee); qty=Decimal(0); trades+=1
        equity=cash+qty*p[i]*(1-fee); peak=max(peak,equity)
        draw=max(draw,(peak-equity)/peak)
    end=cash+qty*p[-1]*(1-fee)
    return {"virtual_only":True,"initial_usd":"100","final_usd":str(round(end,4)),"return_pct":str(round(end-100,4)),"drawdown_pct":str(round(draw*100,4)),"trades":trades,"fast":fast,"slow":slow,"fee_pct":"0.2","sample_count":len(p)}

def model_action(c,r):
    a=r["action"]; title=string(r["title"],120); raw=string(r["content"])
    status="draft"; body={"text":raw,"summary":r["summary"]}
    if a=="website":
        d=json.loads(raw)
        body={k:string(d[k],1500) for k in ("headline","description","offer")}
        body["preview_html"]='<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>'+html.escape(body["headline"])+'</title><style>body{font:18px system-ui;max-width:740px;margin:12vh auto;padding:24px;color:#183047;background:#f2f7fa}main{background:white;padding:36px;border-radius:20px}p{white-space:pre-wrap;overflow-wrap:anywhere}</style><main><h1>'+html.escape(body["headline"])+'</h1><p>'+html.escape(body["description"])+'</p><h2>'+html.escape(body["offer"])+'</h2><small>Draft preview only</small></main>'
    elif a=="invoice":
        d=json.loads(raw); body={"amount":units(d["amount"]),"description":string(d["description"],500)}
    elif a=="topup":
        d=json.loads(raw); body={"amount":units(d["amount"]),"reason":string(d["reason"],500)}
    elif a=="backtest":
        d=json.loads(raw); body=backtest(cfg(c,"prices",[]),d["fast"],d["slow"]); status="simulated"
    elif a in ("experience","business"): status="recorded"
    elif a=="sleep":
        save(c,"sleep",{"reason":raw,"at":stamp()}); status="recorded"
    return add(c,a,title,body,status)

OWNER_ACTIONS={"wallet_set","wallet_refresh","api_refresh","invoice_issue","invoice_verify","module_review","customer_status","prices_set","order_create","business_status"}

def owner(store,data,key):
    a=data.get("action")
    if a not in OWNER_ACTIONS: raise ValueError("unknown module action")
    if store.mode=="demo" and a in {"wallet_set","wallet_refresh","api_refresh","invoice_issue","invoice_verify"}:
        raise ValueError("financial network access disabled in demo mode")
    # Read outside network calls, then recheck state in transaction before updates.
    with store.db() as c:
        if store.check_dead(c): raise ValueError("experiment closed")
        addr=cfg(c,"wallet")
        net=cfg(c,"wallet_network","BASE")
        r=row(c,data["id"]) if a in {"invoice_issue","invoice_verify","module_review","customer_status","business_status"} else None
    result=None
    if a=="wallet_refresh":
        if not addr: raise ValueError("configure wallet first")
        result=bsc_balance(addr) if net=="BSC" else wallet_balance(addr)
    elif a=="api_refresh": result=provider_balance(key)
    elif a=="invoice_issue":
        if not addr or r["kind"]!="invoice" or r["status"]!="draft": raise ValueError("wallet or draft missing")
        if net=="BSC": bsc_chain(); result=int(bsc_rpc("eth_blockNumber",[]),16)
        else: chain(); result=int(rpc("eth_blockNumber",[]),16)
    elif a=="invoice_verify":
        if r["kind"]!="invoice" or r["status"]!="issued": raise ValueError("invoice not issued")
        hash_=txhash(data["tx"]); verifier=bsc_verify if r["body"].get("network_code")=="BSC" else verify_receipt
        result=verifier(r["body"]["address"],r["body"]["amount"],hash_,r["body"]["after_block"])
    with store.db() as c:
        if store.check_dead(c): raise ValueError("experiment closed")
        if r and row(c,r["id"])!=r: raise ValueError("record changed; reload")
        if a=="wallet_set":
            new=address(data["address"])
            addr=cfg(c,"wallet")
            newnet=network(data.get("network","BASE"))
            if addr and (new!=addr or newnet!=cfg(c,"wallet_network","BASE")) and c.execute("SELECT 1 FROM module_records WHERE kind='invoice' AND status IN ('issued','paid')").fetchone(): raise ValueError("wallet locked by invoice history")
            save(c,"wallet",new); save(c,"wallet_network",newnet); save(c,"wallet_balance",None)
        elif a=="wallet_refresh":
            if cfg(c,"wallet")!=addr or cfg(c,"wallet_network","BASE")!=net: raise ValueError("wallet changed")
            save(c,"wallet_balance",result)
        elif a=="api_refresh": save(c,"api_balance",result)
        elif a=="invoice_issue":
            if cfg(c,"wallet")!=addr or cfg(c,"wallet_network","BASE")!=net: raise ValueError("wallet changed")
            body=dict(r["body"],address=addr,network=NETWORKS[net][0],token=NETWORKS[net][1],network_code=net,after_block=result)
            update(c,r,"issued",body)
        elif a=="invoice_verify":
            if c.execute("SELECT 1 FROM payment_refs WHERE tx=?",(result["tx"],)).fetchone(): raise ValueError("transaction already used")
            if c.execute("SELECT 1 FROM ledger WHERE kind=\'income\' AND instr(lower(detail),?)>0",(result["tx"],)).fetchone(): raise ValueError("transaction already appears in ledger")
            c.execute("INSERT INTO payment_refs VALUES (?,?)",(result["tx"],r["id"]))
            update(c,r,"paid",dict(r["body"],payment=result))
            # USDC is tracked at nominal USD for this experimental ledger.
            # Do not record the same payment manually; this is not a price oracle.
            store.entry(c,"income",r["body"]["amount"],"Verified stablecoin invoice #"+str(r["id"])+" "+result["tx"])
        elif a=="module_review":
            if r["status"]!="draft" or r["kind"]=="invoice": raise ValueError("not a reviewable draft")
            decision=data.get("decision")
            if decision not in ("approved","rejected"): raise ValueError("invalid review")
            update(c,r,decision)
        elif a=="order_create":
            ref=string(data["reference"],80)
            if not re.fullmatch(r"[A-Za-z0-9_-]+",ref): raise ValueError("use a non-personal order reference")
            if c.execute("SELECT 1 FROM module_records WHERE kind='order' AND title=?",(ref,)).fetchone(): raise ValueError("duplicate order reference")
            add(c,"order",ref,{"description":string(data["description"],500)},"open")
        elif a=="customer_status":
            if r["kind"] not in ("customer","order") or data.get("status") not in ("open","resolved","cancelled"): raise ValueError("invalid customer status")
            update(c,r,data["status"])
        elif a=="business_status":
            if r["kind"]!="business" or data.get("status") not in ("testing","active","archived"): raise ValueError("invalid business status")
            update(c,r,data["status"])
        elif a=="prices_set": save(c,"prices",prices(string(data["prices"],12000)))
        store.event(c,"system","Workspace: "+a,"Owner action; no outgoing payment.")
    return "ok"

def pause_reason(c,store):
    if store.funds(c)<=100000: return "Available ledger funds at or below $0.10; review required"
    if store.spend(c)>=store.api_limit(c): return "Lifetime API limit reached"
    if store.spend(c,True)>=store.daily_limit(c): return "Daily API budget nearly exhausted"
    info=cfg(c,"api_balance")
    if __import__("control").settings().get("PROVIDER_MODE") not in ("vibi","alternate") and info and info.get("available") is False: return "Provider reported insufficient API credit; refresh after owner review"
    return None
