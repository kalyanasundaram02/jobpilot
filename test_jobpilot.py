"""Offline tests. All application traffic is intercepted before it leaves the browser."""
import os
import unittest
from unittest.mock import patch,Mock
import codex_bridge
from threading import Event
from playwright.sync_api import sync_playwright
from sources import match,experience,money
import agent

class Search(unittest.TestCase):
    def test_filters(self):
        j=dict(role='Senior Software Developer',location='Bangalore',mode='',exp=experience('3–5 years of software engineering experience'),salary=money('₹12–18 LPA'))
        q=dict(role='software engineer',location='Bengaluru, India',salary=1800000,currency='INR',years=4,unknown=False)
        self.assertEqual(j['salary'],['INR',1200000,1800000])
        self.assertEqual(j['exp'],[3,5])
        self.assertTrue(match(j,q))
        for key,v in [('years',6),('years',2),('salary',1900000),('currency','USD'),('location','Mumbai'),('role','data analyst')]:
            self.assertFalse(match(j,dict(q,**{key:v})))
        j.update(salary=[],exp=[])
        self.assertFalse(match(j,q))
        self.assertTrue(match(j,dict(q,unknown=True)))
    def test_confidence(self):
        self.assertEqual(agent.MODEL.predict('What is your notice period?')[0],None)
        self.assertEqual(agent.MODEL.predict('Your email address *')[0],'email')
        self.assertEqual(agent.MODEL.predict('Reference phone number')[0],None)
        self.assertFalse(agent.trusted('https://example.com','https://example.com'))
        self.assertEqual(money('$110k - $160k'),['USD',110000,160000])

class Codex(unittest.TestCase):
    def test_sensitive_and_invalid(self):
        for text in ['Describe your visa status', 'What makes you eligible?', 'Tell us your salary']:
            self.assertFalse(codex_bridge.suitable(text))
        self.assertTrue(codex_bridge.suitable('Describe a project you built'))
        with self.assertRaises(ValueError):
            codex_bridge.parse('{"answers":[{"id":11,"text":"Outside form"}]}',{0:'Why here?'})
        self.assertEqual(codex_bridge.parse('{"answers":[{"id":0,"text":"https://example.org"}]}',{0:'Why here?'}),{})
        with patch.dict(os.environ,{'OPENAI_API_KEY':'mock','CODEX_API_KEY':'mock'}):
            env=codex_bridge.environment()['env']
            self.assertNotIn('OPENAI_API_KEY',env)
            self.assertNotIn('CODEX_API_KEY',env)
    def test_no_api_key_signin(self):
        with patch('codex_bridge.binary',return_value='codex'),patch('codex_bridge.subprocess.run',
                return_value=Mock(returncode=0,stdout=b'Logged in using an API key')):
            self.assertFalse(codex_bridge.status()[0])

class Browser(unittest.TestCase):
    def test_mock_form(self):
        target='https://jobs.lever.co/example/fake/apply'
        profile=dict(first='Taylor',last='Example',email='example@example.org',file='original.pdf',answers='Notice period = 30 days')
        example=b'%PDF-1.4\nmock resume'
        form="""<!doctype html><form onsubmit="event.preventDefault();this.hidden=true;document.querySelector('h1').hidden=false">
        <label>Full name<input name="name" required></label>
        <input name="email" aria-label="Email" type="email" required>
        <input type="file" name="resume" id="resume" required>
        <textarea aria-label="Notice period" required></textarea>
        <button type="submit">Submit application</button>
        </form><h1 hidden>Thank you for applying</h1>"""
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True,executable_path=os.getenv('JOBPILOT_BROWSER'),channel='msedge' if os.name=='nt' and not os.getenv('JOBPILOT_BROWSER') else None)
            page=browser.new_page()
            page.route('**/*',lambda r:r.fulfill(content_type='text/html',body=form) if r.request.url==target else r.abort())
            for automatic,question,expected in [(False,False,'Review'),(True,True,'Review'),(True,False,'Applied')]:
                page.goto(target)
                if question:page.evaluate("document.querySelector('form').insertAdjacentHTML('afterbegin','<input required aria-label=\"Unknown question\">')")
                result,note=agent.fill(page,dict(apply=target),profile,example,automatic,Event(),lambda *_:None)
                self.assertEqual(result,expected,note)
                self.assertEqual(page.locator('[name=name]').input_value(),'Taylor Example')
                self.assertEqual(page.locator('textarea').input_value(),'30 days')
                self.assertEqual(page.locator('#resume').evaluate('e=>e.files[0].text()'),example.decode())
                self.assertEqual(page.locator('h1').is_visible(),expected=='Applied')
            profile['notes']='I built a calculator.'
            for enabled,fail in [(False,False),(True,False),(True,True)]:
                page.goto(target)
                page.evaluate("""document.querySelector('form').insertAdjacentHTML('afterbegin',
                    '<textarea id="essay" aria-label="Describe a project you built" required></textarea><input id="visa" aria-label="Describe your visa status">')""")
                response=({},'Model offline.') if fail else ({0:'I built a calculator.'},'')
                with patch('codex_bridge.draft',return_value=response) as ask:
                    state,note=agent.fill(page,dict(apply=target),profile,example,True,Event(),lambda *_:None,enabled)
                    if enabled:
                        self.assertEqual(ask.call_args.args[2],{0:'Describe a project you built'})
                        self.assertEqual(ask.call_args.args[1],profile['notes'])
                    else:ask.assert_not_called()
                self.assertEqual(page.locator('#essay').input_value(),'I built a calculator.' if enabled and not fail else '')
                self.assertEqual(page.locator('#visa').input_value(),'')
                self.assertEqual(state,'Review')
                self.assertFalse(page.locator('h1').is_visible())
            browser.close()
if __name__=='__main__':unittest.main()
