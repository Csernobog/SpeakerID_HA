'use strict';
const base=new URL(location.pathname.endsWith('/')?location.pathname:location.pathname+'/',location.origin);
const $=id=>document.getElementById(id);
let lang='en', words={}, family=null, familyEpoch=0, main='family', sub='person', life=null, last=null;
const memory={person:'',definition:'',mappingPerson:'',mappingKey:''};
const loaded=new Map();
const t=k=>words[k]||k;
const tr=k=>words.panel?.[k]??words.states?.[k]??k;
const errorText=(detail,status)=>words.errors?.[detail]||((lang==='en'&&typeof detail==='string'&&detail)?detail:t('requestFailed')+(status?' (HTTP '+status+')':''));
const icons={
family:'<circle cx="9" cy="7" r="3"/><path d="M3 20v-3a6 6 0 0 1 12 0v3M16 4a3 3 0 0 1 0 6m2 3a5 5 0 0 1 3 5v2"/>',
preferences:'<path d="M4 6h16M4 12h16M4 18h16"/><circle cx="9" cy="6" r="2" fill="currentColor"/><circle cx="15" cy="12" r="2" fill="currentColor"/><circle cx="8" cy="18" r="2" fill="currentColor"/>',
devices:'<rect x="5" y="3" width="14" height="18" rx="3"/><path d="M9 7h6M10 17h4"/><circle cx="12" cy="12" r="2"/>',
model:'<rect x="5" y="5" width="14" height="14" rx="2"/><path d="M9 1v4m6-4v4M9 19v4m6-4v4M1 9h4m-4 6h4m14-6h4m-4 6h4"/><rect x="9" y="9" width="6" height="6" rx="1"/>',
services:'<path d="M14 6a5 5 0 0 0-6 7L3 18a2 2 0 0 0 3 3l5-5a5 5 0 0 0 7-6l-3 3-3-3z"/>',
person:'<circle cx="12" cy="7" r="4"/><path d="M4 21v-2a8 8 0 0 1 16 0v2"/>',
mapping:'<path d="M10 13a4 4 0 0 0 6 0l4-4a4 4 0 0 0-6-6l-2 2m2 6a4 4 0 0 0-6 0l-4 4a4 4 0 0 0 6 6l2-2"/>',
labeling:'<path d="M3 3h7l11 11-7 7L3 10z"/><circle cx="7" cy="7" r="1"/>',
train:'<path d="m2 9 10-5 10 5-10 5zM6 11v5a9 9 0 0 0 12 0v-5m4-2v7"/>',
compare:'<path d="M3 3v18h18M7 17v-6m5 6V7m5 10v-9"/>',
setup:'<circle cx="12" cy="12" r="3"/><path d="m10 3-1 3-3 1-3 1 1 4-1 4 3 1 3 1 1 3h4l1-3 3-1 3-1-1-4 1-4-3-1-3-1-1-3z"/>'
};
function tabLabel(node,key){const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.8');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');svg.setAttribute('aria-hidden','true');svg.classList.add('nav-icon');svg.innerHTML=icons[key]||'';node.replaceChildren(svg,document.createTextNode(t(key)));}
function resetPanels(){for(const name of loaded.keys()){const host=$(name+'-host');if(host){const next=host.cloneNode(false);host.replaceWith(next);}}loaded.clear();}
function translateMarkup(root){const walk=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);while(walk.nextNode()){const n=walk.currentNode,v=n.nodeValue.trim();if(v&&words.panel?.[v]!==undefined)n.nodeValue=n.nodeValue.replace(v,words.panel[v]);}for(const e of root.querySelectorAll('[title],[aria-label],[placeholder]'))for(const k of ['title','aria-label','placeholder']){const v=e.getAttribute(k);if(v&&words.panel?.[v]!==undefined)e.setAttribute(k,words.panel[v]);}}

