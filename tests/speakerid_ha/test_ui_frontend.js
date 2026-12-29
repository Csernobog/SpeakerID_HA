/* Node-based frontend logic smoke test; DOM doubles, not visual/browser validation.
   Run from repository root: node tests/speakerid_ha/test_ui_frontend.js */
'use strict';
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const app=path.resolve(__dirname,'../../speakerid_ha/app');
const ui=path.join(app,'ui');
const dict=lang=>JSON.parse(fs.readFileSync(path.join(ui,lang+'.json'),'utf8'));
class Element{
 constructor(){this.textContent='';this.hidden=false;this.children=[];this.dataset={};this.classList={add(){},toggle(){}};}
 replaceChildren(...v){this.children=v;}
 append(...v){this.children.push(...v);}
 setAttribute(k,v){this[k]=v;}
}
const nodes=new Map();
const get=id=>{if(!nodes.has(id))nodes.set(id,new Element());return nodes.get(id);};
const mountCalls=[];
const ctx=vm.createContext({URL,Date,Number,console,location:{pathname:'/api/hassio_ingress/token/',origin:'http://test'},document:{
 getElementById:get,createElement:()=>new Element(),createElementNS:()=>new Element(),createTextNode:v=>v,querySelectorAll:()=>[],documentElement:{}
},en:dict('en'),hu:dict('hu'),mountCalls});
const code=fs.readFileSync(path.join(ui,'shell.js'),'utf8').replace(/theme\(\);initialize\(\);setInterval\(refreshStatus,10000\);\s*$/,'');
vm.runInContext(code,ctx);
vm.runInContext(`
words=en;lang='en';
life={capability:'FULL_CONTEXT',recognition:{mqtt_state:'CONNECTED',model_descriptor:{model_id:'campplus_pooling_fix'}},enabled_satellites:['office'],persons:[{id:'P1',display_name:'Test Person',labeled:3,trained:true}],samples:{total:3,labeled:3,unlabeled:0},training:{state:'READY_TO_TRAIN',sample_goal:30,person_goal:10,technical_minimum:3}};
last={speaker_id:'P1',score:0.7837,device:'office',processing_ms:523.2,last_speak:'2026-12-23T12:53:00Z'};renderStatus();
`,ctx);
assert.equal(get('speaker').textContent,'Test Person');
assert.equal(get('score').textContent,'0.7837');assert.equal(get('score').hidden,false);
assert.equal(get('running').textContent,'FULL CONTEXT');
vm.runInContext("words=hu;lang='hu';renderStatus();",ctx);
assert.equal(get('running').textContent,'TELJES KONTEXTUS');assert.equal(get('mqtt').textContent,'Kapcsolódva');
assert.equal(get('speaker').textContent,'Test Person');
vm.runInContext("last.score=null;renderStatus();",ctx);
assert.equal(get('score').hidden,true);
(async()=>{
 // Exercise the real shadow-panel mount and verify the layout override is scoped to labeling.
 const panelMain={querySelectorAll:()=>[],childNodes:[]};
 const training=fs.readFileSync(path.join(app,'training.html'),'utf8');
 const requests=[];
 ctx.fetch=async(url,options)=>{requests.push(options.cache);return {ok:true,text:async()=>url.pathname.endsWith('/training')?training:'<main></main>'};};
 ctx.DOMParser=class{parseFromString(html){const css=html.match(/<style>([\s\S]*?)<\/style>/);return {querySelectorAll:()=>css?[{textContent:css[1]}]:[],querySelector:()=>panelMain};}};
 ctx.NodeFilter={SHOW_TEXT:4};
 ctx.document.createTreeWalker=()=>({nextNode:()=>false});
 ctx.document.importNode=node=>node;
 ctx.window={SpeakerPanels:{samples:()=>{},storage:()=>{}}};
 for(const name of ['samples','storage']){
  const host=get(name+'-host');
  host.isConnected=true;
  host.attachShadow=()=>host.shadowRoot=new Element();
  await vm.runInContext("mount('"+name+"')",ctx);
 }
 const labelingCss=get('samples-host').shadowRoot.children[0].textContent;
 const storageCss=get('storage-host').shadowRoot.children[0].textContent;
 assert.match(training,/<section id="items" class="sample-cards">/);
 assert.match(labelingCss,/\.sample-cards\{display:grid;gap:13px;grid-template-columns:minmax\(0,1fr\)\}/);
 assert.match(labelingCss,/@media\(min-width:1000px\)\{\.sample-cards\{grid-template-columns:repeat\(2,minmax\(0,1fr\)\)\}/);
 assert.doesNotMatch(storageCss,/\.sample-cards/);
 assert.deepEqual(requests,['no-cache','no-cache']);
 vm.runInContext("mount=async(name)=>mountCalls.push(name);",ctx);
 await vm.runInContext("navigate('model','labeling')",ctx);
 assert.equal(mountCalls[0],'samples');
 assert.equal(get('subtabs').children.length,4);
 assert.equal(get('subtabs').children[0].children[1],'Címkézés');
 await vm.runInContext("navigate('model','setup')",ctx);
 assert.deepEqual(mountCalls,['samples','acquire','setup']);
 console.log('FRONTEND LOGIC PASS: score, translated status, labeling navigation, scoped responsive grid, inline tab icons');
})().catch(err=>{console.error(err);process.exitCode=1;});
