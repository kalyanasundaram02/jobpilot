"""Jobpilot personal server. Keep the listener on loopback."""
import concurrent.futures as cf
import gzip
import json
import os
from pathlib import Path
import re
import sqlite3
from threading import Lock, Event, Thread
import time
import webbrowser
import zipfile
import io

from fastapi import FastAPI, HTTPException, Request, UploadFile, Form
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import httpx
import uvicorn
import sources
import india
import portal_jobs
import agent
import codex_bridge

ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get('JOBPILOT_DATA',ROOT/'private'))
DATA.mkdir(parents=True,exist_ok=True)
ALERTS=DATA/'job-alerts'
ALERTS.mkdir(exist_ok=True)
PORT=8741
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
db=sqlite3.connect(DATA/'local.db',check_same_thread=False)
db.execute('CREATE TABLE IF NOT EXISTS store(k TEXT PRIMARY KEY, value BLOB)')
lock=Lock()
def put(k,v):
    with lock,db:db.execute('REPLACE INTO store VALUES(?,?)',(k,v))
def get(k,d=None):
    with lock:r=db.execute('SELECT value FROM store WHERE k=?',(k,)).fetchone()
    return r[0] if r else d
def save(k,v):put(k,json.dumps(v))
def read(k,d):return json.loads(get(k,'null')) or d

@app.middleware('http')
async def private(req:Request,call_next):
    host=req.headers.get('host','')
    if host not in (f'127.0.0.1:{PORT}',f'localhost:{PORT}') or (
        req.headers.get('origin') and req.headers['origin']!='http://'+host) or (
        req.url.path.startswith('/api/') and req.headers.get('x-jobpilot')!='local'):
        return JSONResponse({'detail':'Use the local Jobpilot window'},403)
    if int(req.headers.get('content-length','0'))>11_000_000:
        return JSONResponse({'detail':'File exceeds 10 MB'},413)
    r=await call_next(req)
    r.headers['Content-Security-Policy']="default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    r.headers['Cache-Control']='no-store'
    r.headers['X-Content-Type-Options']='nosniff'
    return r

class Query(BaseModel):
    role:str=Field(min_length=1,max_length=500)
    location:str=Field('',max_length=100)
    years:float|None=Field(None,ge=0,le=70)
    salary:float|None=Field(None,ge=0,le=1e10)
    currency:str=Field('INR',pattern='^(INR|USD|EUR|GBP)$')
    unknown:bool=False

with gzip.open(ROOT/'initial.json.gz','rt',encoding='utf8') as file:stamp,initial=json.load(file)
default=Query(role='Software Engineer',location='Bengaluru').model_dump()
last=read('results',dict(query=default,jobs=initial,stamp=stamp,report=[],sample=True))
saved=read('saved',{})
apps=read('applications',{})
for a in apps.values():
    if a['status'] in ['Queued','Filling','Submitting']:
        a.update(status='Review',note='Interrupted. Verify receipt before retrying.')
save('applications',apps)
jobs={j['id']:j for j in [*last['jobs'],*saved.values(),*(a['job'] for a in apps.values())]}
progress={'done':0,'total':0,'running':False}
searchlock=Lock()
batchlock=Lock()
stop=Event()

def public(j):return {k:v for k,v in j.items() if k!='body'}
def listing(r):return dict(r,jobs=[public(j) for j in r['jobs']])
def history():
    return {k:dict(a,job=public(a['job'])) for k,a in list(apps.items())}
@app.get('/')
def home():return FileResponse(ROOT/'web/index.html')
app.mount('/web',StaticFiles(directory=ROOT/'web'),name='web')

@app.get('/api/state')
def state():
    return dict(last=listing(last),saved=[public(j) for j in saved.values()],apps=history(),
        profile=read('profile',{}),boards=read('boards',[]),running=batchlock.locked(),
        importCount=len(recent_imports()),boardCount=len(sources.boards()),brands=[p.stem for p in (ROOT/'web/icons').glob('*.svg')])
@app.get('/api/jobs/{key}')
def job(key:str):
    if key not in jobs:raise HTTPException(404,'Refresh your jobs.')
    return jobs[key]

