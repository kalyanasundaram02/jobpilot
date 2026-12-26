"""Read public search pages and selected public job descriptions from Indian portals."""
import hashlib
import json
import re
import time
from urllib.parse import urlsplit,urljoin,urlencode
import portal_jobs
from urllib.robotparser import RobotFileParser

import httpx
import sources as src

PORTALS={
    'Indeed':('in.indeed.com','jobs'),
    'Naukri':('www.naukri.com',''),
    'Job Hai':('www.jobhai.com',''),
    'Cutshort':('cutshort.io','jobs'),
    'Foundit':('www.foundit.in','search'),
    'Shine':('www.shine.com','job-search'),
    'Internshala':('internshala.com','jobs'),
    'Apna':('apna.co','jobs')
}
USER_AGENT='Jobpilot/1.1 (personal job reader)'

def slug(value):
    return re.sub('[^a-z0-9]+','-',value.lower()).strip('-')

def searches(name,q):
    host,root=PORTALS[name]
    city=slug(q['location'].split(',')[0])
    city={'india':'','bengaluru':'bangalore','gurugram':'gurgaon','remote':''}.get(city,city)
    if name=='Cutshort' and city=='bangalore':city='bangalore-bengaluru'
    
    groups=src.plan(q['role'])
    direct=[slug(g[0]) for g in groups]
    extras=[]
    for part,_,paid,aliases in groups:
        if paid:
            direct=['performance-marketing' if v=='performance-marketer' else v for v in direct]
            extras+=['performance-marketing','digital-marketing','ppc','paid-media']
        else:extras += list(map(slug,aliases))
    if name=='Cutshort' and 'performance-marketing' in direct:
        direct.remove('performance-marketing')
        extras=[v for v in extras if v!='performance-marketing']
    slugs=list(dict.fromkeys(v for v in direct+extras if v))[:5]
    if name=='Indeed':
        words=list(dict.fromkeys(['performance marketing' if g[0]=='performance marketer' else g[0] for g in groups]+[v.replace('-',' ') for v in extras]))[:5]
        return ['https://in.indeed.com/jobs?'+urlencode(dict(q=term,l=q['location'])) for term in words if term]
    if name=='Naukri':
        return [f'https://{host}/{term}-jobs'+('-in-'+city if city else '') for term in slugs]
    if name=='Job Hai':
        if not city:return []
        categories=['digital-marketing' if v in ('performance-marketing','paid-media','ppc','google-ads','seo') else v for v in slugs]
        return [f'https://{host}/{v}-jobs-in-{city}-ccty' for v in dict.fromkeys(categories)]
    return [f'https://{host}/{root}/{term}-jobs'+('-in-'+city if city else '')+('/' if name=='Internshala' else '') for term in slugs]

def extract(pattern,text):
    m=re.search(pattern,text,re.S|re.I)
    return src.clean(m[1]).strip() if m else ''

def public_rows(name,text):
    if name=='Cutshort':
        m=re.search(r'<script[^>]*__NEXT_DATA__[^>]*>(.+?)</script>',text,re.S)
        if not m:raise ValueError('layout')
        for a in json.loads(m[1])['props']['pageProps']['dehydratedState']['queries']:
            page=(a['state'].get('data') or {}).get('data') or {}
            if isinstance(page,dict) and 'jobs' in page.get('pageData',{}):return page['pageData']['jobs']
        raise ValueError('layout')
    if name=='Internshala':
        blocks=re.split(r'id="individual_internship_\d+"',text)[1:]
        if not blocks:raise ValueError('layout')
        return [block[:13000] for block in blocks]
    # Decode the public Next.js data stream as JSON only. Never execute page scripts.
    chunks=[]
    for m in re.finditer(r'<script[^>]*>self\.__next_f\.push\((\[1,.*?\])\)</script>',text,re.S):
        try:chunks.append(json.loads(m[1])[1])
        except (ValueError,IndexError):continue
    data=''.join(chunks)
    token={'Apna':'"jobsList":','Foundit':'"initialSearchData":{"data":','Shine':'"jobs":'}[name]
    for part in data.split(token)[1:]:
        try:
            rows=json.JSONDecoder().raw_decode(part.lstrip())[0]
            if isinstance(rows,list):return rows
        except ValueError:continue
    raise ValueError('layout')

def experience(label):
    if re.search(r'freshers?|any experience|no experience',label,re.I):return [0]
    if 'month' in label.lower():return []
    return [int(x) for x in re.findall(r'\b\d{1,2}\b',label)[:2]]

def rupees(low,high):
    if not high or high<=0:return []
    return ['INR',*sorted({int(n) for n in [low,high] if n and n>0})]

def annual(label):
    if 'month' in label.lower():return []
    if 'lac' in label.lower() or 'lakh' in label.lower() or 'lpa' in label.lower():
        return src.money(re.sub(r'(?i)lacs?', 'lakhs', label))
    numbers=[int(x) for x in re.findall(r'\b\d{5,8}\b',label.replace(',',''))]
    return rupees(numbers[0],numbers[-1]) if numbers else []

