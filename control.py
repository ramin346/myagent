"""Owner-controlled provider settings and Telegram console. No keys enter model context."""
import os,json,threading,re,time
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from decimal import Decimal

FIELDS={"DEEPSEEK_API_KEY","VIBI_API_KEY","VIBI_MODEL","VIBI_INPUT_RATE","VIBI_OUTPUT_RATE","PROVIDER_MODE","TELEGRAM_BOT_TOKEN","TELEGRAM_ADMIN_ID"}
LOCK=threading.RLock()
ROOT=Path(__file__).resolve().parent
def settings():
    with LOCK:
        d={k:os.getenv(k,"") for k in FIELDS}
        p=ROOT/".env"
        if p.exists():
            for line in p.read_text().splitlines():
                k,sep,v=line.partition("=")
                if sep and k in FIELDS:d[k]=v
        return d
def change(k,v):
    if k not in FIELDS or not isinstance(v,str) or len(v)>500 or any(ord(c)<32 for c in v):raise ValueError("invalid setting")
    if k=="PROVIDER_MODE" and v not in ("deepseek","vibi","alternate"):raise ValueError("invalid mode")
    if k.endswith("_RATE"):
        n=Decimal(v)
        if not n.is_finite() or not 0<n<=100:raise ValueError("enter positive USD per million tokens")
    if k=="VIBI_MODEL" and not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,150}",v):raise ValueError("invalid model id")
    if k=="TELEGRAM_ADMIN_ID" and not re.fullmatch(r"[1-9][0-9]{3,19}",v):raise ValueError("invalid user id")
    if k=="TELEGRAM_BOT_TOKEN" and v and not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+",v):raise ValueError("invalid bot token")
    with LOCK:
        p=ROOT/".env"; lines=p.read_text().splitlines() if p.exists() else []
        lines=[x for x in lines if x.partition("=")[0]!=k]+[k+"="+v]
        t=p.with_name(".env.tmp")
        fd=os.open(t,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
        with os.fdopen(fd,"w") as f:f.write("\n".join(lines)+"\n")
        os.replace(t,p);os.chmod(p,0o600)
def public():
    d=settings()
    return {k:(bool(v) if k.endswith("_KEY") or k.endswith("_TOKEN") else v) for k,v in d.items()}
def call(url,key,payload=None,timeout=60):
    try:
        headers={"Content-Type":"application/json"}
        if key:headers["Authorization"]="Bearer "+key
        with urlopen(Request(url,data=None if payload is None else json.dumps(payload).encode(),headers=headers),timeout=timeout) as r:
            raw=r.read(2000001)
        if len(raw)>2000000:raise ValueError("provider response too large")
        return json.loads(raw)
    except HTTPError as e:raise RuntimeError("provider HTTP "+str(e.code)) from None
    except Exception:raise RuntimeError("provider connection or response error") from None
def models():
    d=settings()
    if not d["VIBI_API_KEY"]:raise ValueError("Vibi key missing")
    r=call("https://api.vibi.top/v1/models",d["VIBI_API_KEY"])
    data=r.get("data")
    if not isinstance(data,list):raise ValueError("Vibi model list format unsupported")
    return [x["id"] for x in data if isinstance(x,dict) and isinstance(x.get("id"),str)][:100]
def route(index):
    d=settings(); mode=d["PROVIDER_MODE"] or "deepseek"
    use_vibi=mode=="vibi" or (mode=="alternate" and index%2==0)
    if use_vibi:
        if not d["VIBI_API_KEY"] or not d["VIBI_MODEL"]:raise ValueError("configure Vibi key and exact model")
        rates=[Decimal(d[k]) for k in ("VIBI_INPUT_RATE","VIBI_OUTPUT_RATE")]
        if any(not x.is_finite() or not 0<x<=100 for x in rates):raise ValueError("configure verified Vibi prices")
        return ("vibi",d["VIBI_API_KEY"],d["VIBI_MODEL"],*rates)
    if not d["DEEPSEEK_API_KEY"]:raise ValueError("DeepSeek key missing")
    return ("deepseek",d["DEEPSEEK_API_KEY"],"deepseek-flash",Decimal("0.30"),Decimal("1.20"))
def chat(route_,messages,max_out):
    name,key,model,_,_=route_
    if name=="deepseek":
        return call("https://api.deepseek.com/chat/completions",key,{"model":model,"messages":messages,"max_tokens":max_out,"thinking":{"type":"disabled"},"response_format":{"type":"json_object"},"stream":False})
    return call("https://api.vibi.top/v1/chat/completions",key,{"model":model,"messages":messages,"max_tokens":max_out,"stream":False})
def telegram(store,wake,engine=None):
    d=settings();token=d["TELEGRAM_BOT_TOKEN"];admin=d["TELEGRAM_ADMIN_ID"]
    if not token or not admin:return
    def api(method,data):return call("https://api.telegram.org/bot"+token+"/"+method,None,data,35)
    pending=None
    update_offer=None
    def send(chat_id,text,rows=None):
        rows=rows or [[("📊 وضعیت","وضعیت"),("💰 کیف پول","کیف پول")],[("▶️ شروع","شروع"),("⏸ توقف","توقف")],[("📜 گزارش","گزارش"),("⚙️ تنظیمات","تنظیمات")],[("🏢 کسب‌وکار","کسب‌وکار"),("💳 پرداخت","درخواست پرداخت")],[("👥 ایجنت‌ها","ایجنت‌ها"),("🤖 مدل‌ها","مدل‌ها")],[("🛠 مهارت‌ها","مهارت‌ها"),("📈 بک‌تست","بک‌تست")],[("🔄 آپدیت ربات","/update"),("🌐 پنل وب","وب")],[("🔌 تست اتصال","connection"),("💵 بودجه روزانه","budget")],[("💾 بکاپ","/backup")]]
        return api("sendMessage",{"chat_id":chat_id,"text":text[:3800],"reply_markup":{"inline_keyboard":[[{"text":label,"callback_data":value} for label,value in row] for row in rows]}})
    def settings_menu(chat_id):
        return send(chat_id,"تنظیمات GENESIS — کلیدها نمایش داده نمی‌شوند. برای کلیدهای حساس پنل وب از تونل SSH امن‌تر است.",[[("DeepSeek API","cfg:DEEPSEEK_API_KEY"),("Vibi API","cfg:VIBI_API_KEY")],[("مدل Vibi","cfg:VIBI_MODEL")],[("نرخ ورودی","cfg:VIBI_INPUT_RATE"),("نرخ خروجی","cfg:VIBI_OUTPUT_RATE")],[("DeepSeek","mode:deepseek"),("Vibi","mode:vibi"),("هر دو نوبتی","mode:alternate")],[("USDT BEP20","wallet:BSC"),("USDC Base","wallet:BASE")],[("بازگشت","/start")]])
    offset=None
    # Drop old queued commands on startup; never replay stale financial requests.
    try: api("deleteWebhook",{"drop_pending_updates":True})
    except Exception: return
    marker=Path(store.path).resolve().parent/"update-complete.json"
    if marker.is_file():
        try:
            result=json.loads(marker.read_text())
            if str(result.get("chat_id"))==admin:
                import maintenance
                if maintenance.git("rev-parse","HEAD")==result.get("commit"):
                    api("editMessageText",{"chat_id":result["chat_id"],"message_id":result["message_id"],"text":"✅ ۱۰۰٪ | نسخه جدید راه‌اندازی شد. ایجنت متوقف است؛ برای ادامه /run بزنید."})
                    marker.unlink()
        except Exception:pass
    while True:
        try:
            args={"timeout":20,"allowed_updates":["message","callback_query"]}
            if offset is not None:args["offset"]=offset
            r=api("getUpdates",args)
            for u in r.get("result",[]):
                offset=u["update_id"]+1
                cb=u.get("callback_query");m=cb.get("message",{}) if cb else u.get("message",{});ch=m.get("chat",{});uid=str((cb if cb else m).get("from",{}).get("id",""))
                if ch.get("type")!="private" or uid!=admin or str(ch.get("id"))!=admin:continue
                if cb: api("answerCallbackQuery",{"callback_query_id":cb["id"]})
                t=(cb.get("data","") if cb else m.get("text","")).strip()
                if not t:continue
                try:
                    s=store.snapshot();w=s.get("workspace",{})
                    if t=="/start": pending=None;update_offer=None
                    if t=="تنظیمات": pending=None;settings_menu(ch["id"]);continue
                    if t=="budget":
                        pending=None
                        send(ch["id"],"بودجه روزانه (UTC): $"+str(s["daily_limit"]/1000000)+"\nمصرف امروز: $"+str(s["daily"]/1000000)+"\nسقف کل API: $"+str(s["api_limit"]/1000000),[[("۰٫۱ دلار","budget:0.1"),("۰٫۵ دلار","budget:0.5")],[("۱ دلار","budget:1"),("۲ دلار","budget:2")],[("مبلغ دلخواه روزانه","budget:custom"),("سقف کل API","budget:total")],[("بازگشت","/start")]]);continue
                    if t.startswith("budget:"):
                        amount=t[7:]
                        if amount in ("custom","total"):
                            pending=("budget_total" if amount=="total" else "budget","");send(ch["id"],("سقف کل API" if amount=="total" else "بودجه روزانه")+" را به دلار با ارقام انگلیسی وارد کنید (تا ۱۰۰۰۰ دلار).",[[("لغو","/start")]]);continue
                        store.owner({"action":"budget_daily","amount":amount});send(ch["id"],"بودجه روزانه ذخیره شد: $"+amount);continue
                    if t.startswith("cfg:"):
                        k=t[4:]
                        if k not in FIELDS-{"TELEGRAM_ADMIN_ID","TELEGRAM_BOT_TOKEN"}:raise ValueError("invalid field")
                        pending=("setting",k);send(ch["id"],"مقدار "+k+" را ارسال کنید.",[[("لغو","/start")]]);continue
                    if t.startswith("wallet:"):
                        net=t[7:]
                        if net not in ("BASE","BSC"):raise ValueError("invalid network")
                        pending=("wallet",net);send(ch["id"],"آدرس عمومی کیف پول را ارسال کنید؛ نه کلید خصوصی.",[[("لغو","/start")]]);continue
                    if not cb and pending and not t.startswith("/"):
                        kind,value=pending;pending=None
                        if kind=="setting":
                            if value.endswith("_KEY"):
                                try:api("deleteMessage",{"chat_id":ch["id"],"message_id":m["message_id"]})
                                except Exception:pass
                            change(value,t)
                        elif kind in ("budget","budget_total"):store.owner({"action":"budget_total" if kind=="budget_total" else "budget_daily","amount":t})
                        elif kind=="verify":store.owner({"action":"invoice_verify","id":value,"tx":t})
                        else:store.owner({"action":"wallet_set","network":value,"address":t})
                        send(ch["id"],"تنظیم ذخیره شد.");continue
                    if t.startswith("mode:"):change("PROVIDER_MODE",t[5:]);out="حالت مدل ذخیره شد."
                    elif t=="وب":out="پنل وضعیت زنده: http://127.0.0.1:8765/status\nاز طریق تونل SSH به سرور متصل شوید. پنل مدیریت را بدون HTTPS روی اینترنت عمومی باز نکنید."
                    elif t in ("مهارت‌ها","بک‌تست"):out=json.dumps([x for x in w.get("records",[]) if x["kind"]==("skill" if t=="مهارت‌ها" else "backtest")][:10],ensure_ascii=False)
                    elif t=="/backup":
                        import maintenance
                        pending=None
                        files=maintenance.backups(store)
                        lines=["بکاپ خصوصی روی سرور (بدون کلید API و توکن):",str(Path(store.path).resolve().parent/"backups")]
                        lines.extend(x.name+" | "+str(round(x.stat().st_size/1024,1))+" KB" for x in files[:8])
                        if not files:lines.append("هنوز بکاپی وجود ندارد.")
                        send(ch["id"],"\n".join(lines),[[("ساخت بکاپ جدید","backup:create")],[("بازگشت","/start")]]);continue
                    elif t=="backup:create":
                        import maintenance
                        progress=send(ch["id"],"در حال ساخت نسخه پشتیبان سازگار از SQLite...")
                        try:
                            path=maintenance.backup(store)
                            api("editMessageText",{"chat_id":ch["id"],"message_id":progress["result"]["message_id"],"text":"✅ بکاپ ذخیره شد\n"+str(path)+"\n"+str(round(path.stat().st_size/1024,1))+" KB\nفایل شامل کلیدهای API نیست."})
                        except Exception:
                            api("editMessageText",{"chat_id":ch["id"],"message_id":progress["result"]["message_id"],"text":"❌ ساخت بکاپ ناموفق بود؛ فایل ناقص قابل استفاده نیست."})
                        continue
                    elif t=="/update":
                        import maintenance
                        pending=None;update_offer=None
                        p=send(ch["id"],"۰٪ | بررسی نسخه GitHub")
                        mid=p["result"]["message_id"]
                        try:
                            head,remote=maintenance.candidate()
                            if head==remote:
                                text="۱۰۰٪ | نسخه نصب‌شده به‌روز است: "+head[:12];rows=[[{"text":"بازگشت","callback_data":"/start"}]]
                            else:
                                update_offer=(remote,time.monotonic()+300)
                                text="نسخه جدید موجود است.\n"+head[:12]+" → "+remote[:12]+"\nبا تأیید شما فعالیت اقتصادی متوقف می‌شود، بکاپ گرفته می‌شود، تست‌ها اجرا می‌شوند و سرویس راه‌اندازی مجدد می‌شود."
                                rows=[[{"text":"تأیید نصب نسخه جدید","callback_data":"update:confirm"},{"text":"لغو","callback_data":"/start"}]]
                            api("editMessageText",{"chat_id":ch["id"],"message_id":mid,"text":text,"reply_markup":{"inline_keyboard":rows}})
                        except Exception:
                            api("editMessageText",{"chat_id":ch["id"],"message_id":mid,"text":"❌ بررسی GitHub ناموفق بود."})
                        continue
                    elif t=="update:confirm":
                        import maintenance
                        offer=update_offer;update_offer=None
                        if not offer or time.monotonic()>offer[1] or engine is None:
                            send(ch["id"],"درخواست منقضی شده؛ دوباره /update بزنید.");continue
                        p=send(ch["id"],"۰٪ | شروع نصب")
                        mid=p["result"]["message_id"]
                        def step(percent,label):
                            try:api("editMessageText",{"chat_id":ch["id"],"message_id":mid,"text":str(percent)+"% | "+label})
                            except Exception:pass
                        try:
                            installed=maintenance.install(store,engine,offer[0],step)
                            if not installed:step(100,"نسخه به‌روز است");continue
                            store.control("pause")
                            # Acknowledge installation before systemd restarts; no model can invoke this path.
                            marker=Path(store.path).resolve().parent/"update-complete.json"
                            marker.write_text(json.dumps({"chat_id":ch["id"],"message_id":mid,"commit":offer[0]}))
                            os.chmod(marker,0o600)
                            os._exit(0)
                        except Exception as e:
                            step(0,"❌ نصب متوقف شد: "+str(e)[:180]+" | وضعیت نسخه و بکاپ را بررسی کنید. برای ادامه فعالیت /run بزنید.")
                        continue
                    elif t=="وضعیت":
                        a=s.get("activity",{});last=s["journal"][0] if s["journal"] else {}
                        out="GENESIS | "+s["state"]+"\nفعالیت: "+{"api":"در انتظار پاسخ مدل","search":"جست‌وجو","processing":"پردازش","checking":"بررسی بودجه","completed":"پایان چرخه","error":"خطا","waiting":"منتظر"}.get(a.get("phase"),"نامشخص")+"\n"+a.get("detail","")+"\nآخرین ثبت: "+last.get("title","—")+"\n"+last.get("summary","")[:350]+"\nمصرف امروز: $"+str(s["daily"]/1e6)+" / $"+str(s["daily_limit"]/1e6)+"\nمصرف کل: $"+str(s["api"]/1e6)+" / $"+str(s["api_limit"]/1e6)
                    elif t in ("شروع","/run","توقف","/pause"):
                        a="start" if t in ("شروع","/run") else "pause";out=str(store.owner({"action":a}))
                        if a=="start":wake.set()
                    elif t.startswith("/set "):
                        # Telegram bot chats are not end-to-end encrypted. Best-effort delete.
                        _,k,v=t.split(" ",2)
                        if k not in FIELDS-{"TELEGRAM_ADMIN_ID","TELEGRAM_BOT_TOKEN"}:raise ValueError("setting not permitted here")
                        if k.endswith("_KEY"):
                            try:api("deleteMessage",{"chat_id":ch["id"],"message_id":m["message_id"]})
                            except Exception:pass
                        change(k,v);out="تنظیم ذخیره شد. کلیدها را در صورت افشا تعویض کنید."
                    elif t=="connection":
                        send(ch["id"],"تست دسترسی API بدون ارسال درخواست تولید متن. این تست پاسخ‌گویی خود مدل را تضمین نمی‌کند.",[[("تست DeepSeek","test:deepseek"),("تست Vibi","test:vibi")],[("تست هر دو","test:both")],[("بازگشت","/start")]]);continue
                    elif t in ("test:deepseek","test:vibi","test:both"):
                        d=settings(); names=["deepseek","vibi"] if t=="test:both" else [t.split(":")[1]]
                        p=send(ch["id"],"در حال بررسی اتصال...")
                        results=[]
                        for name in names:
                            key=d["DEEPSEEK_API_KEY" if name=="deepseek" else "VIBI_API_KEY"]
                            label="DeepSeek" if name=="deepseek" else "Vibi"
                            if not key:results.append(label+": کلید تنظیم نشده");continue
                            begin=time.monotonic()
                            try:
                                url="https://api.deepseek.com/models" if name=="deepseek" else "https://api.vibi.top/v1/models"
                                response=call(url,key,timeout=15)
                                data=response.get("data")
                                if not isinstance(data,list):raise ValueError("unexpected response")
                                model="deepseek-flash" if name=="deepseek" else d["VIBI_MODEL"]
                                found=any(isinstance(x,dict) and x.get("id")==model for x in data)
                                results.append("✅ "+label+" | "+str(round((time.monotonic()-begin)*1000))+" ms | "+str(len(data))+" مدل\n"+("مدل انتخابی در فهرست است" if found else "مدل انتخابی در فهرست نیست یا تنظیم نشده"))
                            except RuntimeError as e:results.append("❌ "+label+" | "+str(e))
                            except Exception:results.append("❌ "+label+" | پاسخ نامعتبر")
                        api("editMessageText",{"chat_id":ch["id"],"message_id":p["result"]["message_id"],"text":"نتیجه تست دسترسی (بدون تولید متن)\n\n"+"\n\n".join(results),"reply_markup":{"inline_keyboard":[[{"text":"تست مجدد","callback_data":t}],[{"text":"بازگشت","callback_data":"/start"}]]}});continue
                    elif t=="مدل‌ها" or t=="/models":
                        d=settings()
                        out="مدل DeepSeek: deepseek-flash\nمدل Vibi: "+(d["VIBI_MODEL"] or "تنظیم نشده")+"\nحالت: "+(d["PROVIDER_MODE"] or "deepseek")
                        if not d["VIBI_API_KEY"]:out+="\nابتدا کلید Vibi را از تنظیمات ثبت کنید."
                        else:
                            try:
                                ids=models()
                                out+="\n\nمدل‌های موجود:\n"+("\n".join(ids) if ids else "فهرست خالی است؛ شناسه دقیق مدل را از پنل Vibi وارد کنید.")
                            except RuntimeError as e:
                                msg=str(e)
                                hints={"provider HTTP 401":"کلید Vibi نامعتبر است یا مجوز ندارد (401).","provider HTTP 403":"دسترسی به فهرست مدل‌ها مجاز نیست (403).","provider HTTP 404":"مسیر /v1/models در Vibi یافت نشد (404). شناسه مدل را از پنل Vibi وارد کنید.","provider HTTP 429":"محدودیت درخواست یا اعتبار حساب (429)."}
                                out+="\n\n"+hints.get(msg,msg)
                            except ValueError:out+="\nفرمت فهرست مدل‌های Vibi پشتیبانی نمی‌شود؛ شناسه مدل را دستی وارد کنید."
                        send(ch["id"],out,[[("تنظیم کلید Vibi","cfg:VIBI_API_KEY"),("تنظیم مدل","cfg:VIBI_MODEL")],[("بازگشت","/start")]]);continue
                    elif t=="کیف پول":out=json.dumps({k:w.get(k) for k in ("wallet","wallet_network","wallet_balance","api_balance")},ensure_ascii=False,indent=2)
                    elif t.startswith("/wallet "):
                        _,net,addr=t.split(" ",2);out=str(store.owner({"action":"wallet_set","network":net,"address":addr}))
                    elif t=="/wallet_refresh":out=str(store.owner({"action":"wallet_refresh"}))
                    elif t=="/api_refresh":out=str(store.owner({"action":"api_refresh"}))
                    elif t=="گزارش":out="\n".join(str(x["id"])+" "+x["title"]+" "+x["summary"][:200] for x in s["journal"][:10])
                    elif t=="ایجنت‌ها":
                        labels={"queued":"در صف","running":"در حال اجرا","done":"انجام‌شده","interrupted":"متوقف‌شده"}
                        jobs=s["jobs"]
                        out="ایجنت اصلی: GENESIS\nوضعیت: "+{"running":"فعال","paused":"متوقف","closed":"پایان‌یافته"}.get(s["state"],s["state"])+"\nوظایف تخصصی: "+str(len(jobs))
                        if not jobs:out+="\nهنوز هیچ وظیفه تخصصی ایجاد نشده است."
                        else:out+="\n"+"\n".join("#"+str(j["id"])+" | "+labels.get(j["status"],j["status"])+"\n"+j["task"][:300] for j in jobs[:8])
                        proposals=[x for x in s["journal"] if x["kind"]=="specialist" and x["status"]=="pending"]
                        buttons=[]
                        for x in proposals[:5]:
                            out+="\nپیشنهاد #"+str(x["id"])+" "+x["title"]+"\n"+x["content"][:250]
                            buttons.append([("تأیید #"+str(x["id"]),"/accept "+str(x["id"])),("رد #"+str(x["id"]),"/reject "+str(x["id"]))])
                        buttons.append([("بازگشت","/start")]);send(ch["id"],out,buttons);continue
                    elif t=="درخواست پرداخت":
                        records=[x for x in w.get("records",[]) if x["kind"]=="invoice"][:10]
                        buttons=[];lines=["فاکتورهای دریافت درآمد"]
                        for x in records:
                            lines.append("#"+str(x["id"])+" | "+x["title"]+" | "+x["status"])
                            if x["status"]=="draft":buttons.append([("صدور فاکتور #"+str(x["id"]),"/invoice_issue "+str(x["id"]))])
                            elif x["status"]=="issued":buttons.append([("متن پرداخت #"+str(x["id"]),"pay:"+str(x["id"])),("تأیید تراکنش","verify:"+str(x["id"]))])
                        if not records:lines.append("هنوز فاکتوری پیشنهاد نشده است.")
                        buttons.append([("بازگشت","/start")]);send(ch["id"],"\n".join(lines),buttons);continue
                    elif t.startswith("pay:"):
                        id=int(t[4:]);x=next(z for z in w["records"] if z["id"]==id and z["kind"]=="invoice" and z["status"]=="issued");b=x["body"]
                        out="Invoice #"+str(id)+"\nAmount: "+str(Decimal(b["amount"])/1000000)+" "+b["token"]+"\nNetwork: "+b["network"]+"\nReceive address: "+b["address"]+"\nPlease send the transaction hash after payment.\n"+str(b.get("description",""))
                    elif t.startswith("verify:"):
                        id=int(t[7:]);pending=("verify",id);send(ch["id"],"شناسه تراکنش مربوط به همین فاکتور را ارسال کنید.",[[("لغو","/start")]]);continue
                    elif t=="کسب‌وکار":
                        kinds=("business","order","product") if t=="کسب‌وکار" else ("invoice","topup")
                        out=json.dumps([x for x in w.get("records",[]) if x["kind"] in kinds][:10],ensure_ascii=False)
                    elif t=="تنظیمات":out=json.dumps(public(),ensure_ascii=False,indent=2)+"\n/set PROVIDER_MODE alternate\n/set VIBI_MODEL model-id\n/set VIBI_INPUT_RATE 0.5\n/set VIBI_OUTPUT_RATE 1.0\n/set VIBI_API_KEY key\n/set DEEPSEEK_API_KEY key\nقیمت‌ها نمونه هستند؛ قیمت واقعی حساب را وارد کنید. برای کلیدها پنل وب امن‌تر است.\n/wallet BSC 0x...\n/wallet_refresh\n/api_refresh"
                    elif t.startswith("/review "):
                        _,id,decision=t.split();out=str(store.owner({"action":"module_review","id":int(id),"decision":decision}))
                    elif t.startswith("/business "):
                        _,id,status=t.split();out=str(store.owner({"action":"business_status","id":int(id),"status":status}))
                    elif t.startswith("/order_status "):
                        _,id,status=t.split();out=str(store.owner({"action":"customer_status","id":int(id),"status":status}))
                    elif t.startswith("/accept ") or t.startswith("/reject "):
                        a,id=t[1:].split();out=str(store.owner({"action":a,"id":int(id)}))
                    elif t.startswith("/invoice_issue "):
                        out=str(store.owner({"action":"invoice_issue","id":int(t.split()[1])}))
                    elif t.startswith("/invoice_verify "):
                        _,id,tx=t.split();out=str(store.owner({"action":"invoice_verify","id":int(id),"tx":tx}))
                    else:out="GENESIS | "+s["mode"]+"\nوضعیت: "+s["state"]+"\nدفتر مالی: "+str(s["balance"]/1e6)+" USD\nمصرف امروز: "+str(s["daily"]/1e6)+" USD\nچرخه‌ها: "+str(s["cycles"])
                    send(ch["id"],out or "بدون رکورد")
                except Exception:send(ch["id"],"خطا؛ تنظیمات و وضعیت را بررسی کنید.")
        except Exception:time.sleep(5)