@app.get('/api/codex')
def codex_status():
    ready,message=codex_bridge.status()
    return dict(ready=ready,message=message)

@app.post('/api/codex/test')
def test_codex():
    ready,message=codex_bridge.status()
    if not ready:return dict(ready=False,message=message)
    answers,note=codex_bridge.draft({'company':'Example','role':'Test engineer'},
        'I built an automated test suite for a calculator.',{0:'Describe a project you built.'},Event())
    return dict(ready=bool(answers),message='Sample response received. Codex is working.' if answers else note)
@app.post('/api/save/{key}')
def bookmark(key:str):
    if key not in jobs:raise HTTPException(404,'Job unavailable')
    if key in saved:saved.pop(key)
    else:saved[key]=jobs[key]
    save('saved',saved)
    return key in saved

@app.post('/api/profile')
async def profile(fields:str=Form(),resume:UploadFile|None=None):
    data=json.loads(fields)
    fields={k:str(data.get(k,'')).strip()[:500] for k in agent.FIELDS}
    if not all(fields.get(k) for k in ['first','last','email','phone']):
        raise HTTPException(400,'Enter your name, email and phone number.')
    fields['answers']=str(data.get('answers',''))[:15000]
    fields['notes']=str(data.get('notes','')).strip()[:5000]
    fields['file']=read('profile',{}).get('file','')
    if resume and resume.filename:
        content=await resume.read(10_000_001)
        if len(content)>10_000_000:raise HTTPException(400,'Resume must be under 10 MB.')
        ext=Path(resume.filename).suffix.lower()
        valid=ext=='.pdf' and content.startswith(b'%PDF-')
        if ext=='.docx' and zipfile.is_zipfile(io.BytesIO(content)):
            with zipfile.ZipFile(io.BytesIO(content)) as f:valid='word/document.xml' in f.namelist()
        if not valid:raise HTTPException(400,'Choose a valid PDF or DOCX resume.')
        fields['file']=re.sub(r'[^\w. ()-]','_',Path(resume.filename).name)
        put('resume',content)
    save('profile',fields)
    return fields

@app.post('/api/boards')
def configure(boards:list[str]):
    valid=[b.strip().lower() for b in boards if b.strip()]
    if any(not re.fullmatch(r'(gh|lever|ash):[a-z0-9_-]{1,80}',s) for s in valid):
        raise HTTPException(400,'Use one board per line, e.g. gh:stripe')
    save('boards',valid)
    return valid

def fetch(item):
    p,b=item
    key='feed/'+p+'/'+b
    cached=get(key)
    name=sources.PROVIDERS[p]+(' · '+b if b else '')
    if cached:
        when,rows=json.loads(gzip.decompress(cached))
        if time.time()-when<(21600 if p in ('remotive','jobicy','remote') else 1800):
            return name,'Cached',rows,when
    try:
        r=httpx.get(sources.URLS[p].format(b),timeout=16,follow_redirects=False,
                    headers={'User-Agent':'Jobpilot/1.0 (personal job reader)','Accept-Encoding':'gzip, deflate'})
        r.raise_for_status()
        rows=sources.parse(p,b,r.json())
        when=int(time.time())
        put(key,gzip.compress(json.dumps([when,rows]).encode(),compresslevel=2))
        return name,'Fetched',rows,when
    except Exception as e:
        reason='HTTP '+str(e.response.status_code) if isinstance(e,httpx.HTTPStatusError) else 'Unavailable'
        if cached and time.time()-when<86400:return name,reason+' · older cache',rows,when
        return name,reason,[],0

def fetch_india(name,q):
    key='portal/3/'+name+'/'+json.dumps([india.searches(name,q),q['location'].lower()])
    cached=get(key)
    if cached:
        when,status,rows=json.loads(gzip.decompress(cached))
        if time.time()-when<1800:return name,'Cached · '+status,rows,when
    try:
        message,items,ok=india.fetch(name,q)
        if ok:
            stamp=int(time.time())
            put(key,gzip.compress(json.dumps([stamp,message,items]).encode(),compresslevel=2))
            return name,message,items,stamp
    except Exception as e:
        message='HTTP '+str(e.response.status_code) if isinstance(e,httpx.HTTPStatusError) else 'Unavailable'
    if cached and time.time()-when<86400:return name,'Older cache · '+message,rows,when
    return name,message,[],0

