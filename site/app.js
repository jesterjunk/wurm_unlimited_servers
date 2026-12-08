// SPDX-License-Identifier: AGPL-3.0-only
'use strict';
const $ = id => document.getElementById(id);
const nf = new Intl.NumberFormat('en-US');
const dn = new Intl.DisplayNames(['en'], {type:'region'});
const fmt = x => x == null ? '—' : nf.format(x);
const pct = x => x == null ? '—' : `${x.toFixed(2)}%`;
const time = x => x ? x.replace('T',' ').replace('Z','') : '—';
const country = code => code ? dn.of(code) || code : 'Unknown';
const address = (ip, port) => `${ip.includes(':') ? `[${ip}]` : ip}:${port}`;
let index = {servers:[]}, selected = null, history = null, range = '7', descending = true, requestId = 0;
const reason = {a2s_response:'Responded to Steam A2S',query_timeout:'Query timeout',monitor_unverified:'Monitoring run could not verify availability',endpoint_reassigned:'Endpoint reassigned to another record',wrong_game:'Endpoint now reports another game',unverified:'Unverified query response',discovered:'Discovered, not yet verified'};
async function get(path){const r=await fetch(path,{cache:'no-cache'});if(!r.ok)throw Error(`HTTP ${r.status}`);return r.json()}
function el(tag,text,cls){const e=document.createElement(tag);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e}
function lock(s){return s.locked==null?'Unknown':s.locked?'Locked':'Unlocked'}
function sortValue(s,k){return k==='country'?(s.country?country(s.country):null):k==='name'?s.name:s[k]}
function render(){
  const q=$('search').value.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean), status=$('status').value, access=$('locked').value, region=$('country').value, choice=$('sort').value, key=['newest','oldest'].includes(choice)?'first_seen':choice;
  const rows=index.servers.filter(s=>{
    const text=[s.name,s.ip,address(s.ip,s.query_port),address(s.ip,s.game_port||s.query_port),s.query_port,s.game_port,s.steam_id,s.country,country(s.country),...s.names,...s.addresses].join(' ').toLocaleLowerCase();
    return q.every(x=>text.includes(x))&&(status==='all'||s.status===status)&&(access==='all'||(access==='unknown'?s.locked==null:String(s.locked)===access))&&(region==='all'||(s.country||'unknown')===region);
  }).sort((a,b)=>{
    const x=sortValue(a,key),y=sortValue(b,key);if(x==null||y==null)return x==null?(y==null?a.name.localeCompare(b.name):1):-1;
    const v=typeof x==='number'?x-y:String(x).localeCompare(String(y),undefined,{numeric:true,sensitivity:'base'});return ((choice==='newest'||(choice!=='oldest'&&descending))?-1:1)*v||a.name.localeCompare(b.name)||a.id.localeCompare(b.id);
  });
  const frag=document.createDocumentFragment();
  for(const s of rows){
    const tr=el('tr'),name=el('td'),btn=el('button',s.name,'server-link');btn.type='button';btn.setAttribute('aria-pressed',String(s.id===selected));btn.addEventListener('click',()=>selectHistory(s.id));name.append(btn,el('span',address(s.ip,s.game_port||s.query_port)+(s.game_port?'':' (query)'),'sub'));tr.append(name,el('td',country(s.country)));
    const st=el('td',s.status[0].toUpperCase()+s.status.slice(1),'status '+(s.status==='online'?'green':s.status==='offline'?'red':'muted'));st.title=reason[s.reason]||s.reason;tr.append(st,el('td',lock(s)),el('td',s.players==null?'—':`${fmt(s.players)} / ${fmt(s.max_players)}`,'num'),el('td',pct(s.uptime),'num'),el('td',time(s.first_seen)),el('td',time(s.last_seen)));frag.append(tr);
  }
  $('servers').replaceChildren(frag);$('count').textContent=`${fmt(rows.length)} of ${fmt(index.servers.length)} servers`;$('empty').hidden=rows.length!==0;
}
function svg(tag,attrs,text){const e=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);if(text!=null)e.textContent=text;return e}
function plot(target,points,begin,end,isUptime,step){
  const root=$(target);root.replaceChildren();const w=700,h=250,l=54,r=15,t=16,b=35,valid=points.filter(p=>p[1]!=null);const peak=Math.max(1,...valid.map(p=>p[1]));const max=isUptime?100:Math.max(4,Math.ceil(peak/4)*4);const X=x=>l+(x-begin)/Math.max(1,end-begin)*(w-l-r),Y=y=>t+(1-y/max)*(h-t-b);
  for(let i=0;i<=4;i++){const y=max*i/4;root.append(svg('line',{x1:l,x2:w-r,y1:Y(y),y2:Y(y),class:'axis'}),svg('text',{x:l-7,y:Y(y)+4,'text-anchor':'end'},`${Math.round(y)}${isUptime?'%':''}`))}
  for(let i=0;i<=4;i++){const x=begin+(end-begin)*i/4;const d=new Date(x);const label=end-begin<=86400000*1.1?d.toISOString().slice(11,16):d.toISOString().slice(0,10);root.append(svg('text',{x:X(x),y:h-8,'text-anchor':i===0?'start':i===4?'end':'middle'},label))}
  if(!valid.length){root.append(svg('text',{x:w/2,y:h/2,'text-anchor':'middle'},'No measured data for this period'));return}
  let path='',prev=null;
  for(const [x,y] of points){if(y==null){prev=null;continue}path+=`${prev!=null&&x-prev<=step?'L':'M'}${X(x).toFixed(2)},${Y(y).toFixed(2)} `;prev=x}
  root.append(svg('path',{d:path,class:`series ${isUptime?'uptime':''}`}));
  // Individual markers make sparse data and isolated points visible.
  for(const [x,y] of valid){const dot=svg('circle',{cx:X(x),cy:Y(y),r:valid.length>400?1.4:2.7,class:isUptime?'uptime-dot':'dot'});dot.append(svg('title',{},`${new Date(x).toISOString()} — ${isUptime?y.toFixed(2)+'%':y.toFixed(1)+' players'}`));root.append(dot)}
}
function draw(){
  if(!history)return;const end=index.updated_at?Date.parse(index.updated_at):Date.now(),daily=range==='all'||Number(range)>7;
  const begin=range==='all'?(history.daily.length?Math.min(Date.parse(history.daily[0][0]),end-60000):end-86400000):end-Number(range)*86400000;
  const pop=[],up=[];let n=0,success=0,unknown=0;
  if(daily){for(const a of history.daily){const x=Date.parse(a[0])+43200000;if(x+43200000<=begin||x-43200000>end)continue;const xx=Math.max(begin,Math.min(x,end));const denom=a[1]+a[2];up.push([xx,denom?100*a[1]/denom:null]);pop.push([xx,selected?(a[5]?a[4]/a[5]:null):(a[8]?a[7]/a[8]:null)]);n+=denom;success+=a[1];unknown+=a[3]}}
  else if(selected){for(const [at,status,players] of history.recent){const x=Date.parse(at);if(x<begin||x>end)continue;pop.push([x,status==='online'?players:null]);up.push([x,status==='online'?100:status==='offline'?0:null]);if(status==='unknown')unknown++;else{n++;if(status==='online')success++}}}
  else {for(const [at,s] of history.recent){const x=Date.parse(at);if(x<begin||x>end)continue;pop.push([x,s.player_reports?s.players:null]);const checks=s.check_online+s.check_offline;up.push([x,checks?100*s.check_online/checks:null]);n+=checks||0;success+=s.check_online||0;unknown+=s.check_unknown||0}}
  $('population-label').textContent=daily?'Daily mean of reported counts':'Per collection';$('uptime-label').textContent=daily?'Daily successful check ratio':'Per collection';
  plot('population',pop,begin,end,false,daily?86400000*1.5:600000);plot('uptime',up,begin,end,true,daily?86400000*1.5:600000);
  $('graph-note').textContent=`${n?`${(100*success/n).toFixed(2)}% observed uptime · `:''}${fmt(n)} verified checks · ${fmt(unknown)} unknown checks. Gaps are unmeasured periods; offline player counts are not fabricated as zero. Dates and times are UTC. ${selected?'Older offline servers are checked less frequently.':'Global player totals include only successful reports from each collection.'}`;
}
async function selectHistory(id){
  selected=id;const token=++requestId,s=index.servers.find(x=>x.id===id),path=id?`data/servers/${id}.json`:'data/global.json';
  $('history-title').textContent=s?s.name:'All servers';$('details').textContent=s?`${country(s.country)} · ${lock(s)} · first discovered ${time(s.first_seen)} UTC · last checked ${time(s.last_checked)} UTC · peak ${fmt(s.peak_players)} players`:'Population and uptime across all observed servers.';$('download').href=path;history=null;render();$('population').replaceChildren();$('uptime').replaceChildren();$('graph-note').textContent='Loading history…';
  try{const result=await get(path);if(token!==requestId)return;history=result;draw()}catch(e){if(token===requestId)$('graph-note').textContent='History unavailable. Please refresh later.'}
}
function duration(seconds){
  if(!Number.isFinite(seconds)||seconds<0)return '—';
  const s=Math.round(seconds), d=Math.floor(s/86400),h=Math.floor(s%86400/3600),m=Math.floor(s%3600/60);
  return d?`${d}d ${h}h`:h?`${h}h ${m}m`:m?`${m}m ${s%60}s`:`${s}s`;
}
let healthRowsKey=null;
function healthView(now=Date.now()){
  const health=index.collection_health||{}, target=health.target_seconds||300;
  const rows=(health.collections||[]).filter(r=>Number.isFinite(Date.parse(r.at))&&Date.parse(r.at)<=now).sort((a,b)=>Date.parse(a.at)-Date.parse(b.at));
  const today=rows.filter(r=>Date.parse(r.at)>=now-86400000);
  const latest=index.updated_at?Date.parse(index.updated_at):NaN;
  const age=(now-latest)/1000;
  const auto=rows.filter(r=>r.trigger==='scheduled').at(-1);
  const manual=today.filter(r=>r.trigger==='manual').length,scheduled=today.filter(r=>r.trigger==='scheduled').length;
  const average=today.length>1?(Date.parse(today.at(-1).at)-Date.parse(today[0].at))/1000/(today.length-1):NaN;
  const automatic=today.filter(r=>r.trigger==='scheduled');
  const automaticAverage=automatic.length>1?(Date.parse(automatic.at(-1).at)-Date.parse(automatic[0].at))/1000/(automatic.length-1):NaN;
  $('health-auto-average').textContent=duration(automaticAverage);
  $('health-target').textContent=duration(target);$('health-age').textContent=duration(age);
  $('health-average').textContent=duration(average);$('health-total').textContent=fmt(today.length);
  $('health-scheduled').textContent=fmt(scheduled);$('health-manual').textContent=fmt(manual);
  $('health-other').textContent=fmt(today.length-manual-scheduled);
  $('health-last-scheduled').textContent=auto?time(auto.at):'Not recorded';
  let message=!Number.isFinite(latest)?'No collection recorded yet.':!auto?'No scheduled collection recorded in the available seven-day history.':`Last recorded scheduled collection: ${duration((now-Date.parse(auto.at))/1000)} ago.`;
  if(auto&&(now-Date.parse(auto.at))/1000>target*4)message+=' Scheduled collections overdue.';
  if(Number.isFinite(age)&&age>target*4)message+=' Collection overdue: last data is more than four target intervals old.';
  else if(Number.isFinite(age)&&age>target*2)message+=' Collection delayed: last data is more than two target intervals old.';
  $('health-status').textContent=message;
  const key=JSON.stringify(rows.slice(-11));
  if(key===healthRowsKey)return;
  healthRowsKey=key;
  const frag=document.createDocumentFragment();
  for(let i=rows.length-1;i>=Math.max(0,rows.length-10);i--){
    const r=rows[i], tr=el('tr'), trigger=r.trigger||'unknown', run=el('td');
    const label={scheduled:'Scheduled',manual:'Manual',local:'Local',other:'Other',unknown:'Unknown'}[trigger]||'Unknown';
    if(/^[0-9]{1,24}$/.test(r.run_id||'')){
      const a=el('a',`Run ${r.run_id}${r.run_attempt&&r.run_attempt!=='1'?` (attempt ${r.run_attempt})`:''}`);
      const base=document.querySelector('.collection-health .section-head a').href.replace(/\/actions\/?$/,'');
      a.href=`${base}/actions/runs/${r.run_id}`;run.append(a);
    }else run.textContent='—';
    tr.append(el('td',time(r.at)),el('td',label,trigger==='scheduled'?'green':''),el('td',i?duration((Date.parse(r.at)-Date.parse(rows[i-1].at))/1000):'—'),run);frag.append(tr);
  }
  if(!rows.length){const tr=el('tr'),td=el('td','No recent collection records available.');td.colSpan=4;tr.append(td);frag.append(tr)}
  $('health-rows').replaceChildren(frag);
}
async function refresh(){
  try{const previous=index.updated_at;index=await get('data/index.json');$('updated').textContent=index.updated_at?`Last collection: ${time(index.updated_at)} UTC`:'Archive initialized; no collection yet.';
    for(const k of ['total','online','offline','unknown','players'])$(k).textContent=fmt(index.summary[k]);
    healthView();
    const age=index.updated_at?(Date.now()-Date.parse(index.updated_at))/60000:0;const notes=[];if(age>20)notes.push('Collection is stale; displayed statuses are last observed.');if(index.discovery_errors.length)notes.push('Steam discovery was incomplete during the last collection.');$('warning').hidden=!notes.length;$('warning').textContent=notes.join(' ');
    if(previous&&previous===index.updated_at)return;
    const saved=$('country').value,codes=[...new Set(index.servers.map(s=>s.country||'unknown'))].sort((a,b)=>country(a==='unknown'?null:a).localeCompare(country(b==='unknown'?null:b)));$('country').replaceChildren(new Option('All countries','all'),...codes.map(c=>new Option(country(c==='unknown'?null:c),c)));if(codes.includes(saved))$('country').value=saved;
    await selectHistory(selected&&index.servers.some(s=>s.id===selected)?selected:null);
  }catch(e){$('warning').hidden=false;if(index.updated_at){$('warning').textContent='Refresh unsuccessful. Showing the last successfully loaded collection.';healthView()}else{$('updated').textContent='Server data could not be loaded.';$('warning').textContent='If this is a new installation, run the GitHub Actions workflow to generate the first archive.'}}
}
for(const id of ['search','status','locked','country'])$(id).addEventListener(id==='search'?'input':'change',render);
$('sort').addEventListener('change',()=>{descending=!['country','name','oldest'].includes($('sort').value);direction();render()});
function direction(){$('direction').textContent=descending?'Descending ↓':'Ascending ↑'}
$('direction').addEventListener('click',()=>{if(['newest','oldest'].includes($('sort').value))$('sort').value=descending?'oldest':'newest';descending=!descending;direction();render()});$('global').addEventListener('click',()=>selectHistory(null));
$('ranges').addEventListener('click',e=>{const btn=e.target.closest('button[data-range]');if(!btn)return;range=btn.dataset.range;for(const b of $('ranges').querySelectorAll('button'))b.setAttribute('aria-pressed',String(b===btn));draw()});
async function archiveSummary(){
  try {
    const archive=await get('data/archives.json');
    const months=Object.values(archive.months||{}), days=months.flatMap(m=>Object.values(m.days||{}));
    const published=months.filter(m=>m.published).length;
    $('archive-summary').textContent=`${fmt(days.length)} verified archived UTC days · ${fmt(published)} published months · ${fmt(days.reduce((n,d)=>n+d.observations,0))} archived observations. The current monthly draft becomes publicly downloadable after month-end verification.`;
  } catch(e) { /* Preserve the explanatory fallback. */ }
}
refresh();archiveSummary();setInterval(()=>{refresh();archiveSummary()},60000);setInterval(()=>{if(index.collection_health)healthView()},30000);
