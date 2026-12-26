"""Local nearest-neighbour field classifier and visible Playwright worker."""
from collections import Counter
from math import log, sqrt
import mimetypes
import os
import re
import sys
import time
import codex_bridge

from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

FIELDS={
 'first':'first name|first|given name|legal first name|your first name|forename',
 'last':'last name|last|family name|surname|your last name|legal last name',
 'full':'name|full name|your full name|your name|first and last name|legal name',
 'email':'email|email address|e mail|your email address|personal email|contact email',
 'phone':'phone|phone number|mobile|mobile phone|mobile number|telephone|contact number|your phone number|cell phone',
 'city':'candidate location|city|current city|city of residence|location city|which city are you based in',
 'country':'country of residence|current country of residence|what country do you live in',
 'linkedin':'linkedin|linkedin profile|linkedin url|linkedin profile url|linkedin link|link to linkedin profile',
 'github':'github|github url|github profile|github link|github profile url',
 'portfolio':'portfolio|portfolio website|personal website|website|portfolio url',
 'employer':'current company|current employer|who is your current or previous employer|current organization',
 'title':'current job title|job title|current role|what is your current or previous job title',
 'years':'total years of experience|years of experience|total professional experience in years|years of professional experience',
 'resume':'resume|cv|resume cv|resume upload|attach resume|upload your resume|upload cv|curriculum vitae'
}

def label(s):
    return re.sub(r'[\s_/*:?.-]+',' ',s.lower().replace('(required)','')).strip()

def features(s):
    s=' '+s+' '
    return Counter([s[i:i+3] for i in range(len(s)-2)]+['@'+w for w in s.split()])

class FieldModel:
    """TF-IDF over words and character trigrams with a confidence margin."""
    def __init__(self,fields):
        self.exact={label(x):k for k,xs in fields.items() for x in xs.split('|')}
        counts=Counter(t for x in self.exact for t in features(x))
        self.idf={t:1+log(len(self.exact)/v) for t,v in counts.items()}
        self.train=[(k,self.vector(x)) for x,k in self.exact.items()]
    def vector(self,s):
        v={t:n*self.idf.get(t,4) for t,n in features(s).items()}
        length=sqrt(sum(n*n for n in v.values())) or 1
        return {t:n/length for t,n in v.items()}
    def predict(self,s):
        x=label(s)
        if x in self.exact:return self.exact[x],True
        if not x or len(x)>80 or re.search(r'\b(other|previous|reference|manager|preferred|secondary|emergency|referral|referrer|supervisor|relative|friend|middle|company|work|business|alternate|consent|agree|legal|years|salary|notice)\b',x):
            return None,False
        v=self.vector(x)
        scores=Counter()
        for k,row in self.train:
            scores[k]=max(scores[k],sum(n*v.get(t,0) for t,n in row.items()))
        (best,a),(_,b)=scores.most_common(2)
        return (best if a>.82 and a-b>.14 else None),False
MODEL=FieldModel(FIELDS)
INSPECT="""e=>({
  type:e.type, key:e.id||e.name, text:e.getAttribute('aria-label')||
    [...(e.labels||[])].map(l=>l.innerText).join(' ').trim()||e.placeholder||e.name||e.id,
  blank:!e.value,required:e.required||e.getAttribute('aria-required')==='true',
  combo:e.getAttribute('role')==='combobox',disabled:e.disabled||e.readOnly,
  hidden:e.getAttribute('aria-hidden')==='true'
})"""
def trusted(url,target):
    a,b=urlsplit(url),urlsplit(target)
    return (a.scheme=='https' and a.netloc==b.netloc and a.netloc in
            {'job-boards.greenhouse.io','jobs.lever.co','jobs.ashbyhq.com'}
            and a.path.rstrip('/')==b.path.rstrip('/') and a.query==b.query)

