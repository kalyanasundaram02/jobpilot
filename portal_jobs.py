"""Public results and local, user-provided job cards. Never follow links from imports."""
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
import hashlib
import json
import re
import time
from urllib.parse import parse_qs, urlsplit

import sources as src


def canonical(raw):
    """Return a listing URL with the tracking parameters removed."""
    if not raw or len(raw)>8192 or re.search(r'[\x00-\x20\\]',raw):
        return
    try:
        u=urlsplit(raw)
    except ValueError:
        return
    if u.scheme!='https':
        return
    host=u.netloc.lower()
    args=parse_qs(u.query)
    if host in ('www.linkedin.com','linkedin.com','in.linkedin.com'):
        m=re.fullmatch(r'/(?:comm/)?jobs/view/(?:[^/]+-)?(\d{5,16})/?',u.path)
        key=m[1] if m else args.get('currentJobId',[''])[0] if u.path.startswith('/jobs/') else ''
        if re.fullmatch(r'\d{5,16}',key):
            return 'LinkedIn','https://www.linkedin.com/jobs/view/'+key+'/'
    if host in ('www.naukri.com','naukri.com') and re.fullmatch(r'/job-listings-[\w%+.-]+-\d{6,20}/?',u.path):
        return 'Naukri','https://www.naukri.com'+u.path.rstrip('/')
    if host in ('in.indeed.com','www.indeed.com','indeed.com') and u.path in ('/viewjob','/rc/clk','/pagead/clk','/jobs','/m/viewjob'):
        key=(args.get('jk') or args.get('vjk') or [''])[0]
        if re.fullmatch('[a-zA-Z0-9]{8,32}',key):
            return 'Indeed','https://'+host+'/viewjob?jk='+key
    if host=='www.jobhai.com' and re.fullmatch(r'/[\w-]+-jid',u.path):
        return 'Job Hai','https://'+host+u.path


def posting(url,title,company,location,body,*,date=0,salary=None,exp=None,mode=''):
    dest=canonical(url)
    title=src.clean(title)[:180]
    if not dest or not title:
        return
    name,url=dest
    text=src.clean(body)[:6000]
    if exp is None:
        exp=src.experience(text)
        if not exp:
            m=re.search(r'(?i)\b(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})\+?\s*(?:years?|yrs?)\b',text)
            if m:exp=list(map(int,m.groups()))
    if salary is None:
        salary=src.money(re.sub(r'(?i)\blacs?\b','lakhs',text)) if re.search(r'(?i)\b(?:LPA|lakhs?|lacs?)\b',text) else []
    if not mode and re.search(r'(?i)\b(?:remote|work from home)\b',location):
        mode='Remote'
    return dict(id=hashlib.sha256(url.encode()).hexdigest()[:18],source=name,role=title,
        company=src.clean(company)[:160] or 'Undisclosed employer',location=src.clean(location)[:220],
        mode=mode,kind='',brand='',salary=salary,pay='',date=date,exp=exp,url=url,apply='',
        body=text,summary='snippet')


def indeed(page):
    for m in re.finditer(r'"results"\s*:\s*(?=\[)',page):
        try:rows=json.JSONDecoder().raw_decode(page,m.end())[0]
        except ValueError:continue
        for row in rows:
            if not isinstance(row,dict) or not row.get('jobkey') or row.get('expired'):continue
            money=row.get('extractedSalary') or {}
            snippet=row.get('salarySnippet') or {}
            pay=[]
            unit={'YEARLY':1,'MONTHLY':12}.get(money.get('type'))
            if snippet.get('currency')=='INR' and unit and money.get('max'):
                amounts=[round(n*unit) for n in (money.get('min'),money['max']) if isinstance(n,(int,float)) and n>0]
                if amounts:pay=['INR',*sorted(set(amounts))]
            body='\n'.join(filter(None,[row.get('snippet'),snippet.get('text')]))
            yield posting('https://in.indeed.com/viewjob?jk='+row['jobkey'],row.get('displayTitle') or row.get('title'),
                row.get('company'),row.get('formattedLocation') or '',body,
                salary=pay,date=src.timestamp(row.get('pubDate') or row.get('createDate')),
                mode='Remote' if row.get('remoteLocation') else '')


