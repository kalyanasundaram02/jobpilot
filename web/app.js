'use strict'
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)]
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const icon=name=>`<svg aria-hidden="true"><use href="/web/icons.svg#${name}"></use></svg>`
$$('[data-icon]').forEach(el=>el.outerHTML=icon(el.dataset.icon))
let S,Q,page='find',selected='',order='Recommended',picking=false,chosen=new Set(),filters={},shown=[],limit=40,pending=[],timer,poll,searching=false
const D=$('#dialog'),desc={},mobile=()=>matchMedia('(max-width:850px)').matches
async function api(path,data){
 const r=await fetch('/api/'+path,{headers:{'x-jobpilot':'local',...(data instanceof FormData?{}:{'content-type':'application/json'})},method:data===undefined?'GET':'POST',body:data instanceof FormData?data:JSON.stringify(data)})
 const json=await r.json()
 if(!r.ok)throw Error(typeof json.detail==='string'?json.detail:json.detail?.map?.(x=>x.loc.at(-1)+' — '+x.msg).join(' · ')||'Request failed. Try again.')
 return json
}
function toast(msg){clearTimeout(timer);$('#toast').hidden=false;$('#toast').textContent=msg;timer=setTimeout(()=>$('#toast').hidden=true,4200)}
function date(s){if(!s)return 'Date unavailable';const d=Math.floor((Date.now()/1000-s)/86400);return d<=0?'Today':d===1?'Yesterday':d<31?d+' days ago':new Date(s*1000).toLocaleDateString('en-GB',{day:'numeric',month:'short',year:'numeric'})}
function salary(s){
 if(!s?.length)return ''
 const [currency,...values]=s
 return currency==='INR'?'₹'+values.map(n=>+(n/100000).toFixed(2)).join('–')+' LPA':values.map(n=>new Intl.NumberFormat('en-US',{style:'currency',currency,maximumFractionDigits:0}).format(n)).join(' – ')
}
function labelQuery(){
 $('#expLabel').textContent=Q.years==null?'Experience':Q.years+' yrs'
 $('#payLabel').textContent=Q.salary?salary([Q.currency,Q.salary])+'+':'Salary'
}
function avatar(){
 $('#avatar').innerHTML=S.profile.first?esc((S.profile.first[0]+S.profile.last[0]).toUpperCase()):icon('user-round')
}
function begin(){
 Q={...S.last.query}
 $('#role').value=Q.role;$('#location').value=Q.location
 labelQuery();avatar();render()
 if(S.running)watch()
}
function jobs(){
 let rows=page==='saved'?[...S.saved].reverse():page==='apps'?Object.values(S.apps).sort((a,b)=>b.stamp-a.stamp).map(a=>a.job):S.last.jobs
 return rows
}
const oldListing=j=>j.date>0&&Date.now()/1000-j.date>86400*180
function recommended(rows){
 // Rotate employers for variety, preserving feed priority within each round.
 const grouped=new Map()
 for(const j of rows){
  if(!grouped.has(j.company))grouped.set(j.company,[])
  grouped.get(j.company).push(j)
 }
 const out=[]
 for(let n=0;out.length<rows.length;n++)for(const items of grouped.values())if(n<items.length)out.push(items[n])
 if(!rows.some(j=>j.score))return out
 return out.sort((a,b)=>Number(oldListing(a))-Number(oldListing(b))||(b.score||0)-(a.score||0)||b.date-a.date)
}
function filterJobs(){
 let rows=jobs().filter(j=>(!filters.source||j.source===filters.source)&&(!filters.remote||j.mode==='Remote')&&(!filters.auto||j.apply)&&(!filters.since||j.date>=Date.now()/1000-86400*filters.since)&&(!filters.company||j.company.toLowerCase().includes(filters.company.toLowerCase()))&&(!filters.status||S.apps[j.id]?.status===filters.status))
 if(order==='Newest')rows.sort((a,b)=>b.date-a.date)
 if(order==='Company')rows.sort((a,b)=>a.company.localeCompare(b.company))
 if(order==='Recommended')rows=recommended(rows)
 return rows
}
const isSaved=j=>S.saved.some(i=>i.id===j.id)
const eligible=j=>!S.apps[j.id]||['Failed','Stopped'].includes(S.apps[j.id].status)
function logo(j,big=false){
 let b=j.brand==='grafanalabs'?'grafana':j.brand
 return `<div class="brand ${big?'big':''} ${esc(b)}">${S.brands.includes(b)?'<img alt="" src="/web/icons/'+b+'.svg">':esc(j.company.slice(0,2).toUpperCase())}</div>`
}
function heading(j,big=false){
 let saved=isSaved(j)
 return `<div class="row">${picking&&!big&&eligible(j)?'<input aria-label="Select job" type="checkbox" data-pick="'+j.id+'" '+(chosen.has(j.id)?'checked':'')+'>':''}
 ${logo(j,big)}<div class="grow"><h${big?2:3}>${esc(j.role)}</h${big?2:3}><div class="company">${esc(j.company)}<span>·</span>${esc(j.location||'Location not listed')}</div></div>
 <button class="bookmark iconbtn ${saved?'on':''}" data-save="${j.id}" aria-pressed="${saved}" aria-label="${saved?'Unsave':'Save'} ${esc(j.role)}">${icon('bookmark')}</button></div>`
}
function chips(j,big=false){
 let exp=j.exp.length?j.exp.join('–')+(j.exp.length===1?'+':'')+' yrs':''
 return '<div class="chips">'+[['briefcase',exp],['wallet',salary(j.salary)||j.pay||'Not disclosed'],['building-2',j.mode],['clock-3',j.kind],['calendar-days',big?date(j.date):'']].filter(([i,t])=>t).map(([i,t])=>'<span class="chip">'+icon(i)+esc(t)+'</span>').join('')+'</div>'
}
function status(a){return '<span class="tracked '+(['Applied','Interview'].includes(a.status)?'done':'')+'">'+esc(a.status)+'</span>'}
function why(j){
 return j.why&&page==='find'?'<div class="why">'+icon('circle-check')+esc(j.why)+'</div>':''
}
function card(j){
 const a=S.apps[j.id]
 return `<div class="card ${selected===j.id?'selected':''}" tabindex="0" data-job="${j.id}">${heading(j)}${chips(j)}${why(j)}
 <div class="meta">${page==='apps'?status(a):'<span class="source">'+esc(j.source)+(j.imported?' · Imported':'')+'</span>'}
 <span class="auto"></span>${page!=='apps'&&a?status(a):''}${icon('clock-3')}${date(page==='apps'?a.stamp:j.date)}</div></div>`
}
function render(){
 shown=filterJobs()
 if(!shown.some(j=>j.id===selected))selected=shown[0]?.id
 if(!selected)document.body.classList.remove('focused')
 $('#hero').hidden=page!=='find'
 portalBar()
 $$('nav button').forEach(b=>b.classList.toggle('active',b.dataset.nav===page))
 const title={find:'Job matches',saved:'Saved jobs',apps:'Applications'}[page]
 document.title=title+' · Jobpilot'
 let active=Object.values(filters).filter(Boolean).length
 $('#toolbar').innerHTML=`<h2>${title}</h2><span class="count">${shown.length}</span>
 ${page==='find'?'<button class="subtle" data-action="settings">'+icon('layers-3')+(S.last.sample?'Starter results':S.last.report.filter(r=>r[4]).length+' sources')+'</button>':''}
 <span class="push"></span>
 ${page==='apps'?(S.running?'<button class="danger small" data-action="stop">Stop batch</button>':''):'<button class="outline small" data-action="pick">'+icon('square-check-big')+(picking?'Cancel':'Select jobs')+'</button>'}
 <button class="outline small" data-action="filters">${icon('sliders-horizontal')}Filters${active?' ('+active+')':''}</button>
 <label class="sort outline small">${icon('arrow-down-up')}${order}${icon('chevron-down')}<select aria-label="Sort jobs" id="sort">${options(page==='apps'?['Recent activity','Newest','Company']:['Recommended','Newest','Company'],order)}</select></label>`
 $('#sort').onchange=e=>{order=e.target.value;selected='';render()}
 const insights=$('#insights'),x=S.last
 insights.hidden=page!=='find'||!x.expanded
 if(!insights.hidden){
  const terms=x.expanded.slice(1),lost=x.rejected?.unknown||0
  const portals=x.report.filter(r=>x.portals.includes(r[0])&&r[4]).length
  const label=terms.length?'Also matching '+terms.slice(0,4).join(', ')+(terms.length>4?' +'+(terms.length-4):''):'Matching titles and descriptions'
  insights.innerHTML='<div class="explain">'+icon('search')+'<span>'+esc(label)+'</span>'+(x.portals.length?'<b>'+portals+' of '+x.portals.length+' Indian portals</b>':'')+'<button class="subtle" data-action="settings">Search report '+icon('chevron-right')+'</button></div>'+
   (x.localCount||x.unreadable?'<div class="explain"><span>'+x.localCount+' imported listings checked'+(x.unreadable?' · '+x.unreadable+' unreadable alert files':'')+'</span></div>':'')+
   (lost?'<div class="explain missing"><span>'+lost+' related jobs excluded for missing pay or experience.</span><button class="subtle" data-action="relax">Include and search again</button></div>':'')
 }
 renderBatch()
 if(!shown.length){
 const msg=active?['No jobs match these filters','Try removing a filter.','Clear filters','reset']:page==='saved'?['No saved jobs yet','Use the bookmark on any job to save it here.','Discover jobs','discover']:page==='apps'?['No applications yet','Jobs you send to your local agent will appear here.','Discover jobs','discover']:['No matching jobs','Try a broader location or include missing salary and experience details.','Search more portals','portals']
 $('#list').innerHTML=`<div class="blank empty">${icon('inbox')}<h2>${msg[0]}</h2><p class="muted">${msg[1]}</p><button class="primary" data-action="${msg[3]}">${msg[2]}</button></div>`
 $('#detail').hidden=true;return
 }
 $('#list').innerHTML=shown.slice(0,limit).map(card).join('')+(limit<shown.length?'<button class="outline" data-action="more">Show more jobs</button>':'')+(page==='find'?'<button class="subtle" data-action="portals">Search more job portals '+icon('external-link')+'</button>':'')
 $('#detail').hidden=false
 detail()
}
function renderBatch(){
 $('#batch').hidden=!picking
 const all=shown.filter(eligible)
 $('#batch').innerHTML=`<label class="check"><input type="checkbox" id="all" ${all.length&&chosen.size===all.length?'checked':''}>Select all (${all.length})</label><span class="muted">${chosen.size} selected</span>
 <button class="primary push small" data-action="bulk" ${chosen.size?'':'disabled'}>${icon('sparkles')}Fill &amp; apply</button>`
 $('#all').onchange=e=>{chosen=new Set(e.target.checked?all.map(j=>j.id):[]);render()}
}
function prose(text){
 let out='',list=false
 for(const line of text.split('\n').filter(Boolean)){
 let bullet=/^[•●–-] /.test(line)
 if(list&&!bullet)out+='</ul>'
 if(!list&&bullet)out+='<ul>'
 list=bullet
 const tag=bullet?'li':line.length<62&&!/[.!]$/.test(line)?'h4':'p'
 out+='<'+tag+'>'+esc(bullet?line.slice(2):line)+'</'+tag+'>'
 }
 return out+(list?'</ul>':'')
}
async function detail(){
 const j=shown.find(j=>j.id===selected)
 if(!j)return
 const a=S.apps[j.id],d=$('#detail')
 let y=d.dataset.id===j.id?d.scrollTop:0
 d.dataset.id=j.id
 d.innerHTML=`<button class="mobile" data-action="back">${icon('arrow-left')}Back to jobs</button>${heading(j,true)}${chips(j,true)}
 <div class="actions">
 ${eligible(j)&&j.apply?'<button class="primary" data-action="apply">'+icon('sparkles')+'Fill &amp; apply</button>':!a&&!j.apply?'<button class="primary" data-action="track">Track manually</button>':!eligible(j)&&page!=='apps'?'<button class="primary" data-nav="apps">View applications</button>':''}
 <a class="outline" href="${esc(j.url)}" rel="noopener noreferrer" target="_blank">View original ${icon('external-link')}</a></div>
 ${!j.apply?'<p class="note">Apply manually through the original listing.</p>':''}
 ${a?'<div class="note">'+status(a)+' &nbsp; '+esc(a.note)+(page==='apps'&&!['Queued','Filling','Submitting'].includes(a.status)?'<select class="input" aria-label="Update status" id="mark">'+options(['Update status','Applied','Interview','Rejected','Review','Failed'], 'Update status')+'</select>':'')+'</div>':''}
 ${why(j)}
 ${j.score&&oldListing(j)?'<div class="note old">Posted over six months ago. Check the original listing to confirm this job is still open.</div>':''}
 <div class="section-title"><h3>${['skills','snippet'].includes(j.summary)?'Listing summary':'Job description'}</h3><a class="push subtle" href="${esc(j.url)}" target="_blank" rel="noopener noreferrer">${esc(j.source)}${icon('arrow-up-right')}</a></div><div class="copy"></div>`
 if($('#mark'))$('#mark').onchange=async e=>{if(e.target.selectedIndex){S.apps=await api('mark/'+j.id+'/'+e.target.value,{});render()}}
 const text=desc[j.id]??=(await api('jobs/'+j.id)).body
 if(selected!==j.id)return
 $('.copy').innerHTML=prose(text||'See original listing for the job description.')
 if(page==='find'&&j.score===2&&j.why){
  const needle=j.why.split(' · ')[1].toLowerCase()
  const walk=document.createTreeWalker($('.copy'),NodeFilter.SHOW_TEXT)
  while(walk.nextNode()){
   const node=walk.currentNode,i=node.data.toLowerCase().indexOf(needle)
   if(i<0)continue
   const hit=node.splitText(i);hit.splitText(needle.length)
   const mark=document.createElement('mark');hit.replaceWith(mark);mark.appendChild(hit);break
  }
 }
 d.scrollTop=y
}
function go(p){
 page=p;order=p==='apps'?'Recent activity':'Recommended'
 limit=40;filters={};chosen.clear();picking=false;selected=''
 document.body.classList.remove('focused');render();window.scrollTo(0,0)
}
$('#search').onsubmit=async e=>{
 e.preventDefault()
 if(searching)return
 Q.role=$('#role').value.trim();Q.location=$('#location').value.trim()
 if(!Q.role)return toast('Enter a role to search.')
 searching=true
 const b=$('#find');b.disabled=true;b.textContent='Searching…'
 const interval=setInterval(async()=>{try{const r=await api('progress');if(r.running)b.textContent=r.done+' / '+r.total}catch{}},900)
 try{
  S.last=await api('search',Q)
  for(const id of Object.keys(desc))delete desc[id]
  go('find')
  const n=S.last.report.filter(r=>r[4]).length
  toast(S.last.jobs.length+' matches from '+n+' of '+S.last.report.length+' sources')
 }catch(err){toast(err.message)}
 finally{clearInterval(interval);b.disabled=false;b.textContent='Search jobs';searching=false}
}
function options(arr,value){return arr.map(t=>'<option '+(t===value?'selected':'')+'>'+esc(t)+'</option>').join('')}
function modal(title,body,save,handler){
 D.innerHTML=`<div class="modal-head"><h2>${title}</h2><button class="iconbtn" data-action="close" aria-label="Close">${icon('x')}</button></div><form id="edit">${body}<div id="error" role="alert"></div>${save?'<div class="actions"><button type="button" class="outline" data-action="close">Cancel</button><button class="primary" type="submit">'+save+'</button></div>':''}</form>`
 if(!D.open)D.showModal()
 D.scrollTop=0
 $('#edit').onsubmit=async e=>{
 e.preventDefault()
 if(!handler)return
 const submit=e.target.querySelector('[type=submit]')
 submit.disabled=true
 try{await handler(Object.fromEntries(new FormData(e.target)))}
 catch(e){$('#error').textContent=e.message;$('#error').className='note'}finally{submit.disabled=false}
 }
}
function field(k,name,value='',attrs=''){return `<label class="field">${name}<input name="${k}" ${attrs} value="${esc(value)}"></label>`}
const check=(name,text,on)=>`<label class="check note"><input type="checkbox" name="${name}" ${on?'checked':''}>${text}</label>`
function criteria(k){
 const years=k==='years'
 modal(years?'Experience':'Minimum annual salary',(years?field('years','Your experience in years',Q.years,'type="number" min="0" step="0.5" max="70" placeholder="Any experience"')+'<p>We check whether your experience fits the years stated in the posting.</p>':
 '<div class="grid"><label class="field">Currency<select name="currency">'+options(['INR','USD','EUR','GBP'],Q.currency)+'</select></label>'+field('salary','Amount',Q.salary?Q.salary/(Q.currency==='INR'?100000:1):'','type="number" step="0.01" min="0" placeholder="Any salary"')+'</div><p>For ₹4.5 LPA enter 4.5 or 450000. INR amounts from 10,000 are treated as annual rupees. Use full yearly amounts for other currencies. The top of the posted range must meet your minimum.</p>')+
 check('unknown','Include jobs with missing experience or pay when filtering',Q.unknown)+'<button type="button" class="subtle" data-action="clear-'+k+'">Clear this criterion</button>','Set preference',v=>{
 Q.unknown=!!v.unknown
 if(years)Q.years=v.years===''?null:+v.years
 else{Q.currency=v.currency;Q.salary=v.salary?Math.round(+v.salary*(v.currency==='INR'&&+v.salary<10000?100000:1)):null}
 D.close();labelQuery()
 })
}
function filtersDialog(){
 const list=[...new Set(jobs().map(j=>j.source))]
 modal('Filter results',field('company','Company',filters.company,'placeholder="Company name"')+
 '<label class="field">Source<select name="source"><option value="">All sources</option>'+options(list,filters.source)+'</select></label>'+
 '<label class="field">Posted within<select name="since"><option value="">Any time</option>'+[1,3,7,14,30].map(d=>'<option value="'+d+'" '+(filters.since==d?'selected':'')+'>'+d+' days</option>').join('')+'</select></label>'+
 (page==='apps'?'<label class="field">Application status<select name="status"><option value="">All statuses</option>'+options([...new Set(Object.values(S.apps).map(a=>a.status))],filters.status)+'</select></label>':'')+
 check('remote','Remote jobs only',filters.remote)+check('auto','Local autofill supported',filters.auto)+'<button class="subtle" type="button" data-action="reset">Reset filters</button>','Apply filters',v=>{filters=v;chosen.clear();selected='';D.close();render()})
}
function profile(){
 const p=S.profile
 const f=(k,t,attrs='')=>field(k,t,p[k],attrs)
 modal('Profile & resume','<p>Saved on this computer. Your original resume is attached without changes.</p>'+
 '<div class="grid">'+f('first','First name *','required')+f('last','Last name *','required')+f('email','Email *','required type="email"')+f('phone','Phone *','required type="tel"')+f('city','City')+f('country','Country')+f('employer','Current employer')+f('title','Current title')+f('years','Experience in years','type="number" min="0" step="0.5"')+f('linkedin','LinkedIn URL','type="url"')+f('github','GitHub URL','type="url"')+f('portfolio','Portfolio URL','type="url"')+'</div>'+
 '<label class="field">Resume · PDF or DOCX, up to 10 MB '+(p.file?'<div class="note">'+icon('file-text')+' '+esc(p.file)+'</div>':'')+'<input name="resume" type="file" accept=".pdf,.docx" '+(pending.length&&!p.file?'required':'')+'></label>'+
 '<label class="field">Career notes for Codex (optional)<textarea name="notes" rows="4" maxlength="5000" placeholder="Skills, projects, results and what you want in your next role">'+esc(p.notes)+'</textarea></label><p class="muted">Codex uses only these notes for your background. Keep contact details and sensitive information out. Sharing is off until you enable it for a batch.</p>'+
 '<label class="field">Saved answers (optional)<textarea rows="3" name="answers" placeholder="What is your notice period? = 30 days">'+esc(p.answers)+'</textarea></label><p class="muted">Use one exact question = answer per line. Only include answers you want shared with every selected employer.</p>',
 pending.length?'Save & continue':'Save profile',async v=>{
 const form=new FormData();if(v.resume?.size)form.append('resume',v.resume);delete v.resume
 form.append('fields',JSON.stringify(v));S.profile=await api('profile',form);avatar()
 if(pending.length)confirmBatch();else{D.close();toast('Profile saved locally')}
 })
}
function confirmBatch(){
 if(!S.profile.file)return profile()
 const targets=shown.filter(j=>pending.includes(j.id)),n=targets.filter(j=>j.apply).length
 modal('Fill & apply','<p>Your agent will open supported forms in a separate browser window, fill your saved details and upload <b>'+esc(S.profile.file)+'</b>. The employer may receive this data immediately.</p>'+
 '<details open><summary>'+n+' supported · '+(pending.length-n)+' manual</summary><div class="targets">'+targets.map(j=>'<div class="history">'+esc(j.company)+' · '+esc(j.role)+(j.apply?'':' (manual)')+'</div>').join('')+'</div></details>'+
 '<p class="muted">Close each tab after review. The agent waits when six tabs are open. Unresolved questions and verification steps need your attention.</p>'+
 (n?check('codex','Use Codex for open-ended questions',false)+
 '<div id="sharing" hidden><p class="muted">This sends career notes, job details and relevant questions to OpenAI. Each form can use one Codex request from your ChatGPT plan. Forms with drafts always pause for review.</p>'+
 (S.profile.notes?'<details><summary>Preview career notes</summary><p class="note">'+esc(S.profile.notes)+'</p></details>':'<button type="button" class="outline" data-action="editprofile">Add career notes</button>')+'</div>':'')+
 check('submit','Also submit completed forms automatically for these jobs. Leave unchecked to review every form first.',false)+
 '<button class="subtle" type="button" data-action="editprofile">Review profile and resume</button>','Start filling',async v=>{
 S.apps=await api('apply',{keys:pending,submit:!!v.submit,codex:!!v.codex});S.running=true;pending=[];D.close();go('apps');watch()
 })
 if(n)$('input[name=codex]').onchange=e=>$('#sharing').hidden=!e.target.checked
 $('input[name=submit]').onchange=e=>$('#edit button[type=submit]').textContent=e.target.checked?'Fill & submit':'Start filling'
}
function watch(){
 clearInterval(poll)
 poll=setInterval(async()=>{
 try{
 const r=await api('history'),changed=JSON.stringify(S.apps)!==JSON.stringify(r.apps)||S.running!==r.running
 S.apps=r.apps;S.running=r.running
 if(changed&&page==='apps'&&document.activeElement?.id!=='mark')render()
 if(!S.running){clearInterval(poll);toast('Batch finished. Check Applications for results.')}
 }catch{clearInterval(poll);toast('Connection lost. Reopen Jobpilot to see progress.')}
 },1500)
}
function settings(){
 const r=S.last.report
 const x=S.last,f=x.rejected
 modal('Search report',(f?'<p>'+r.reduce((sum,row)=>sum+row[3],0)+' listings checked · '+x.jobs.length+' matches</p><div class="note"><b>Keywords and related titles</b><br>'+esc(x.expanded.join(' · '))+'</div><p class="muted">Excluded by location '+f.location+' · Other roles '+f.role+' · Experience '+f.experience+' · Pay '+f.salary+' · Missing details '+f.unknown+' · Duplicate links '+f.duplicate+'</p>':'')+
 '<p>'+S.boardCount+' feeds, plus custom boards and up to eight Indian portals. Indeed India, Naukri and Job Hai use public listing summaries when available. LinkedIn uses local imports only. Imported jobs are counted separately from live sources.</p>'+
 '<button type="button" class="outline" data-action="portals">'+icon('external-link')+'Search other portals</button> <button type="button" class="subtle" data-action="imports">Import jobs</button>'+
 '<label class="field">Additional employer boards<textarea name="boards" rows="3" placeholder="gh:company&#10;ash:company&#10;lever:company">'+esc(S.boards.join('\n'))+'</textarea></label><p class="muted">Enter one board per line. Use gh, ash or lever followed by a colon and the company slug in its Greenhouse, Ashby or Lever URL.</p>'+
 '<h3>'+(S.last.sample?'Starter results':'Last search')+'</h3><p class="muted">'+new Date(S.last.stamp*1000).toLocaleString()+(S.last.sample?' · Cached public listings from an example search. Search again to verify availability.':' · Matches before cross-site deduplication / jobs checked')+'</p>'+
 r.map(([name,state,hits,count,time])=>'<div class="history" title="'+(time?new Date(time*1000).toLocaleString():'')+'"><span>'+esc(name)+'</span><span>'+esc(state)+' &nbsp; '+hits+' / '+count+'</span></div>').join(''),'Save sources',async v=>{
 S.boards=await api('boards',v.boards.split('\n'));D.close();toast('Sources saved. Run a search to include them.')
 })
}
function portalTerms(){
 const raw=$('#role').value.trim(),parts=raw.split(/[,;|]/).map(x=>x.trim()).filter(Boolean)
 const terms=parts.map(x=>x.replace(/performance marketer\b/i,'Performance marketing'))
 if(S.last.query.role.toLowerCase()===raw.toLowerCase())terms.push(...(S.last.expanded||[]))
 if(parts.some(x=>/performance market|ppc|paid (media|search)/i.test(x)))terms.push('PPC','Paid media','Google Ads','Digital marketing')
 return [...new Map(terms.map(x=>[x.toLowerCase(),x])).values()]
}
function directLinks(term){
 const city=$('#location').value.trim(),r=encodeURIComponent(term),l=encodeURIComponent(city)
 const slug=v=>v.toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'')
 const citySlug=slug(city.split(',')[0])
 return {
  'Indeed India':'https://in.indeed.com/jobs?q='+r+'&l='+l,
  Naukri:'https://www.naukri.com/'+slug(term)+'-jobs'+(citySlug?'-in-'+citySlug:''),
  LinkedIn:'https://www.linkedin.com/jobs/search/?keywords='+r+'&location='+l,
  'Google Jobs':'https://www.google.com/search?q='+r+'%20jobs%20'+l+'&udm=8'
 }
}
const portalAnchor=([name,url])=>'<a class="outline small" target="_blank" rel="noopener noreferrer" href="'+esc(url)+'">'+esc(name)+icon('external-link')+'</a>'
function portalBar(){
 const bar=$('#portals')
 bar.hidden=page!=='find'
 if(bar.hidden)return
 const term=portalTerms()[0]||''
 bar.innerHTML='<b>Open on</b>'+Object.entries(directLinks(term)).slice(0,3).map(portalAnchor).join('')+
 '<button class="subtle" data-action="portals">More portals '+icon('chevron-down')+'</button>'+
 '<button class="subtle" data-action="imports">'+icon('inbox')+'Import jobs'+(S.importCount?' ('+S.importCount+')':'')+'</button>'
}
$('#role').addEventListener('input',portalBar)
$('#location').addEventListener('input',portalBar)
function portals(){
 const terms=portalTerms(),city=$('#location').value.trim()
 modal('Search job portals','<label class="field">Keyword for '+esc(city||'all locations')+'<select id="keyword">'+options(terms,terms[0])+'</select></label>'+
 '<div class="portalGrid" id="direct"></div><p>LinkedIn requires a browser search. Bring results back using linked job cards or a saved alert.</p>'+
 '<button type="button" class="primary" data-action="imports">'+icon('inbox')+'Import jobs</button>'+
 '<h3 class="extraTitle">More portals via Google</h3><div class="portalGrid" id="extra"></div>')
 const update=()=>{
  const term=$('#keyword').value
  $('#direct').innerHTML=Object.entries(directLinks(term)).map(portalAnchor).join('')
  const hosts={Wellfound:'wellfound.com',Foundit:'foundit.in',Instahyre:'instahyre.com',Glassdoor:'glassdoor.co.in',Workday:'myworkdayjobs.com',Hirist:'hirist.tech',Cutshort:'cutshort.io',Shine:'shine.com',Apna:'apna.co',Internshala:'internshala.com','Job Hai':'jobhai.com',TimesJobs:'timesjobs.com',WorkIndia:'workindia.in',Freshersworld:'freshersworld.com',IIMJobs:'iimjobs.com',PlacementIndia:'placementindia.com'}
  $('#extra').innerHTML=Object.entries(hosts).map(([name,host])=>portalAnchor([name,'https://www.google.com/search?q='+encodeURIComponent('site:'+host+' '+term+' jobs '+city)])).join('')
 }
 $('#keyword').onchange=update
 update()
}
function imports(){
 let rich=''
 modal('Import jobs','<p>Copy several results from LinkedIn, Naukri or Indeed, including the linked job titles, company names and locations. Paste them below.</p>'+
 '<label class="field">Job cards<textarea id="cards" rows="3" placeholder="Paste here with Ctrl+V"></textarea></label>'+
 '<label class="field">Or choose saved pages or email alerts<input id="alerts" type="file" accept=".eml,.html,.htm" multiple></label>'+
 '<div class="note">These jobs stay on this PC and use your search filters. Some alerts omit pay or experience. Enable missing details to include them.</div>'+
 '<details><summary>Read local alerts on every search</summary><p>Save HTML job alerts as .eml or .html files in <b>Jobpilot → private → job-alerts</b>. Jobpilot reads the newest 20 files from the past 30 days. Only direct job links are recognized.</p></details>'+
 '<p id="importTotal">'+S.importCount+' manually imported jobs in the last 30 days. '+(S.importCount?'<button type="button" class="subtle" data-action="clearImports">Clear imports</button>':'')+'</p>',
 'Import & search',async()=>{
  const data=new FormData()
  if(!$('#role').value.trim())throw Error('Enter a search role in Discover first.')
  if($('#cards').value.trim()&&!rich)throw Error('Copy the linked titles directly from the page with Ctrl+C, or choose a saved HTML file.')
  if(rich)data.append('files',new Blob([rich],{type:'text/html'}),'clipboard.html')
  for(const f of $('#alerts').files)data.append('files',f)
  if(!data.has('files'))throw Error('Paste job cards or choose a saved file first.')
  if(data.getAll('files').reduce((n,f)=>n+f.size,0)>10000000)throw Error('Choose less than 10 MB at a time.')
  const result=await api('imports',data)
  S.importCount=result.count
  D.close();portalBar()
  toast(result.read+' jobs read'+(result.skipped?' · '+result.skipped+' files skipped':'')+'. Searching…')
  $('#search').requestSubmit()
 })
 $('#cards').onpaste=e=>{
  e.preventDefault()
  rich=e.clipboardData.getData('text/html')
  $('#cards').value=e.clipboardData.getData('text/plain')|| (rich?'Linked results pasted':'')
 }
 $('#cards').oninput=()=>{rich=''}
}
async function clearImports(){
 if(!confirm('Remove manually imported jobs from future searches? Saved jobs, current results, alert files and application history stay in place.'))return
 await api('imports/clear',{})
 S.importCount=0;portalBar();$('#importTotal').textContent='Imports cleared. Search again to refresh matches.'
}
async function checkConnection(test=false){
 const output=$('#connection'),btn=$('#sample')
 if(!output)return
 output.textContent=test?'Waiting for a sample answer…':'Checking your local CLI…'
 btn.disabled=true
 try{
  const result=test?await api('codex/test',{}):await api('codex')
  output.textContent=result.message
  btn.disabled=!result.ready&&!test
 }catch(e){output.textContent=e.message}
}
function agentDialog(){
 modal('Application agent',
 '<div class="note">'+icon('cpu')+' &nbsp; Offline autofill is available</div>'+
 '<p>The local model fills your profile and exact saved answers. It works without a subscription.</p>'+
 '<h3>Codex CLI</h3><div class="note" id="connection" role="status">Checking your local CLI…</div>'+
 '<div class="flex"><button type="button" class="outline small" data-action="recheck">Check again</button><button id="sample" class="outline small push" type="button" data-action="sample">Test Codex</button></div>'+
 '<p class="muted">The test sends one fictional question to OpenAI using your Codex allowance. Jobpilot does not use API keys. Check your plan and disable paid overages before use.</p>'+
 '<p>Add career notes to your profile, then enable Codex in Fill &amp; apply. Review drafted answers in Edge before submitting.</p><button type="button" class="primary" data-action="profile">Profile & resume</button>')
 checkConnection()
}
const actions={
 relax:()=>{Q.unknown=true;$('#search').requestSubmit()},
 close:()=>D.close(),agent:agentDialog,recheck:()=>checkConnection(),sample:()=>checkConnection(true),
 profile:()=>{pending=[];profile()},editprofile:profile,settings,portals,imports,clearImports,
 years:()=>criteria('years'),salary:()=>criteria('salary'),
 'clear-years':()=>{Q.years=null;labelQuery();D.close()},'clear-salary':()=>{Q.salary=null;labelQuery();D.close()},
 filters:filtersDialog,reset:()=>{filters={};chosen.clear();D.close();render()},discover:()=>go('find'),
 pick:()=>{picking=!picking;chosen.clear();render()},
 track:async()=>{S.apps=await api('mark/'+selected+'/Review',{});go('apps')},
 bulk:()=>{pending=[...chosen];confirmBatch()},apply:()=>{pending=[selected];confirmBatch()},
 back:()=>{document.body.classList.remove('focused');$('.card.selected')?.scrollIntoView({block:'center'})},
 stop:async()=>{await api('stop',{});toast('Stopping the batch. Check any open forms.')},
 more:()=>{limit+=40;render()}
}
document.addEventListener('click',async e=>{
 try{
 const b=e.target.closest('[data-nav],[data-action],[data-save],[data-pick],[data-job]')
 if(!b)return
 const {nav,action,save,pick,job}=b.dataset
 if(nav)return go(nav)
 if(action)return await actions[action]()
 if(save){
  const j=shown.find(i=>i.id===save),yes=await api('save/'+save,{})
  S.saved=S.saved.filter(i=>i.id!==save)
  if(yes)S.saved.push(j)
  toast(yes?'Job saved':'Removed from saved jobs');render();return
 }
 if(pick){b.checked?chosen.add(pick):chosen.delete(pick);renderBatch();return}
 if(job){
  selected=job;$$('.card').forEach(c=>c.classList.toggle('selected',c.dataset.job===job))
  if(mobile()){document.body.classList.add('focused');window.scrollTo(0,0)}
  await detail()
 }
 }catch(err){toast(err.message)}
})
document.addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.matches('.card'))e.target.click()})
api('state').then(data=>{S=data;begin()}).catch(e=>toast('Cannot load local data. '+e.message))