def recent_imports():
    cutoff=time.time()-30*86400
    return [j for j in read('portal-imports',[]) if j['imported']>=cutoff]


def local_cards():
    cards={j['url']:j for j in recent_imports()}
    failed=0
    # Only read explicit job alert files in the dedicated local folder.
    if not ALERTS.is_symlink():
        files=[]
        for path in ALERTS.iterdir():
            try:
                if path.suffix.lower() not in ('.eml','.html','.htm') or path.is_symlink() or not path.is_file():continue
                modified=int(path.stat().st_mtime)
                if modified>=time.time()-30*86400:files.append((modified,path))
            except OSError:failed+=1
        for modified,path in sorted(files,reverse=True)[:20]:
            try:
                if path.stat().st_size>6_000_000:failed+=1;continue
                rows=portal_jobs.read_import(path.read_bytes(),path.name)
                if not rows:failed+=1
                for j in rows:
                    if len(cards)>=1000:break
                    cards.setdefault(j['url'],dict(j,imported=modified))
            except Exception:failed+=1
    return list(cards.values()),failed


@app.post('/api/imports')
def import_cards(files:list[UploadFile]):
    if len(files)>10:raise HTTPException(400,'Choose up to 10 files at a time.')
    if not searchlock.acquire(False):raise HTTPException(409,'Wait for the search to finish.')
    try:
        cards={j['url']:j for j in recent_imports()}
        added=set()
        skipped=0
        for file in files:
            try:
                raw=file.file.read(6_000_001)
                if len(raw)>6_000_000:skipped+=1;continue
                rows=portal_jobs.read_import(raw,file.filename or '')
                if not rows:skipped+=1
                for j in rows:
                    cards[j['url']]=dict(j,imported=int(time.time()))
                    added.add(j['url'])
            except Exception:skipped+=1
        if not added:
            raise HTTPException(400,'No supported job links found. Copy full job cards including linked titles, company and city, or choose an HTML alert under 6 MB.')
        rows=sorted(cards.values(),key=lambda j:-j['imported'])[:500]
        save('portal-imports',rows)
        return dict(count=len(rows),read=len(added),skipped=skipped)
    finally:searchlock.release()


@app.post('/api/imports/clear')
def clear_cards():
    if not searchlock.acquire(False):raise HTTPException(409,'Wait for the search to finish.')
    try:save('portal-imports',[])
    finally:searchlock.release()
    return True


@app.get('/api/progress')
def status():return progress
@app.post('/api/search')
def search(query:Query):
    global last
    if not searchlock.acquire(False):raise HTTPException(409,'Another search is running.')
    try:
        q=query.model_dump()
        allboards=list(dict.fromkeys(sources.boards()+[tuple(s.split(':')) for s in read('boards',[])]))
        if not sources.plan(q['role']):raise HTTPException(400,'Enter a job title or keyword.')
        portals=list(india.PORTALS) if q['currency']=='INR' or not q['location'] or sources.in_india(q['location']) or sources.terms(q['location'])=={'remote'} else []
        progress.update(done=0,total=len(allboards)+len(portals)+1,running=True)
        imports,unreadable=local_cards()
        counts=dict(location=0,role=0,experience=0,salary=0,unknown=0,duplicate=0)

        seen=set()
        result=[]
        report=[]
        with cf.ThreadPoolExecutor(6+len(portals)) as pool:
            futs={pool.submit(fetch_india,name,q):i for i,name in enumerate(portals)}
            futs.update({pool.submit(fetch,x):n+len(portals) for n,x in enumerate(allboards)})
            def streams():
                for f in cf.as_completed(futs):
                    yield futs[f],f.result()
                for source in ['LinkedIn','Naukri','Indeed','Job Hai']:
                    batch=[j for j in imports if j['source']==source]
                    if batch:
                        yield -1,(source+' · local','Imported',batch,max(j['imported'] for j in batch))
            for rank,(name,status,items,stamp) in streams():
                matches=0
                for j in items:
                    if j['url'] in seen:
                        counts['duplicate']+=1
                        continue
                    rejected=sources.filter_reason(j,q)
                    if rejected=='location':
                        counts['location']+=1
                        continue
                    score,why=sources.evidence(j,q['role'])
                    if not score:
                        counts['role']+=1
                        continue
                    if rejected:
                        counts[rejected]+=1
                        continue
                    seen.add(j['url'])
                    result.append((rank,dict(j,score=score,why=why)))
                    matches+=1
                report.append([name,status,matches,len(items),stamp])
                if rank>=0:progress['done']+=1
            progress['done']=progress['total']
        if not any(r[-1] for r in report):raise HTTPException(502,'No feeds responded. Check your internet connection and retry.')
        found=[]
        syndicated={}
        for _,j in sorted(result,key=lambda x:x[0]):
            if j['source'] in portals or j.get('imported'):
                signature=tuple(re.sub('[^a-z0-9]+','',j[k].lower()) for k in ('company','role','location'))
                other=syndicated.get(signature)
                if (other and all(signature) and other['source']!=j['source']
                        and j['company']!='Undisclosed employer'):
                    counts['duplicate']+=1
                    continue
                syndicated[signature]=j
            found.append(j)
        jobs.update({j['id']:j for j in found})
        last=dict(query=q,jobs=found,stamp=int(time.time()),report=sorted(report,key=lambda r:(r[0] not in india.PORTALS,r[0])),sample=False,expanded=sources.expanded(q['role']),rejected=counts,portals=portals,unreadable=unreadable,localCount=len(imports))
        save('results',last)
        return listing(last)
    finally:
        progress['running']=False
        searchlock.release()