def jobhai(page):
    for m in re.finditer(r'<div jobid="([^"]+)"([^>]+)>(.{0,12000}?)(?=<div jobid=|id="apply-for-job"|$)',page,re.S):
        if 'is_expired&quot;:true' in m[2]:continue
        def field(key):
            match=re.search('id="'+key+r'"[^>]*>(.*?)</(?:div|h3|span)>',m[3],re.S)
            return src.clean(match[1]) if match else ''
        pay=field('job-salary')
        values=re.findall(r'\b\d{4,7}\b',pay.replace(',',''))
        salary=['INR',*sorted({int(n)*12 for n in values[:2]})] if 'month' in pay and '₹' in pay and values else []
        text='\n'.join([field('job-summary'),field('job-skills'),pay])
        date=re.search(r'Posted (\d+) (day|hour|minute)s? ago',m[3])
        stamp=int(time.time())-int(date[1])*{'day':86400,'hour':3600,'minute':60}[date[2]] if date else 0
        yield posting('https://www.jobhai.com'+m[1],field('job-title'),field('hiring-organization'),
                      field('job-locality'),text,salary=salary,date=stamp)


class Cards(HTMLParser):
    """Read clipboard HTML, saved result pages and HTML job alerts as inert text."""
    def __init__(self):
        super().__init__()
        self.lines=[]
        self.anchors=[]
        self.anchor=None
        self.hidden=None
        self.line=''
    def flush(self):
        line=' '.join(self.line.split())
        if line:self.lines.append(line[:600])
        self.line=''
    def handle_starttag(self,tag,attrs):
        if self.hidden:return
        if tag in ('style','script','svg','head','noscript'):
            self.hidden=tag
            return
        if tag in ('br','p','div','li','h2','h3','span','tr','td','a','strong'):self.flush()
        if tag=='a':
            raw=dict(attrs).get('href') or ''
            if raw.startswith('/job-listings-'):raw='https://www.naukri.com'+raw
            if raw.startswith(('/jobs/view/','/comm/jobs/view/')):raw='https://www.linkedin.com'+raw
            if raw.startswith(('/viewjob?','/rc/clk?')):raw='https://in.indeed.com'+raw
            dest=canonical(raw)
            if dest:self.anchor=(len(self.lines),dest)
    def handle_endtag(self,tag):
        if self.hidden:
            if tag==self.hidden:self.hidden=None
            return
        if tag in ('p','div','li','h2','h3','span','tr','td','a','strong'):self.flush()
        if tag=='a' and self.anchor:
            start,dest=self.anchor
            self.anchor=None
            if len(self.lines)>start and (not self.anchors or self.anchors[-1][2]!=dest):
                self.anchors.append((start,len(self.lines),dest))
    def handle_data(self,text):
        if not self.hidden and len(self.line)<600:self.line+=text

    def listings(self):
        self.flush()
        for i,(start,end,(name,url)) in enumerate(self.anchors):
            title=self.lines[start]
            if re.match(r'(?i)^(view job|apply|see more|save job|click here|view details|learn more)\b',title):continue
            title=re.sub(r'(?i)\s+with verification$','',title)
            next_start=self.anchors[i+1][0] if i+1<len(self.anchors) else len(self.lines)
            lines=[]
            for line in self.lines[start+1:min(next_start,start+22)]:
                if line.lower().startswith(('your job alert','this message was','this email was','this link','jobs you may','you received','unsubscribe','this email','you are receiving','view all jobs','manage alerts','©','see all jobs')):break
                if line.casefold()==title.casefold()+' with verification' or line in (title,'·','•',',','-') or re.match(r'(?i)^(?:[\d.]+|[\d,]+ reviews?|with verification|verified|new|job details|promoted|easy apply)$',line):continue
                if line not in lines:lines.append(line)
            if not lines:continue
            pair=re.split(r'\s+[·•]\s+',lines[0],1)
            company=pair[0]
            if len(pair)>1:location=pair[1]
            else:
                location=next((v for v in lines[1:7] if src.in_india(v) or v.lower()=='remote'),None)
                if not location:location=next((v for v in lines[1:5] if not re.search(r'(?i)\d|lpa|disclosed|salary|experience|rating',v)),'')
            text='\n'.join(lines[:14])
            yield posting(url,title,company,location,text)


def parse_cards(text):
    reader=Cards()
    reader.feed(text)
    reader.close()
    return reader.listings()


def read_import(raw,filename):
    if filename.lower().endswith('.eml'):
        mail=BytesParser(policy=policy.default).parsebytes(raw)
        part=mail.get_body(preferencelist=('html',))
        if part is None:return []
        text=part.get_content()
    else:text=raw.decode('utf-8',errors='replace')
    rows={}
    for job in parse_cards(text):
        if job:rows.setdefault(job['url'],job)
        if len(rows)>=150:break
    return list(rows.values())
