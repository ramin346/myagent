"""Public opportunity research and owner-reviewed sales publishing drafts."""
import json,re
from urllib.request import Request,urlopen
from urllib.parse import urlencode,urlsplit

def discover(query):
    if not isinstance(query,str) or not 2<=len(query.strip())<=180:raise ValueError("Search query must contain 2–180 characters")
    url="https://hn.algolia.com/api/v1/search?"+urlencode({"query":query,"tags":"story","hitsPerPage":8})
    with urlopen(Request(url,headers={"User-Agent":"GENESIS public market research/1.0"}),timeout=20) as response:
        raw=response.read(1000001)
    if len(raw)>1000000:raise ValueError("Research response too large")
    data=json.loads(raw)
    results=[]
    for hit in data.get("hits",[])[:8]:
        ident=str(hit.get("objectID",""))
        if not re.fullmatch(r"[0-9]+",ident):continue
        results.append({"title":str(hit.get("title") or "")[:180],"url":"https://news.ycombinator.com/item?id="+ident,"created_at":str(hit.get("created_at",""))[:40],"source":"Hacker News","status":"unverified market signal, not confirmed buyer"})
    return results

def draft(channel,text):
    if channel not in ("facebook","reddit","telegram","github","website","hackernews"):raise ValueError("unsupported channel")
    if not isinstance(text,str) or not 1<=len(text.strip())<=6500:raise ValueError("invalid sales draft")
    return {"channel":channel,"text":text.strip(),"notice":"Owner review required; post only where permitted. No unsolicited messages."}