def fill(page,job,profile,content,auto,stop,notify,use_codex=False):
    url=job['apply']
    def check():
        if stop.is_set() or not trusted(page.url,url):raise RuntimeError('Review the open page.')
    check()
    values=dict(profile,full=profile['first']+' '+profile['last'])
    answers={label(k):v.strip() for line in profile.get('answers','').splitlines()
             if '=' in line for k,v in [line.split('=',1)] if k.strip() and v.strip()}
    fields=page.locator('input:not([type=hidden]),textarea,select')
    filled=set()
    review=[]
    pending=[]
    codex_note=''
    for el in fields.all():
        check()
        info=el.evaluate(INSPECT)
        typ=info['type']
        if info['hidden'] or info['disabled'] or (typ!='file' and not el.is_visible()):continue
        text=info['text'] or info['key'] or ''
        if typ=='file':text=info['key'] if label(info['key']) in MODEL.exact else text
        k,exact=MODEL.predict(text)
        value=answers.get(label(text)) or values.get(k)
        if typ in ('button','submit','reset'):continue
        if info['combo']:
            # Custom dropdowns are filled only when a single visible option matches.
            # Always ask for review when a city suggestion adds regional information.
            if not value and info['key']=='country' and profile.get('country'):
                value=profile['country']
            if not value and info['key']=='candidate-location' and profile.get('city'):
                value=profile['city']
            try:
                if not value or not info['blank']:raise ValueError()
                el.fill(value)
                opt=page.get_by_role('option',name=re.compile('^'+re.escape(value)+r'(?:[ ,(].*)?$',re.I))
                opt.first.wait_for(state='visible',timeout=2000)
                if opt.count()!=1:raise ValueError()
                if opt.inner_text().strip().lower()!=value.lower():review.append(text)
                opt.click()
                filled.add(text)
            except Exception:
                page.keyboard.press('Escape')
                review.append(text or typ)
            continue
        if typ in ('checkbox','radio','password','date'):
            review.append(text or typ)
            continue
        if not info['blank'] and typ!='file':
            if typ!='select-one' or info['required']:review.append(text or typ)
            continue
        try:
            check()
            if typ=='file' and k=='resume' and exact and k not in filled:
                el.set_input_files(dict(name=profile['file'],mimeType=mimetypes.guess_type(profile['file'])[0] or 'application/octet-stream',buffer=content))
            elif typ=='select-one' and value:
                el.select_option(label=value,timeout=1500)
            elif typ in ('text','textarea','email','tel','number','url') and value:
                el.fill(value,timeout=2000)
                if not exact and label(text) not in answers:review.append(text)
            elif use_codex and typ in ('text','textarea') and not k and codex_bridge.suitable(text):
                if len(pending)<10:pending.append((el,text))
                review.append(text)
                continue
            else:
                if info['required'] or not text or (not k and 'cover letter' not in label(text)):
                    review.append(text or typ)
                continue
            filled.add(k or text)
        except Exception:review.append(text or typ)
    if pending:
        check()
        notify('Filling','Codex is drafting answers for your review.')
        questions={i:text for i,(_,text) in enumerate(pending)}
        drafts,message=codex_bridge.draft(job,profile.get('notes',''),questions,stop)
        count=0
        for i,answer in drafts.items():
            check()
            el,original=pending[i]
            try:
                # The form may have changed or been edited while the model was working.
                now=el.evaluate(INSPECT,timeout=1500)
                if (now['text']!=original or not now['blank'] or now['combo'] or now['disabled']
                        or now['type'] not in ('text','textarea') or not el.is_visible()):continue
                maximum=el.evaluate('e=>e.maxLength')
                if maximum>=0 and len(answer)>maximum:continue
                check()
                el.fill(answer,timeout=2000)
                count+=1
                filled.add(original)
            except Exception:continue
        codex_note=(message or f'Codex drafted {count} of {len(pending)} answers. Read them before submitting.')+' '
    page.wait_for_timeout(600)
    check()
    complete=('full' in filled or {'first','last'}<=filled) and {'email','resume'}<=filled
    blockers=page.locator('input:invalid,textarea:invalid,select:invalid,[aria-invalid=true],iframe[src*="captcha" i],iframe[src*="challenge" i],[data-sitekey],input[type=checkbox]:visible,input[type=radio]:visible')
    submit=page.get_by_role('button',name=re.compile(r'^(submit application|submit my application|apply now)$',re.I))
    info=codex_note+f"{len(filled)} fields filled. "+("Resume attached. " if 'resume' in filled else "Check resume upload. ")
    confirmation=page.get_by_text(re.compile(r'thank you for applying|application (?:has been )?(?:successfully )?(?:received|submitted)|we.ve received your application|thank you for your application',re.I)).first
    if (not auto or review or confirmation.is_visible() or not complete or blockers.count() or submit.count()!=1
            or not submit.is_visible() or not submit.is_enabled()):
        reason='Check '+', '.join(review[:3])[:120]+'.' if review else 'Review the form and finish in the browser.'
        return 'Review',info+reason
    notify('Submitting','Waiting for employer confirmation.')
    check()
    submit.click(timeout=4000)
    try:
        confirmation.wait_for(state='visible',timeout=12000)
        return 'Applied','Confirmation seen on the employer page.'
    except Exception:return 'Review','Submission attempted. Check receipt before any retry.'

def run(jobs,profile,content,auto,stop,update,finished,use_codex=False):
    with sync_playwright() as pw:
        opts={'headless':False}
        if os.getenv('JOBPILOT_BROWSER'):opts['executable_path']=os.getenv('JOBPILOT_BROWSER')
        elif sys.platform=='win32':opts['channel']='msedge'
        browser=pw.chromium.launch(**opts)
        context=browser.new_context(accept_downloads=False)
        context.set_default_timeout(4500)
        for j in jobs:
            key=j['id']
            if stop.is_set():
                update(key,'Stopped','Stopped before opening this job.')
                continue
            if not j['apply']:
                update(key,'Review','Open the original listing and apply manually. This source only supports search.')
                continue
            try:
                while len(context.pages)>=6 and not stop.is_set():
                    update(key,'Queued','Close a reviewed tab to continue. Six tabs are open.')
                    time.sleep(2)
                    if browser.is_connected():context.cookies()
                if stop.is_set():
                    update(key,'Stopped','Stopped before opening this job.')
                    continue
                update(key,'Filling','Opening the application form.')
                page=context.new_page()
                page.goto(j['apply'],wait_until='domcontentloaded',timeout=30000)
                page.locator('input:not([type=hidden]):visible').first.wait_for(timeout=12000)
                page.wait_for_timeout(900)
                status,note=fill(page,j,profile,content,auto,stop,lambda s,n:update(key,s,n),use_codex)
                update(key,status,note)
                if status=='Applied':page.close()
            except Exception:
                update(key,'Review','Check the application page manually. No submission confirmed.')
        # Keep review windows interactive after releasing the batch lock.
        finished()
        hold(context)
def hold(context):
    while context.pages:
        try:context.pages[0].wait_for_timeout(1200)
        except Exception:
            if not context.browser.is_connected():break