def listing(name,row):
    host=PORTALS[name][0]
    kind=mode=skills=body=pay=''
    sal=exp=[]
    date=0
    if name=='Cutshort':
        title,link=row['headline'],row['publicUrl']
        org=row['companyDetails']['name']
        loc=', '.join(row['locations'])
        exp=[row['expRange']['min'],row['expRange']['max']]
        sr=row.get('salaryRange') or {}
        pay=row.get('salaryRangeText') or ''
        if sr.get('currency')=='INR' and '₹' in pay:
            shown=[round(float(v)*100000) for v in re.findall(r'₹\s*(\d+(?:\.\d+)?)L\b',pay,re.I)]
            sal=rupees(shown[0],shown[-1]) if shown else rupees(sr.get('userMinVanity',sr.get('min')),sr.get('userMaxVanity',sr.get('max')))
        body=src.clean(row.get('sanitizedComment'))
        skills=', '.join(row.get('allSkills') or [])
        date=src.timestamp((row.get('jobFactSummary') or {}).get('postedDate'))
        kind=', '.join(t.replace('_',' ').capitalize() for t in row.get('roleTypes',[]))
        mode={'remote_not_okay':'Onsite','remote_only':'Remote','remote_okay':'Remote'}.get(row.get('remoteType'),'')
    elif name=='Foundit':
        if row.get('isJobActive') is False or row.get('isTestJob'):return
        title,link=row['title'],row['jdUrl']
        org='Undisclosed employer' if row.get('hideCompanyName') else row['companyName']
        loc=', '.join(dict.fromkeys(x['city'] for x in row['locations'] if x.get('city') not in ('$undefined',None,'')))
        exp=[x['years'] for x in (row.get('minimumExperience'),row.get('maximumExperience')) if isinstance(x,dict) and 'years' in x]
        if not row.get('jobSalaryConfidential') and not row.get('hideSalary'):
            lo,hi=row.get('minimumSalary') or {},row.get('maximumSalary') or {}
            if hi.get('currency')=='INR':sal=rupees(lo.get('absoluteValue'),hi.get('absoluteValue'))
        skills=', '.join(s['text'] for k in ('itSkills','skills') for s in row.get(k,[]) if isinstance(s,dict) and s.get('text'))
        date=src.timestamp(row.get('postedAt'))
        kind=', '.join(row.get('employmentTypes') or [])
    elif name=='Apna':
        row=row['data']
        title,link=row['jobTitle'],row['jobPublicURL']
        org=row['jobOrganisationDetails']['organisationName']
        loc=row['jobCardAddress']
        tags=[t['tagLabel'] for t in row['jobUITags']]
        exp=experience(' '.join(tags))
        mode='Remote' if 'Work from home' in tags else 'Onsite' if 'Work from Office' in tags else ''
        kind=next((t for t in tags if 'time' in t.lower()),'')
        sr=row.get('jobSalaryRangeDetails') or {}
        sal=rupees((sr.get('salaryMin') or 0)*12,(sr.get('salaryMax') or 0)*12)
        body=' · '.join(tags)
        if sal:body+='\nAnnual pay estimated from the monthly range on Apna. Verify fixed and incentive pay with the employer.'
    elif name=='Shine':
        title,link=row['title'],row['detailUrl']
        org,loc=row['companyName'],', '.join(row['locations'])
        exp=experience(row.get('experienceLabel') or '')
        sal=annual(row.get('salaryLabel') or '')
        skills=', '.join(row.get('skills') or [])
        date=src.timestamp(row.get('postedAt'))
    else:
        link=extract(r"""data-href=['"]([^'"]+)""",row)
        title=extract(r'<h2[^>]*>(.*?)</h2>',row)
        org=extract(r'<p class="company-name[^"]*">(.*?)</p>',row)
        loc=extract(r'<p class="[^"]*locations[^"]*">(.*?)</p>',row)
        exp=experience(extract('<!-- experience -->(.*?)<!-- /experience -->',row))
        sal=annual(extract('<!-- salary -->(.*?)<!-- /salary -->',row))
        body=extract(r'class="about_job".*?class="text">(.*?)</div>',row)
        skills=', '.join(re.findall(r"""class=['"]job_skill['"]>([^<]*)""",row))
        kind='Full-time' if 'Full time' in row else ''
        if 'work from home' in loc.lower():mode='Remote'
    url=urljoin('https://'+host+'/',link).split('?')[0]
    if not valid_url(name,url) or not title or not org:return
    if any(type(x) not in (int,float) for x in exp):exp=[]
    key=hashlib.sha256(url.encode()).hexdigest()[:18]
    return dict(id=key,company=src.clean(org),role=src.clean(title),location=src.clean(loc),source=name,
        mode=mode,kind=kind,brand='',salary=sal,pay=pay,date=date,exp=exp,url=url,apply='',
        body=(body+('\nSkills\n'+src.clean(skills) if skills else '')).strip(),
        summary='description' if body and name!='Apna' else 'skills')

