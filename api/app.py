from __future__ import annotations
import os, re, socket, ipaddress, asyncio
from collections import deque
from urllib.parse import urljoin, urlparse, urldefrag
from urllib.robotparser import RobotFileParser
from urllib.request import urlopen
from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, HttpUrl
import httpx
from bs4 import BeautifulSoup
from supabase import create_client, Client
from dotenv import load_dotenv

load_dotenv()
SUPABASE_URL=os.getenv("SUPABASE_URL","")
SUPABASE_ANON_KEY=os.getenv("SUPABASE_ANON_KEY","")
MAX_PAGES=int(os.getenv("MAX_CRAWL_PAGES","40"))
if not SUPABASE_URL or not SUPABASE_ANON_KEY:
    print("WARNING: Supabase auth is not configured. API requests will fail until env vars are set.")
supabase: Client | None = create_client(SUPABASE_URL,SUPABASE_ANON_KEY) if SUPABASE_URL and SUPABASE_ANON_KEY else None
app=FastAPI(title="CompanyGraph API",version="0.2.0")
origins=[x.strip() for x in os.getenv("ALLOWED_ORIGINS","http://localhost:3000").split(",") if x.strip()]
app.add_middleware(CORSMiddleware,allow_origins=origins,allow_credentials=True,allow_methods=["GET","POST"],allow_headers=["Authorization","Content-Type"])
bearer=HTTPBearer(auto_error=False)

ACTIVITY_TERMS={
 "Banking & financial inclusion":["business correspondent","banking correspondent","financial inclusion","micro banking","aeps","aadhaar enabled payment","customer service point","banking kiosk","money transfer","last mile banking"],
 "Payments":["payment gateway","payment processing","upi","merchant acquiring","bill payment","digital payments","remittance"],
 "Technology services":["software development","saas","cloud services","it services","technology solutions","system integration","managed services"],
 "Business process services":["business process outsourcing","bpo","call centre","customer support","back office","data processing","document processing"],
 "Consulting & advisory":["consulting","advisory","management consulting","tax advisory","financial advisory"],
 "Manufacturing":["manufacturing","manufactures","production facility","assembly","industrial products"],
 "Distribution & trading":["distribution","distributor","trading","dealership","wholesale","retail network"],
 "Insurance services":["insurance distribution","insurance broking","insurance intermediary","insurance services"],
 "Lending & microfinance":["microfinance","micro finance","loan origination","lending","credit facilitation","joint liability group"]
}
class CrawlRequest(BaseModel):
    url: HttpUrl
    max_pages:int=Field(30,ge=1,le=100)
    max_depth:int=Field(2,ge=0,le=4)

async def current_user(creds:HTTPAuthorizationCredentials=Depends(bearer)):
    if not creds or not supabase: raise HTTPException(401,"Authentication required.")
    try:
        result=supabase.auth.get_user(creds.credentials)
        if not result or not result.user: raise ValueError("No user")
        return result.user
    except Exception: raise HTTPException(401,"Invalid or expired session. Please sign in again.")

def public_host(host:str)->bool:
    try:
        ips={ipaddress.ip_address(x[4][0]) for x in socket.getaddrinfo(host,None)}
        return bool(ips) and all(ip.is_global for ip in ips)
    except Exception:return False

def clean_text(soup):
    for tag in soup(["script","style","noscript","svg","nav","footer","header"]):tag.decompose()
    return re.sub(r"\s+"," ",soup.get_text(" ",strip=True)).strip()

def classify(text):
    low=text.lower();out=[]
    for category,terms in ACTIVITY_TERMS.items():
        hits=[t for t in terms if t in low]
        if hits:out.append({"category":category,"terms":hits[:8]})
    return out

