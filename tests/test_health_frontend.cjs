// SPDX-License-Identifier: AGPL-3.0-only
// Offline DOM-stub test of the collection-health display, no network or dependencies.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
class Element {
  constructor(tag='div'){this.tag=tag;this.textContent='';this.children=[];this.className='';}
  append(...elements){this.children.push(...elements)}
  replaceChildren(...elements){this.children=elements}
}
const elements = new Map();
const $ = id => {if(!elements.has(id)) elements.set(id,new Element());return elements.get(id)};
const document = {getElementById:$,createElement:tag=>new Element(tag),createDocumentFragment:()=>new Element('fragment'),querySelector:()=>({href:'https://github.com/jesterjunk/wurm_unlimited_servers/actions'})};
const src=fs.readFileSync(path.join(__dirname,'../site/app.js'),'utf8');
const core=src.slice(src.indexOf('function duration('),src.indexOf('async function refresh('));
const now=Date.parse('2026-12-08T00:30:00Z');
const index={updated_at:'2026-12-08T00:30:00Z',collection_health:{target_seconds:300,collections:[
 {at:'2026-12-08T00:15:00Z',trigger:'unknown'},
 {at:'2026-12-08T00:20:00Z',trigger:'scheduled',run_id:'100'},
 {at:'2026-12-08T00:25:00Z',trigger:'manual',run_id:'101'},
 {at:'2026-12-08T00:30:00Z',trigger:'scheduled',run_id:'102',run_attempt:'2'},
]}};
const ctx=vm.createContext({document,$,index,fmt:x=>String(x),time:x=>x.replace('T',' ').replace('Z',''),el:(tag,text,cls)=>{const e=new Element(tag);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e},now});
vm.runInContext(core+'\nhealthView(now);',ctx);
assert.equal($('health-total').textContent,'4');
assert.equal($('health-scheduled').textContent,'2');
assert.equal($('health-manual').textContent,'1');
assert.equal($('health-other').textContent,'1');
assert.equal($('health-average').textContent,'5m 0s');
assert.equal($('health-auto-average').textContent,'10m 0s');
assert.equal($('health-rows').children[0].children.length,4);
assert.equal($('health-rows').children[0].children[0].children[3].children[0].href,'https://github.com/jesterjunk/wurm_unlimited_servers/actions/runs/102');
vm.runInContext('healthView(now+3600000)',ctx);
assert.match($('health-status').textContent,/Scheduled collections overdue/);
assert.match($('health-status').textContent,/Collection overdue/);
vm.runInContext('healthView(now+86400000*2)',ctx);
assert.equal($('health-total').textContent,'0');
assert.equal($('health-average').textContent,'—');
console.log('Collection-health frontend calculations, labels, links and stale warning passed.');