def valid_url(name,url):
    if name in ('Indeed','Naukri','Job Hai'):
        return portal_jobs.canonical(url)==(name,url)
    parts=urlsplit(url)
    prefix='/jobs/' if name=='Shine' else '/job/'
    return (parts.scheme=='https' and parts.netloc==PORTALS[name][0] and parts.path.startswith(prefix)
            and '..' not in parts.path and '\\' not in url and '%' not in parts.netloc)

def parse(name,text):
    readers={'Indeed':portal_jobs.indeed,'Job Hai':portal_jobs.jobhai,'Naukri':portal_jobs.parse_cards}
    if name in readers:
        results=[j for j in readers[name](text) if j and j['source']==name]
        if not results:raise ValueError('no readable cards')
        return results
    rows=public_rows(name,text)
    results=[]
    for row in rows:
        try:
            j=listing(name,row)
            if j:results.append(j)
        except (KeyError,ValueError,IndexError,TypeError,AttributeError):continue
    if rows and not results:raise ValueError('unrecognized listings')
    return results

def enrich(j,html):
    if j['source']=='Internshala':
        body=extract(r'About the job</h2>\s*<div class="text-container">(.*?)</div>',html)
        if body:j.update(body=body+'\n'+j['body'],summary='description')
        return
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>',html,re.S):
        try:item=json.loads(m[1])
        except ValueError:continue
        if not isinstance(item,dict) or item.get('@type')!='JobPosting':continue
        expiry=src.timestamp(item.get('validThrough'))
        if expiry and expiry<time.time()-86400:j['expired']=True;return
        text=src.clean(item.get('description'))
        if text:
            j.update(body=text+'\n'+j['body'],summary='description')
            j['date']=src.timestamp(item.get('datePosted')) or j['date']
        break

def fetch(name,q):
    urls=searches(name,q)
    if not urls:return 'Needs a city',[],False
    jobs={}
    start=time.monotonic()
    count=0
    delay=0.8
    last=0
    errors=[]
    host=PORTALS[name][0]
    robots=RobotFileParser()
    with httpx.Client(headers={'User-Agent':USER_AGENT,'Accept-Encoding':'gzip, deflate'},timeout=8) as client:
        rules=client.get('https://'+host+'/robots.txt')
        if rules.status_code==200:robots.parse(rules.text.splitlines())
        elif rules.status_code==404:robots.parse([])
        else:rules.raise_for_status();raise ValueError('policy unavailable')
        delay=max(delay,robots.crawl_delay('Jobpilot') or 0)
        def request(url):
            nonlocal last
            if not robots.can_fetch('Jobpilot',url):return None
            pause=max(0,delay-(time.monotonic()-last))
            if time.monotonic()-start+pause>28:return None
            time.sleep(pause)
            last=time.monotonic()
            response=client.get(url)
            if response.is_redirect:
                dest=urljoin(url,response.headers.get('location',''))
                if (urlsplit(dest).netloc==host and urlsplit(dest).scheme=='https' and
                    urlsplit(dest).path.startswith('/'+PORTALS[name][1]+'/') and robots.can_fetch('Jobpilot',dest)):
                    time.sleep(delay)
                    last=time.monotonic()
                    return client.get(dest)
            return response
        blocked=False
        for url in urls:
            try:
                response=request(url)
                if response is None:errors.append('skipped');continue
                if response.status_code in (403,429,401):
                    blocked=True;errors.append('HTTP '+str(response.status_code));break
                response.raise_for_status()
                for j in parse(name,response.text):jobs.setdefault(j['url'],j)
                count+=1
            except ValueError as e:
                if str(e)=='no readable cards':
                    errors.append('No readable listings')
                    if name=='Naukri':break
                else:errors.append('unavailable')
            except (httpx.HTTPError,KeyError,AttributeError,TypeError) as e:
                errors.append('HTTP '+str(e.response.status_code) if isinstance(e,httpx.HTTPStatusError) else 'unavailable')
        # Prefer reading descriptions that can turn a near miss into a match.
        candidates=[]
        for j in jobs.values():
            if blocked or name in ('Cutshort','Indeed','Job Hai','Naukri') or src.filter_reason(j,q)=='location':continue
            score,_=src.evidence(j,q['role'])
            related=src.RELATED.search(j['role']) and any(g[2] for g in src.plan(q['role']))
            if related or score or (not score and any(src.terms(j['role']) & group[1] for group in src.plan(q['role']))):
                priority=0 if not score and re.search('digital|growth|paid',j['role'],re.I) else 1 if not score else 2
                candidates.append((priority+int(bool(src.filter_reason(j,q)))*3,j))
        for _,j in sorted(candidates,key=lambda x:x[0])[:7]:
            try:
                response=request(j['url'])
                if response is None:break
                if response.status_code in (403,429,401):break
                if response.status_code in (404,410):j['expired']=True
                elif response.is_success:enrich(j,response.text)
            except (httpx.HTTPError,ValueError,TypeError,AttributeError):continue
    status=f'{count}/{len(urls)} searches'
    if errors:status+=' · '+errors[0]
    if not count and name in ('Naukri','Indeed'):status+=' · Try import'
    return status,[j for j in jobs.values() if not j.get('expired')],count>0