async def fetch(client,url,root_host):
    p=urlparse(url)
    if p.scheme not in ("http","https") or not p.hostname or p.hostname!=root_host or not public_host(p.hostname):return None,None,"Blocked host"
    try:
        r=await client.get(url,follow_redirects=False)
        if r.status_code in (301,302,303,307,308):
            dest=urljoin(url,r.headers.get("location",""));dp=urlparse(dest)
            if dp.hostname!=root_host or not public_host(dp.hostname or ""):return None,None,"Blocked redirect"
            r=await client.get(dest,follow_redirects=False)
        if r.status_code>=400:return None,None,f"HTTP {r.status_code}"
        if "text/html" not in r.headers.get("content-type","").lower():return None,None,"Not HTML"
        if len(r.content)>2_000_000:return None,None,"Page over 2 MB"
        return r.text,str(r.url),None
    except Exception as e:return None,None,str(e)[:160]

@app.get("/api/health")
async def health():return {"ok":True,"version":"0.2.0"}

@app.post("/api/crawl")
async def crawl(req:CrawlRequest,user=Depends(current_user)):
    root=str(req.url).rstrip("/");parsed=urlparse(root);host=parsed.hostname or ""
    if not host or not public_host(host):raise HTTPException(400,"Only public company websites are allowed.")
    max_pages=min(req.max_pages,MAX_PAGES)
    robots=RobotFileParser();robots.set_url(f"{parsed.scheme}://{host}/robots.txt")
    try:
        robots.read()
    except Exception:
        pass
    queue=deque([(root,0)]);seen=set();pages=[];page_nodes=[];activities={};headers={"User-Agent":"CompanyGraphResearchBot/0.2 (company research; respectful crawl)"}
    timeout=httpx.Timeout(15,connect=7)
    async with httpx.AsyncClient(headers=headers,timeout=timeout,limits=httpx.Limits(max_connections=4)) as client:
        while queue and len(pages)<max_pages:
            url,depth=queue.popleft();url,_=urldefrag(url)
            if url in seen:continue
            seen.add(url)
            if not robots.can_fetch(headers["User-Agent"],url):
                pages.append({"url":url,"title":urlparse(url).path or "/","status":"skipped","error":"Disallowed by robots.txt","depth":depth});continue
            html,final,error=await fetch(client,url,host)
            if not html:
                pages.append({"url":url,"title":urlparse(url).path or "/","status":"skipped","error":error,"depth":depth});continue
            soup=BeautifulSoup(html,"html.parser");title=(soup.title.get_text(" ",strip=True) if soup.title else urlparse(final).path or "Home")[:160]
            text=clean_text(soup);pid=f"page:{len(page_nodes)+1}"
            pages.append({"id":pid,"url":final,"title":title,"status":"ok","depth":depth,"summary":text[:1800],"characters":len(text)})
            page_nodes.append({"id":pid,"label":title[:38],"type":"page","url":final,"depth":depth,"summary":text[:1800]})
            for item in classify(text):
                a=activities.setdefault(item["category"],{"terms":set(),"sources":[]})
                a["terms"].update(item["terms"]);a["sources"].append(pid)
            if depth<req.max_depth:
                for a in soup.find_all("a",href=True):
                    href,_=urldefrag(urljoin(final,a["href"]));hp=urlparse(href)
                    if hp.scheme in ("http","https") and hp.hostname==host and href not in seen and not re.search(r"\.(pdf|jpg|jpeg|png|gif|svg|zip|docx?|xlsx?|pptx?|mp4|css|js)(\?|$)",hp.path,re.I):
                        queue.append((href,depth+1))
            await asyncio.sleep(0.35)
    company={"id":"company","label":host,"type":"company","url":root}
    nodes=[company]+page_nodes;edges=[{"source":"company","target":p["id"],"label":"website page"} for p in page_nodes]
    for i,(cat,info) in enumerate(activities.items(),1):
        aid=f"activity:{i}";nodes.append({"id":aid,"label":cat,"type":"activity","terms":sorted(info["terms"]),"sources":sorted(set(info["sources"]))})
        edges.append({"source":"company","target":aid,"label":"possible activity"})
        for sid in sorted(set(info["sources"])):edges.append({"source":aid,"target":sid,"label":"evidence on"})
    return {"company":{"name":host,"url":root},"nodes":nodes,"edges":edges,"pages":pages,"status":"complete","error":None}