def update(key,status,note):
    apps[key]=dict(job=jobs[key],status=status,note=note,stamp=int(time.time()))
    save('applications',apps)
def run_batch(keys,auto,profile,content,use_codex):
    released=False
    def finished():
        nonlocal released
        released=True
        batchlock.release()
    try:
        agent.run([jobs[i] for i in keys],profile,content,auto,stop,update,finished,use_codex)
    except Exception:
        if released:return
        for k in keys:
            if apps[k]['status'] in ['Queued','Filling','Submitting']:update(k,'Review','Browser interrupted. Check the employer site and your local browser setup.')
    finally:
        if not released:finished()

class Batch(BaseModel):
    keys:list[str]=Field(min_length=1)
    submit:bool=False
    codex:bool=False
@app.post('/api/apply')
def start(data:Batch):
    credentials=read('profile',{})
    content=get('resume')
    keys=list(dict.fromkeys(data.keys))
    if not credentials or not content:raise HTTPException(400,'Add your profile and resume first.')
    if data.codex:
        if not credentials.get('notes'):raise HTTPException(400,'Add career notes in Profile & resume first.')
        ready,message=codex_bridge.status()
        if not ready:raise HTTPException(400,message)
    if any(k not in jobs or k in apps and apps[k]['status'] not in ['Stopped','Failed'] for k in keys):
        raise HTTPException(409,'One or more jobs are already tracked. Check Applications.')
    if not batchlock.acquire(False):raise HTTPException(409,'A batch is still running.')
    stop.clear()
    for k in keys:update(k,'Queued','Waiting for the local agent.')
    Thread(target=run_batch,args=(keys,data.submit,credentials,content,data.codex),daemon=True).start()
    return history()

@app.get('/api/history')
def tracker():return dict(apps=history(),running=batchlock.locked())
@app.post('/api/stop')
def cancel():
    stop.set()
    return True
@app.post('/api/mark/{key}/{state}')
def mark(key:str,state:str):
    if key in jobs and key not in apps and state=='Review':
        update(key,state,'Finish on the employer site and update this status manually.')
        return history()
    if key not in apps or state not in ['Applied','Failed','Interview','Rejected','Review'] or apps[key]['status'] in ['Queued','Submitting','Filling']:
        raise HTTPException(400,'Status unavailable')
    update(key,state,'Updated manually.')
    return history()

if __name__=='__main__':
    if not os.environ.get('JOBPILOT_TEST'):
        from threading import Timer
        Timer(1.6,webbrowser.open,args=[f'http://127.0.0.1:{PORT}']).start()
    uvicorn.run(app,host='127.0.0.1',port=PORT,access_log=False)