function el(tag,txt,cls){const node=document.createElement(tag);if(txt!==undefined)node.textContent=txt;if(cls)node.className=cls;return node;}
function put(id,v){$(id).textContent=v??'—';}
function message(v){put('feedback',v);}
async function api(path,method='GET',body){const opts={method};if(body!==undefined){opts.headers={'Content-Type':'application/json'};opts.body=JSON.stringify(body);}let r;try{r=await fetch(new URL(path,base),opts);}catch{throw Error(t('requestFailed'));}if(!r.ok){const err=await r.json().catch(()=>({}));throw Error(errorText(err.detail,r.status));}return r.json();}
function safeStorage(k,v){try{if(v!==undefined)localStorage.setItem(k,v);return localStorage.getItem(k);}catch{return null;}}
function theme(){
 // Best effort, read only standard HA CSS theme variables; no HA private JS API.
 try{
  if(parent===window)return;
  const host=parent.document.querySelector('home-assistant')||parent.document.documentElement;
  const css=parent.getComputedStyle(host);
  const vars={'--bg':'--primary-background-color','--surface':'--card-background-color','--fg':'--primary-text-color','--muted':'--secondary-text-color','--border':'--divider-color','--primary':'--primary-color','--button':'--secondary-background-color','--success':'--success-color','--warning':'--warning-color','--danger':'--error-color'};
  for(const [k,v] of Object.entries(vars)){const val=css.getPropertyValue(v).trim();if(val)document.documentElement.style.setProperty(k,val);else document.documentElement.style.removeProperty(k);}
  const scheme=css.colorScheme;if(scheme==='dark'||scheme==='light')document.documentElement.style.colorScheme=scheme;
 }catch{/* iframe sandbox or cross-origin: OS theme CSS remains active */}
}
async function setLanguage(next,persist=false){
 if(!['en','hu'].includes(next))next='en';
 try{const r=await fetch(new URL('ui/'+next+'.json',base));if(!r.ok)throw Error(t('requestFailed'));const dictionary=await r.json();if(persist)await api('api/ui-language','PUT',{language:next});if(lang!==next)resetPanels();words=dictionary;lang=next;document.documentElement.lang=lang;$('language').value=lang;safeStorage('speakerid.language',lang);for(const node of document.querySelectorAll('[data-i]'))node.textContent=t(node.dataset.i);for(const node of document.querySelectorAll('[data-tab]'))tabLabel(node,node.dataset.tab);$('subtabs').setAttribute('aria-label',t('sectionNav'));document.querySelector('[data-tab]').parentElement.setAttribute('aria-label',t('mainNav'));$('score').title=t('score');await navigate(main,sub);renderStatus();if(health)put('health',pretty(health));}
 catch(e){$('language').value=lang;message(e.message);}
}
function action(text,fn,cls='',disabled=false){const b=el('button',text,cls);b.type='button';b.disabled=disabled;b.onclick=async()=>{b.disabled=true;try{message('');await fn();}catch(e){message(e.message);}finally{b.disabled=disabled;}};return b;}
function field(grid,title,value='',opts={}){const label=el('label',title,opts.wide?'wide':'');const input=el('input');input.value=value??'';input.readOnly=!!opts.readonly;if(opts.max)input.maxLength=opts.max;label.append(input);grid.append(label);return input;}
function check(grid,title,value){const label=el('label',undefined,'check wide');const input=el('input');input.type='checkbox';input.checked=value===true;label.append(input,document.createTextNode(title));grid.append(label);return input;}
function select(grid,title,options,value,wide=false){const label=el('label',title,wide?'wide':'');const input=el('select');for(const [id,name] of options)input.add(new Option(name,id));input.value=value;if(input.selectedIndex<0&&input.options.length)input.selectedIndex=0;label.append(input);grid.append(label);return input;}
function form(id,heading){const root=$(id);root.replaceChildren();const box=el('section',undefined,'surface');const grid=el('div',undefined,'form-grid'), actions=el('div',undefined,'form-actions');box.append(el('h2',heading),grid,actions);root.append(box);return {box,grid,actions};}
async function getFamily(){const n=++familyEpoch;const data=await api('api/family');if(n===familyEpoch)family=data;return data;}
const persons=()=>family?.persons||[];
const definitions=()=>Object.values(family?.preference_definitions||{});
function personOptions(allowEmpty=false){return [...(allowEmpty?[['','']]:[]),...persons().map(p=>[p.id,p.id+' · '+p.display_name])];}
function definitionOptions(allowEmpty=false){return [...(allowEmpty?[['','']]:[]),...definitions().map(d=>[d.id,d.id+' · '+d.label])];}
async function saved(draw,txt=t('saved')){await getFamily();draw();message(txt);refreshStatus();}
function renderPerson(){
 const {grid,actions}=form('person-panel',t('person'));
 const chosen=select(grid,t('internal'),personOptions(true),memory.person,true);
 memory.person=chosen.value;const p=persons().find(x=>x.id===chosen.value);
 chosen.onchange=()=>{memory.person=chosen.value;renderPerson();};
 const id=p?null:field(grid,t('new'),'',{max:48,wide:true});
 const name=field(grid,t('display'),p?.display_name,{max:120});
 const aliases=field(grid,t('aliases'),p?.aliases.join(', '));
 actions.append(action(t('delete'),async()=>{const preview=await api('api/family/person/'+encodeURIComponent(p.id)+'/delete-preview');if(preview.blockers.length)throw Error(preview.blockers.map(v=>errorText(v)).join(' · '));if(!confirm(t('confirmPerson')))return;await api('api/family/person/'+encodeURIComponent(p.id)+'/delete','POST',{revision:preview.revision,confirmed:true});memory.person='';await saved(renderPerson,t('deleted'));},'danger',!p),action(t('save'),async()=>{const key=p?.id||id.value.trim().toUpperCase();await api('api/family',p?'PUT':'POST',{id:key,display_name:name.value,aliases:aliases.value.split(',').map(a=>a.trim()).filter(Boolean)});memory.person=key;await saved(renderPerson);},'primary'));
}
function renderDefinition(){
 const {grid,actions,box}=form('preferences-panel',t('preferences'));
 const chosen=select(grid,t('key'),definitionOptions(true),memory.definition,true);
 memory.definition=chosen.value;const d=definitions().find(x=>x.id===chosen.value);
 chosen.onchange=()=>{memory.definition=chosen.value;renderDefinition();};
 const id=d?null:field(grid,t('new'),'',{max:64,wide:true});
 const label=field(grid,t('label'),d?.label,{max:120});const kind=select(grid,t('kind'),['entity','area','string'].map(x=>[x,t(x)]),d?.kind||'entity');kind.disabled=!!d;
 const description=field(grid,t('description'),d?.description,{max:1000,wide:true});const notes=field(grid,t('notes'),d?.notes,{max:1000,wide:true});const domain=field(grid,t('domain'),d?.domain,{readonly:!!d,max:64,wide:true});
 const toggle=()=>{domain.disabled=!!d||kind.value!=='entity';if(kind.value!=='entity')domain.value='';};kind.onchange=toggle;toggle();
 const publish=check(grid,t('publish'),d?.publish);
 grid.append(el('p',t('warning'),'hint wide'));
 actions.append(action(t('delete'),async()=>{const path='api/family/preferences/'+encodeURIComponent(d.id);const r=await api(path+'/delete-preview');if(!confirm(t('confirmDefinition')+r.affected.map(x=>x.display_name+' ('+x.id+')').join(', ')))return;await api(path+'/delete','POST',{revision:r.revision,confirmed:true});memory.definition='';await saved(renderDefinition,t('deleted'));},'danger',!d),action(t('save'),async()=>{const key=d?.id||id.value.trim();await api('api/family/preferences',d?'PUT':'POST',{id:key,label:label.value,description:description.value,notes:notes.value,kind:kind.value,domain:domain.value.trim(),publish:publish.checked});memory.definition=key;await saved(renderDefinition);},'primary'));
}
let mapEpoch=0;
function renderMapping(){
 const epoch=++mapEpoch,{grid,actions}=form('mapping-panel',t('mapping'));
 const pselect=select(grid,t('person'),personOptions(),memory.mappingPerson);
 const dselect=select(grid,t('key'),definitionOptions(),memory.mappingKey);
 memory.mappingPerson=pselect.value;memory.mappingKey=dselect.value;
 pselect.onchange=()=>{memory.mappingPerson=pselect.value;renderMapping();};dselect.onchange=()=>{memory.mappingKey=dselect.value;renderMapping();};
 const p=persons().find(x=>x.id===pselect.value),d=definitions().find(x=>x.id===dselect.value);
 if(!p||!d){grid.append(el('p',!p?t('noPerson'):t('noPreference'),'hint wide'));return;}
 const a=p.preferences?.[d.id],current=a?.value||'';
 if(d.description)grid.append(el('p',d.description,'hint wide'));
 const value=d.kind==='string'?field(grid,t('value'),current,{max:2048,wide:true}):select(grid,t('target'),[['','—'],...(current?[[current,current]]:[])],current,true);
 const note=field(grid,t('note'),a?.note,{max:1000,wide:true});const shared=check(grid,t('shared'),a?.shared_with_family);
 const hint=el('p','','hint wide');grid.append(hint);
 const disconnect=action(t('disconnect'),async()=>{if(!confirm(t('confirmDisconnect')))return;await api('api/family/assignment','PUT',{person_id:p.id,preference_id:d.id,value:null,note:'',shared_with_family:false});await saved(renderMapping,t('deleted'));},'danger',!a);
 const connect=action(t('connect'),async()=>{if(!value.value.trim())throw Error(t('valueRequired'));await api('api/family/assignment','PUT',{person_id:p.id,preference_id:d.id,value:value.value,note:note.value,shared_with_family:shared.checked});await saved(renderMapping);},'primary');
 actions.append(disconnect,action(t('list'),()=>showPerson(p)),connect);
 if(d.kind!=='string'){api('api/family/targets/'+d.kind).then(items=>{if(epoch!==mapEpoch)return;const filtered=items.filter(x=>d.kind==='area'||!d.domain||x.id.startsWith(d.domain+'.'));const old=value.value;value.replaceChildren(new Option('—',''));for(const x of filtered)value.add(new Option(x.name+' — '+x.id+(x.unavailable?' ('+t('unavailable')+')':''),x.id));if(current&&!filtered.some(x=>x.id===current))value.add(new Option(current+' ('+t('current')+')',current));value.value=old;}).catch(()=>{if(epoch===mapEpoch)hint.textContent=t('targetMissing');});}
}
function showPerson(p){const root=$('list-body');root.replaceChildren(el('h3',p.display_name+' · '+p.id),el('p',p.aliases.join(', ')));const dl=el('dl');for(const [k,a] of Object.entries(p.preferences||{})){dl.append(el('dt',k),el('dd',String(a.value??'—')+(a.note?' · '+a.note:'')+' · '+t('shared')+': '+(a.shared_with_family?'✓':'—')));}root.append(dl);if(!Object.keys(p.preferences||{}).length)root.append(el('p',t('listEmpty')));$('person-list').showModal();}
function renderStandalone(){const root=$('standalone-panel');root.replaceChildren(el('h2',t('standalone')));const enabled=check(root,t('standaloneSwitch'),family.standalone_ha_access);root.append(el('p',t('standaloneHint'),'hint'),action(t('save'),async()=>{await api('api/family/standalone','PUT',{enabled:enabled.checked});await saved(renderStandalone);},'primary'));}
const files={devices:'satellites',train:'model-training',samples:'training',compare:'model-comparison',acquire:'model-training',setup:'model-activation',storage:'storage'};
const palette={'#0e1726':'var(--bg)','#edf2fc':'var(--fg)','#eaf0f9':'var(--fg)','#fff':'var(--fg)','#b4c2d5':'var(--muted)','#aebcd0':'var(--muted)','#b1bfd2':'var(--muted)','#192b42':'var(--surface)','#162439':'var(--surface)','#30445e':'var(--border)','#2d425e':'var(--border)','#405475':'var(--border)','#3e526e':'var(--border)','#47617c':'var(--border)','#4d7c9f':'var(--border)','#254864':'var(--button)','#1a304a':'var(--button)','#1b2b40':'var(--button)','#8fd7fc':'var(--primary)','#ffd191':'var(--warning)','#9fe0b0':'var(--success)'};
async function mount(name){
 if(loaded.has(name)){const refresh=await loaded.get(name);if(refresh)await refresh();return refresh;}
 const task=(async()=>{const host=$(name+'-host'),r=await fetch(new URL(files[name],base),{cache:'no-cache'});if(!r.ok)throw Error(t('panelUnavailable')+': '+t(name));const html=new DOMParser().parseFromString(await r.text(),'text/html');let css=[...html.querySelectorAll('style')].map(e=>e.textContent).join('\n').replaceAll(':root',':host');
 for(const [k,v] of Object.entries(palette))css=css.replaceAll(k,v);
 const root=host.shadowRoot||host.attachShadow({mode:'open'});const style=el('style',css+'\n:host{display:block;color:var(--fg);background:transparent;color-scheme:inherit}*{box-sizing:border-box}main{max-width:none!important;padding:0!important;margin:0!important} main > a,main > nav,main > h1{display:none!important} section{padding:14px!important;margin:10px 0!important} input,select{max-width:100%;min-width:0} p,dd,td{overflow-wrap:anywhere} button{cursor:pointer} .choices{grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr))} .cards{grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr))} @media(max-width:600px){section{padding:10px!important} button{min-height:40px}}');
 const mainEl=html.querySelector('main');for(const e of mainEl.querySelectorAll('script'))e.remove();for(const n of [...mainEl.childNodes])if(n.nodeType===3&&n.textContent.trim()==='·')n.remove();
 translateMarkup(mainEl);root.replaceChildren(style,document.importNode(mainEl,true));
 if(name==='train'||name==='acquire'){const sections=[...root.querySelector('main').children].filter(e=>e.tagName==='SECTION');sections.forEach((s,i)=>s.hidden=name==='train'?i===0:i!==0);}
 if(name==='devices'){root.querySelector('main').classList.add('device-workflow');}
 if(!host.isConnected)return;return window.SpeakerPanels[name](root,base,tr,lang,errorText);
 })().catch(e=>{if(loaded.get(name)===task)loaded.delete(name);throw e;});loaded.set(name,task);return task;
}
let navEpoch=0;
async function navigate(m,s){
 const n=++navEpoch;main=m;sub=s||({family:'person',model:'labeling'})[m]||m;
 const options=m==='family'?['person','mapping']:m==='model'?['labeling','train','compare','setup']:[];
 if(options.length&&!options.includes(sub))sub=options[0];
 for(const b of document.querySelectorAll('[data-tab]')){b.classList.toggle('active',b.dataset.tab===main);b.setAttribute('aria-pressed',String(b.dataset.tab===main));}
 $('subtabs').hidden=!options.length;$('subtabs').replaceChildren(...options.map(x=>{const b=action(t(x),()=>navigate(main,x),x===sub?'active':'');tabLabel(b,x);b.setAttribute('aria-pressed',String(x===sub));return b;}));
 const view=options.length?sub:main;for(const e of document.querySelectorAll('.view'))e.hidden=e.id!==view+'-panel';
 try{if(['person','mapping','preferences','services'].includes(view)){await getFamily();if(n!==navEpoch)return;({person:renderPerson,mapping:renderMapping,preferences:renderDefinition,services:renderStandalone})[view]();}
 if(view==='labeling')await mount('samples');else if(view==='services')await mount('storage');else if(view==='setup'){await mount('acquire');await mount('setup');}else if(['devices','train','compare'].includes(view))await mount(view);
 }catch(e){if(n===navEpoch)message(e.message);}
}
function pretty(v){return v?words.states?.[v]||v.replaceAll('_',' '):'—';}
function renderStatus(){if(!life)return;const rec=life.recognition||{};put('running',pretty(life.capability));put('model',rec.model_descriptor?.model_id==='campplus_pooling_fix'?tr('CAMPPlus – javított'):rec.model_descriptor?.model_id==='campplus_legacy'?tr('CAMPPlus – eredeti'):rec.model_descriptor?.model_id||'—');put('mqtt',pretty(rec.mqtt_state));$('mqtt').className=rec.mqtt_state||'';put('speaker',life.persons?.find(p=>p.id===last?.speaker_id)?.display_name||last?.speaker_id);const score=last?.score;$('score').hidden=typeof score!=='number'||!Number.isFinite(score);$('score').textContent=$('score').hidden?'':score.toFixed(4);put('device',last?.device);put('latency',last?.processing_ms==null?'—':last.processing_ms+' ms');put('last',last?.last_speak?new Date(last.last_speak).toLocaleString(lang):'—');
 const s=life.samples||{},training=life.training||{},yes=v=>v?'✓':'—';
 const steps={SETUP_REQUIRED:['Enable an Assist Satellite.','Engedélyezz egy Assist Satellite eszközt.'],COLLECTING:['Collect samples and create persons.','Gyűjts mintákat és hozd létre a személyeket.'],MAPPING_AVAILABLE:['Label samples; recognition needs a model and trained profiles.','Címkézd a mintákat; a felismeréshez modell és tanított profil szükséges.'],FULL_CONTEXT:['Recognition is available; sample collection follows App Health.','A felismerés rendelkezésre áll; a mintagyűjtést az APP állapota szabályozza.']};
 put('nextstep',steps[life.capability]?.[lang==='hu'?1:0]||pretty(life.capability));
 const pairs=[['Enabled satellites',life.enabled_satellites?.join(', ')],['Registered persons',life.persons?.length],['Model / profiles / recognition',[rec.model_present,rec.profiles_present,rec.recognition_ready].map(yes).join(' / ')],['Detected model',rec.model_descriptor_error?t('error'):rec.model_descriptor?.model_id],['Model acquisition',pretty(rec.model_acquisition)],['Total / labeled / unlabeled',[s.total,s.labeled,s.unlabeled].join(' / ')],['Unknown / false trigger',[s.unknown,s.false_trigger].join(' / ')],['New since training',s.new_since_training],['Unknown capture time',s.unknown_capture_time],['Recognition error',rec.recognition_error?errorText(rec.recognition_error):null]];
 if(rec.model_acquisition_check?.observed_model_id) pairs.push(['Observed download model',rec.model_acquisition_check.observed_model_id]);
 $('details').replaceChildren(...pairs.flatMap(([k,v])=>[el('dt',words.info?.[k]||k),el('dd',v??'—')]));
 $('traininginfo').replaceChildren(el('p',pretty(training.state)),el('p',t('sampleCount')+': '+s.total+' / '+training.sample_goal+' · '+t('perPerson')+': '+training.person_goal+' · '+t('technicalMinimum')+': '+training.technical_minimum),...life.persons.map(p=>el('p',p.display_name+' · '+p.labeled+' / '+training.person_goal+' · '+(p.trained?t('trained'):t('noProfile')))));
}
let statusBusy=false, health='';
async function refreshStatus(){if(statusBusy)return;statusBusy=true;try{const results=await Promise.allSettled([api('api/lifecycle'),api('api/status'),api('api/app-health')]);if(results[0].status==='fulfilled')life=results[0].value;else life=null;if(results[1].status==='fulfilled')last=results[1].value;else last=null;if(!life){put('running',t('stateUnavailable'));put('model','—');put('mqtt','—');$('details').replaceChildren();$('traininginfo').replaceChildren();put('nextstep',t('stateUnavailable'));}else renderStatus();if(!last){put('speaker','—');$('score').hidden=true;put('device','—');put('latency','—');put('last','—');}health=results[2].status==='fulfilled'?results[2].value.state:'ERROR';put('health',pretty(health));$('health').className='status '+health;theme();}finally{statusBusy=false;}}
for(const b of document.querySelectorAll('[data-tab]'))b.onclick=()=>navigate(b.dataset.tab);
$('info').onclick=()=>$('more-dialog').showModal();$('close-info').onclick=()=>$('more-dialog').close();$('close-list').onclick=()=>$('person-list').close();
$('language').onchange=async()=>{const control=$('language');control.disabled=true;try{await setLanguage(control.value,true);}finally{control.disabled=false;}};
async function initialize(){$('language').disabled=true;const preferred=safeStorage('speakerid.language')||(navigator.language.startsWith('hu')?'hu':'en');let stored=null;try{stored=(await api('api/ui-language')).language;}catch{}await setLanguage(stored||preferred);if(!stored)try{await api('api/ui-language','PUT',{language:lang});}catch{}$('language').disabled=false;refreshStatus();}
theme();initialize();setInterval(refreshStatus,10000);
