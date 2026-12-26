"""Standalone fixtures only. No live job sites are contacted by these tests."""
import json
import unittest
import india
import sources

class BroadSearch(unittest.TestCase):
    def setUp(self):
        self.q=dict(role='Performance marketer',location='Chennai',years=2,salary=450000,currency='INR',unknown=False)
        self.job=dict(role='Digital Marketer',body='Experience managing PPC campaigns',location='Chennai',mode='',exp=[1,3],salary=['INR',400000,600000])

    def test_paid_search(self):
        for name in ['Performance Marketing Executive','Paid Social Manager','PPC Executive','Media Buyer','Google Ads Specialist','SEM Manager']:
            self.assertTrue(sources.match(dict(self.job,role=name,body=''),self.q),name)
        for text in ['PPC','pay-per-click','Paid search','Meta Ads','Google AdWords','Facebook advertising']:
            self.assertTrue(sources.match(dict(self.job,body=text),self.q),text)
        self.assertIn('PPC',sources.evidence(self.job,self.q['role'])[1])
        self.assertFalse(sources.match(dict(self.job,body='SEO and organic social media'),self.q))
        for title in ['Production Planner - PPC','Software Engineer','Copywriter','Talent Acquisition Executive']:
            self.assertFalse(sources.match(dict(self.job,role=title),self.q))

    def test_other_titles(self):
        for term,title,body in [('Data Analyst','BI Analyst',''),('Python Developer','Software Engineer','Python development'),
            ('SEO','Digital Marketing Executive','Experience with SEO'),('Accountant, PPC','Accounts Executive','')]:
            self.assertTrue(sources.match(dict(self.job,role=title,body=body),dict(self.q,role=term)),term)

    def test_filters(self):
        for key,value in [('location','Mumbai'),('exp',[3,6]),('salary',['INR',300000,400000]),('salary',[])]:
            self.assertFalse(sources.match(dict(self.job,**{key:value}),self.q))
        self.assertTrue(sources.match(dict(self.job,salary=[]),dict(self.q,unknown=True)))
        self.assertFalse(sources.match(dict(self.job,salary=['INR',300000]),dict(self.q,unknown=True)))

    def test_urls(self):
        for name in india.PORTALS:
            urls=india.searches(name,self.q)
            if name=='Indeed':
                self.assertTrue(any('q=digital+marketing&l=Chennai' in u for u in urls))
                continue
            if name=='Job Hai':
                self.assertIn('https://www.jobhai.com/digital-marketing-jobs-in-chennai-ccty',urls)
                continue
            self.assertTrue(any('digital-marketing-jobs-in-chennai' in u for u in urls))
            self.assertTrue(any('ppc-jobs-in-chennai' in u for u in urls))
            self.assertFalse(india.valid_url(name,'https://example.org/job/abc'))

    def test_public_postings(self):
        data=dict(publicUrl='https://cutshort.io/job/test',headline='Digital Marketing Manager',
            salaryRange=dict(currency='INR',min=150000000,max=600000),salaryRangeText='₹3.6L - ₹6L / yr',
            locations=['Chennai'],companyDetails={'name':'Sample'},expRange={'min':1,'max':3},
            sanitizedComment='<b>Run PPC campaigns</b>')
        job=india.listing('Cutshort',data)
        self.assertEqual(job['salary'],['INR',360000,600000])
        self.assertTrue(sources.match(job,self.q))
        self.assertEqual(job['apply'],'')
        apna=india.listing('Apna',dict(data=dict(jobTitle='Digital Marketer',jobPublicURL='/job/chennai/test',
            jobOrganisationDetails={'organisationName':'Sample'},jobCardAddress='Chennai',
            jobUITags=[{'tagLabel':'Min. 2 years'}],jobSalaryRangeDetails={'salaryMin':30000,'salaryMax':40000})))
        self.assertEqual(apna['salary'],['INR',360000,480000])
        self.assertFalse(sources.match(apna,self.q))
        india.enrich(apna,'<script type="application/ld+json">{"@type":"JobPosting","description":"Manage PPC campaigns"}</script>')
        self.assertTrue(sources.match(apna,self.q))
        row=dict(title='Paid Media Executive',companyName='Sample',detailUrl='/jobs/test',experienceLabel='1 to 3 Yrs',locations=['Chennai'])
        streamed=json.dumps([1,json.dumps({'jobs':[row]},separators=(',',':'))],separators=(',',':'))
        shine=india.parse('Shine','<script>self.__next_f.push('+streamed+')</script>')[0]
        self.assertEqual(shine['exp'],[1,3])
        self.assertTrue(sources.match(shine,dict(self.q,unknown=True)))
        self.assertEqual(india.annual('₹ 4,80,000'),['INR',480000])

    def test_india_portal_cards(self):
        import portal_jobs
        row=dict(jobkey='0123456789abcdee',title='Digital Marketing Executive',company='Company',
                 formattedLocation='Chennai',snippet='<li>PPC and paid media, 1-3 years of experience</li>',
                 salarySnippet=dict(currency='INR'),extractedSalary=dict(min=30000,max=41000,type='MONTHLY'))
        j=india.parse('Indeed',json.dumps(dict(results=[row])))[0]
        self.assertEqual(j['salary'],['INR',360000,492000])
        self.assertTrue(sources.match(j,self.q))
        html='<a class="title" href="https://www.naukri.com/job-listings-ppc-chennai-123456789012?ref=home">PPC Executive</a><a>Demo</a><span>1-3 Yrs</span><span>4-5 Lacs PA</span><span>Chennai</span>'
        n=india.parse('Naukri',html)[0]
        self.assertEqual(n['location'],'Chennai')
        self.assertEqual(n['company'],'Demo')
        self.assertTrue(sources.match(n,self.q))
        self.assertEqual(n['apply'],'')
        self.assertNotIn('?',n['url'])
        for url in ['https://www.linkedin.com.evil.com/jobs/view/1234567','javascript:alert(0)','https://www.naukri.com@evil.org/job-listings-abc-12345678','https://www.linkedin.com/jobs/redirect?url=example.com']:
            self.assertIsNone(portal_jobs.canonical(url))

    def test_emailed_jobs(self):
        from email.message import EmailMessage
        import portal_jobs
        html='<a href="https://www.linkedin.com/comm/jobs/view/9876543210?trk=email">Digital marketer</a><p>Example · Chennai</p><p>1–3 years experience in PPC, 4–6 LPA</p>'
        msg=EmailMessage()
        msg.set_content('Alert')
        msg.add_alternative(html+html,subtype='html')
        rows=portal_jobs.read_import(msg.as_bytes(),'my.eml')
        self.assertEqual(len(rows),1)
        self.assertTrue(sources.match(rows[0],self.q))
        self.assertEqual(rows[0]['url'],'https://www.linkedin.com/jobs/view/9876543210/')
        self.assertEqual(rows[0]['apply'],'')
        self.assertEqual(portal_jobs.read_import(b'<script>bad()</script>','test.html'),[])

if __name__=='__main__':unittest.main()
