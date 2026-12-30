const $=s=>document.querySelector(s),css=n=>getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
let TZ='Africa/Johannesburg',S=null,hoursShown=24,charts={},lastEvent=0;
const fmt=(ts,o)=>new Intl.DateTimeFormat('en-ZA',{timeZone:TZ,hourCycle:'h23',...o}).format(new Date(ts*1000));
const clock=t=>fmt(t,{hour:'2-digit',minute:'2-digit'}),when=t=>fmt(t,{weekday:'short',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'});
const n=(v,d=1)=>v==null?'–':v.toLocaleString('en-ZA',{minimumFractionDigits:d,maximumFractionDigits:d}).replace(',', '.');
const rand=k=>S.settings.tariff&&k!=null?'R'+n(k*S.settings.tariff,2):'';
const span=s=>s<90?'just now':s<5400?Math.round(s/60)+' min':s<172800?Math.round(s/3600)+' hours':Math.round(s/86400)+' days';
async function api(p,o={}){const r=await fetch(p,{...o,headers:{'X-EnergyVision':'1',...(o.body?{'Content-Type':'application/json'}:{})}});
  if(r.status===401){location.replace('/login');throw Error('signed out')}
  if(!r.ok)throw Error((await r.json().catch(()=>({}))).detail||'Something went wrong');return r}
const INFO='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.1"/></svg>',WARN='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"><path d="M12 3 2 20h20zM12 10v4M12 17v.1"/></svg>',TICK='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/></svg>';

// The balance, drawn as the meter's own seven-segment digits.
const SEG={0:'abcdef',1:'bc',2:'abged',3:'abgcd',4:'fgbc',5:'afgcd',6:'afgedc',7:'abc',8:'abcdefg',9:'abcdfg'},
P={a:'M6 2h32l-6 7H12z',b:'M40 4v34l-4 3-4-4V11z',c:'M40 80V46l-4-3-4 4v26z',d:'M6 82h32l-6-7H12z',e:'M4 80V46l4-3 4 4v26z',f:'M4 4v34l4 3 4-4V11z',g:'M10 42l4-4h16l4 4-4 4H14z'};
function lcd(v){let x=0,o='';const t=v==null?'---.-':v.toFixed(1);
  for(const c of t){if(c==='.'){o+=`<rect x="${x-3}" y="74" width="9" height="9" rx="1"/>`;x+=12;continue}
    o+=`<g transform="translate(${x})">`+Object.keys(P).map(k=>`<path d="${P[k]}" opacity="${(c==='-'?k==='g':SEG[c].includes(k))?1:.07}"/>`).join('')+'</g>';x+=50}
  const s=$('#lcd');s.setAttribute('viewBox',`0 0 ${x-4} 86`);s.setAttribute('aria-label',t+' kilowatt hours');s.style.fill='currentColor';s.innerHTML=o}

Chart.defaults.font.family='system-ui,"Segoe UI",Roboto,sans-serif';Chart.defaults.color=css('--ink2');Chart.defaults.animation=matchMedia('(prefers-reduced-motion:reduce)').matches?false:{duration:500};
Chart.register({id:'limits',beforeDatasetsDraw(c,_,o){if(!o.lines)return;const{ctx,chartArea:a,scales:{y}}=c;ctx.save();ctx.font='12px '+Chart.defaults.font.family;
  for(const[v,t]of o.lines){const p=y.getPixelForValue(v);if(p<a.top||p>a.bottom)continue;ctx.strokeStyle=css('--ink2');ctx.lineWidth=1.5;ctx.setLineDash([6,4]);ctx.beginPath();ctx.moveTo(a.left,p);ctx.lineTo(a.right,p);ctx.stroke();ctx.fillStyle=css('--ink2');ctx.textAlign='left';ctx.fillText(t,a.left+6,p-5)}ctx.restore()}});
const grid=()=>({color:'#242c34',drawTicks:false}),BLUE=css('--series'),ORANGE=css('--series2');
function chart(id,type,data,opt={},empty=''){const c=$('#'+id),box=c.parentElement;box.querySelector('.empty')?.remove();c.style.visibility=empty?'hidden':'';if(empty){box.append(el('div','empty',empty));return}
  const o={responsive:true,maintainAspectRatio:false,interaction:{mode:'index',intersect:false},scales:{x:{grid:{display:false},border:{color:'#39434e'},ticks:{maxRotation:0,autoSkipPadding:14}},y:{beginAtZero:true,grid:grid(),border:{display:false},ticks:{maxTicksLimit:6,padding:8}}},
    plugins:{legend:{display:false},tooltip:{backgroundColor:'#242c35',borderColor:'#46525e',borderWidth:1,padding:10,displayColors:false}}};
  const merge=(a,b)=>{for(const k in b)a[k]=b[k]&&typeof b[k]==='object'&&!Array.isArray(b[k])&&a[k]?merge(a[k],b[k]):b[k];return a};
  merge(o,opt);if(charts[id]){charts[id].data=data;charts[id].options=o;charts[id].update('none')}else charts[id]=new Chart(c,{type,data,options:o})}
const bar=(d,c=BLUE)=>({data:d,backgroundColor:c,borderRadius:{topLeft:4,topRight:4},maxBarThickness:24,categoryPercentage:.92,barPercentage:.88});
const kwh=(f)=>({plugins:{tooltip:{callbacks:{label:f||(i=>n(i.parsed.y,2)+' kWh '+rand(i.parsed.y))}}}});
function table(box,head,rows){const t=el('table'),h=el('tr');head.forEach(x=>h.append(el('th','',x)));t.append(h);rows.forEach(r=>{const w=el('tr');r.forEach(x=>w.append(el('td','',x)));t.append(w)});$(box).replaceChildren(rows.length?t:el('p','sub','Nothing yet.'))}

function drawHours(){const h=S.hours.filter(x=>x.ts>S.now-hoursShown*3600);
  chart('c-hours','bar',{labels:h.map(x=>hoursShown>24?fmt(x.ts,{weekday:'short',hour:'2-digit',minute:'2-digit'}):clock(x.ts)),datasets:[bar(h.map(x=>x.kwh),h.map(x=>x.est?BLUE+'66':BLUE))]},
    {plugins:{tooltip:{callbacks:{title:i=>{const x=h[i[0].dataIndex];return fmt(x.ts,{weekday:'short',day:'numeric',month:'short'})+' '+clock(x.ts)+' to '+clock(x.ts+3600)},label:i=>n(i.parsed.y,2)+' kWh '+rand(i.parsed.y)+(h[i.dataIndex].est?' (estimate)':'')}}}},h.length?'':'The first bar appears after the meter drops by 0.1 kWh.');
  table('#t-hours',['Hour','kWh used'],[...h].reverse().map(x=>[when(x.ts),n(x.kwh,2)+(x.est?' (estimate)':'')]))}

function projections(){const p=S.projection,box=$('#proj');if(!p){box.className='';box.replaceChildren();return}box.className='proj';
  const c=(a,b,d)=>{const e=el('div');e.append(el('span','',a),el('b','',b),el('small','',d));return e},top=Math.max(p.today,p.typical_day,.1);
  const t=el('div','track');for(const[k,v]of[['exp',p.today],['',S.today]]){const i=el('i',k);i.style.width=Math.min(100,v/top*100)+'%';t.append(i)}
  box.replaceChildren(t,el('div','key',`${n(S.today)} kWh used today, heading for about ${n(p.today)} by midnight. A typical day is ${n(p.typical_day)}.`),
    c('Next 7 days',n(p.week_total)+' kWh',rand(p.week_total)||`${n(p.week.at(-1).left)} kWh left after that`),c('This month',n(p.month)+' kWh',rand(p.month)||'expected, counted from '+dayName(p.month_from,{day:'numeric',month:'short'})),
    c('To last 30 days',p.buy30?'Buy '+n(p.buy30,0)+' kWh':'You have enough',(p.rough?'rough until 3 full days are in':rand(p.buy30))||`${n(p.next30,0)} kWh needed`))}
const dayName=(d,o)=>new Date(d+'T12:00').toLocaleDateString('en-ZA',o||{weekday:'long',day:'numeric',month:'long'});
let picked=null;
function drawDay(){const key=t=>fmt(t,{year:'numeric',month:'2-digit',day:'2-digit'}).replaceAll('/','-'),list=S.days.map(d=>d.day);if(!list.includes(picked))picked=list.at(-1);
  const i=list.indexOf(picked),d=S.days[i],now=i===list.length-1,H=Array(24).fill(null),E=Array(24).fill(false);for(const h of S.hours)if(key(h.ts)===picked){const k=+fmt(h.ts,{hour:'2-digit'});H[k]=h.kwh;E[k]=h.est}
  $('#day-name').textContent=now?'Today':i===list.length-2?'Yesterday':dayName(picked,{weekday:'short',day:'numeric',month:'short'});$('#day-sub').textContent=dayName(picked)+(d.partial&&!now?', watched for part of the day':'');$('#day-prev').disabled=i<=0;$('#day-next').disabled=now;
  const next=now&&S.forecast.ready?Object.fromEntries(S.forecast.hours.filter(x=>key(x.ts)===picked).map(x=>[+fmt(x.ts,{hour:'2-digit'}),x.kwh])):{},V=H.map((v,k)=>v??next[k]??null);
  chart('c-day','bar',{labels:H.map((_,k)=>String(k).padStart(2,'0')+':00'),datasets:[{label:'Average',type:'line',data:S.profile,borderColor:ORANGE,borderWidth:2,pointRadius:0,tension:.3,spanGaps:true},{label:now?'Today (faded: expected)':'This day',...bar(V,V.map((_,k)=>H[k]==null||E[k]?BLUE+'66':BLUE))}]},
    {plugins:{legend:{display:true,position:'bottom',labels:{boxWidth:18,boxHeight:4}},tooltip:{displayColors:true,callbacks:{label:x=>x.dataset.label+': '+n(x.parsed.y,2)+' kWh'}}}},V.some(x=>x!=null)?'':'No readings for this day.');
  const got=H.map((v,k)=>[v,k]).filter(x=>x[0]!=null),peak=got.reduce((a,x)=>x[0]>(a?.[0]??-1)?x:a,null),avg=S.projection?.typical_day,F=[['Used',n(d.used,1)+' kWh'],['Cost',rand(d.used)||'Set a price in Settings'],['Busiest hour',peak&&peak[0]>0?String(peak[1]).padStart(2,'0')+':00, '+n(peak[0],2)+' kWh':'–'],['Against a typical day',avg&&!d.partial?(d.used>=avg?'+':'')+Math.round((d.used/avg-1)*100)+'%':'–'],['Topped up',d.added?n(d.added)+' kWh':'None']];
  if(now&&S.projection)F.splice(1,0,['Expected by midnight',n(S.projection.today)+' kWh']);
  $('#day-facts').replaceChildren(...F.map(f=>{const e=el('div');e.append(el('span','',f[0]),el('b','',f[1]));return e}));
  const P=[['Night, 00 to 06',0,6],['Morning, 06 to 12',6,12],['Afternoon, 12 to 18',12,18],['Evening, 18 to 24',18,24]].map(([t,a,b])=>[t,H.slice(a,b).reduce((x,y)=>x+(y||0),0)]),m=Math.max(.01,...P.map(x=>x[1]));
  $('#parts').replaceChildren(...P.map(([t,v])=>{const e=el('div','part'),r=el('div'),p=el('p'),b=el('i');r.append(el('span','',t),el('b','',n(v,1)+' kWh'));b.style.width=v/m*100+'%';p.append(b);e.append(r,p);return e}))}

function draw(){const s=S,b=s.balance;TZ=s.timezone;lcd(b);
  const age=s.camera?s.now-s.camera.ts:null,ok=s.demo||(s.camera&&s.camera.ok&&age<600);
  $('#dot').className='dot '+(ok?'on':'off');$('#state').textContent=s.demo?'Demo with made-up data':!s.camera?'Waiting for the first photo':ok?(s.away?'Camera cannot see the meter since '+clock(s.away.since):s.problem?'Photo taken, but: '+s.problem:'Live'):'Camera offline';
  $('#unseen').textContent=s.unseen||'';
  const B=$('#banner');B.className='';B.replaceChildren();
  if(b!=null&&s.level!=='ok'){B.className='banner '+s.level;B.innerHTML=WARN;const d=el('div');d.append(el('b','',{warning:'Must top up!',emergency:'EMERGENCY: top up today!',critical:'CRITICAL: top up now!'}[s.level]),el('span','',`${n(b)} kWh left, below your ${{warning:s.settings.warn_kwh,emergency:s.settings.emergency_kwh,critical:s.settings.critical_kwh}[s.level]} kWh limit.`));B.append(d)}
  if(b==null){$('#until').textContent='Waiting for the first confirmed reading.';return}
  $('#read-at').textContent=`Read ${s.now-s.read_at<90?'just now':span(s.now-s.read_at)+' ago'}, at ${clock(s.read_at)}`;
  $('#conf').textContent=`Reading confidence ${Math.round(s.confidence*100)}%`;
  $('#until').textContent=s.eta.empty?`At this rate it runs out ${when(s.eta.empty)}, in about ${span(s.eta.empty-s.now)}.`:'Learning your usage. A forecast appears after about an hour.';
  $('#steps').replaceChildren(...[['warn','Top up',s.settings.warn_kwh],['emergency','Emergency',s.settings.emergency_kwh],['critical','Critical',s.settings.critical_kwh]].map(([k,t,v])=>{const d=el('div','',`${t} (${v} kWh)`);d.prepend(el('b','',b<v?'Reached':s.eta[k]?when(s.eta[k]):'–'));return d}));
  const per=(k,t,big)=>{const d=el('div',big?'big':'');d.append(el('span','',t),el('b','',k==null?'–':n(k,2)+(big?' kWh per hour':' kWh')));if(big&&k!=null&&rand(k))d.append(el('small','',rand(k)+' per hour'));return d};
  $('#rate').replaceChildren(per(s.power_kw,'Using now',1),per(s.this_hour,'This hour so far'),per(s.last_hour,'Last hour'),per(s.avg_kw,'Average hour'));
  const diff=s.yesterday_same_time?Math.round((s.today/s.yesterday_same_time-1)*100):null,T=[
    ['Last 24 hours',n(s.last24)+' kWh',rand(s.last24)||'total'],['Today',n(s.today)+' kWh',rand(s.today)||(diff==null?'since midnight':`${diff>0?'+':''}${diff}% against yesterday`)],['Yesterday',n(s.yesterday)+' kWh',rand(s.yesterday)||'full day'],
    ['Last 7 days',n(s.last7)+' kWh',rand(s.last7)||'total'],['This month',n(s.month)+' kWh',rand(s.month)||`${n(s.added_month)} kWh topped up`],['Average day',n(s.avg_day)+' kWh',s.avg_day_estimated?'estimate so far':'full days only'],
    ['Overnight use',s.base_kw==null?'–':n(s.base_kw,2)+' kW','midnight to 05:00'],['Busiest hour',s.peak_hour?n(s.peak_hour.kwh,2)+' kWh':'–',s.peak_hour?when(s.peak_hour.ts):'']];
  $('#tiles').replaceChildren(...T.map(t=>{const d=el('div');d.append(el('span','',t[0]),el('b','',t[1]),el('small','',t[2]));return d}));
  drawHours();
  projections();drawDay();
  const g=s.surge;$('#surge').textContent=g?.active?`Much higher than normal since ${clock(g.since)}: ${n(g.kw,2)} kW, usually ${n(g.normal,2)} kW`:g?`Normal for this time is about ${n(g.normal,2)} kW${s.trend?', and use is '+s.trend:''}`:'From how fast the balance falls. Learning what is normal for you.';
  $('#surge').className='sub'+(g?.active?' t-warning':'');
  chart('c-kw','line',{labels:s.demand.map(x=>clock(x.ts)),datasets:[{label:'Your use',data:s.demand.map(x=>x.kw),borderColor:BLUE,backgroundColor:BLUE+'1a',fill:true,borderWidth:2,pointRadius:0,tension:.25},...(s.normal?[{label:'Normal for the hour',data:s.demand.map(x=>s.normal[+fmt(x.ts,{hour:'2-digit'})]),borderColor:ORANGE,borderWidth:2,pointRadius:0,stepped:true}]:[])]},
    {scales:{y:{title:{display:true,text:'kW'}}},plugins:{legend:{display:!!s.normal,position:'bottom',labels:{boxWidth:18,boxHeight:2}},tooltip:{displayColors:true,callbacks:{label:i=>i.dataset.label+': '+n(i.parsed.y,2)+' kW'}}}},s.demand.length?'':'Appears after the first 0.1 kWh step.');
  const f=s.forecast;$('#fc-sub').textContent=f.ready?`${n(f.hours.reduce((a,x)=>a+x.kwh,0))} kWh expected. Usually off by ${n(f.error,2)} kWh per hour (${f.used}, tested on ${f.tested_on} hours).`:'Expected kWh per hour';
  chart('c-fc','bar',f.ready?{labels:f.hours.map(x=>clock(x.ts)),datasets:[bar(f.hours.map(x=>x.kwh),BLUE+'99')]}:{},kwh(),f.ready?'':`The model needs 3 days of readings. It has ${f.have} of ${f.need} hours.`);
  const L=s.line.filter(p=>p.ts>s.now-14*86400).map(p=>({x:p.ts,y:p.kwh})),end=s.eta.empty?Math.min(s.eta.empty,s.now+14*86400):null,F=end?[{x:s.now,y:b},{x:end,y:Math.max(0,b-(s.avg_kw*(end-s.now)/3600))}]:[];
  chart('c-line','line',{datasets:[{label:'Balance',data:L,borderColor:BLUE,backgroundColor:BLUE+'1a',fill:true,borderWidth:2,pointRadius:0,pointHoverRadius:5,stepped:L.length<60},{label:'Forecast',data:F,borderColor:BLUE,borderDash:[6,5],borderWidth:2,pointRadius:0}]},
    {interaction:{mode:'nearest',axis:'x',intersect:false},scales:{x:{type:'linear',min:L[0]?.x,max:end||s.now,ticks:{maxTicksLimit:6,callback:v=>(end||s.now)-(L[0]?.x||0)>172800?fmt(v,{day:'numeric',month:'short'}):fmt(v,{weekday:'short',hour:'2-digit',minute:'2-digit'})}}},
     plugins:{limits:{lines:[[s.settings.warn_kwh,'Top up '+s.settings.warn_kwh],[s.settings.emergency_kwh,'Emergency '+s.settings.emergency_kwh],[s.settings.critical_kwh,'Critical '+s.settings.critical_kwh]]},tooltip:{callbacks:{title:i=>when(i[0].parsed.x),label:i=>i.dataset.label+': '+n(i.parsed.y)+' kWh'}}}});
  const half=Array.from({length:49},(_,i)=>`${String(i>>1).padStart(2,'0')}:${i%2?'30':'00'}`);
  chart('c-cmp','line',{labels:half,datasets:[{label:'Today',data:s.today_curve,borderColor:BLUE,borderWidth:2,pointRadius:0},{label:'Yesterday',data:s.yesterday_curve,borderColor:ORANGE,borderWidth:2,pointRadius:0}]},{plugins:{legend:{display:true,position:'bottom',labels:{boxWidth:18,boxHeight:2}},tooltip:{displayColors:true,callbacks:{label:i=>i.dataset.label+': '+n(i.parsed.y,2)+' kWh'}}}});
  const W=(s.projection?.week||[]).map(w=>({day:w.day,used:w.kwh,next:true})),D=[...s.days.slice(-30),...W],dl=d=>new Date(d+'T12:00').toLocaleDateString('en-ZA',{day:'numeric',month:'short'});
  chart('c-days','bar',{labels:D.map(d=>dl(d.day)),datasets:[bar(D.map(d=>d.used),D.map(d=>d.partial||d.next?BLUE+'66':BLUE))]},kwh(i=>n(i.parsed.y,2)+' kWh '+rand(i.parsed.y)+(D[i.dataIndex].next?' (projected)':D[i.dataIndex].partial?' (part of a day)':'')));
  table('#t-days',['Day','Used','Topped up'],[...s.days].reverse().map(d=>[d.day,n(d.used,2)+(d.partial?' (part)':''),d.added?n(d.added):'']));
  const known=s.profile.some(x=>x!=null);chart('c-profile','bar',{labels:s.profile.map((_,i)=>String(i).padStart(2,'0')),datasets:[bar(s.profile)]},kwh(),known?'':'Needs one full hour of readings.');
  chart('c-week','bar',{labels:['Mon','Tue','Wed','Thu','Fri','Sat','Sun'],datasets:[bar(s.weekdays)]},kwh(),s.weekdays.some(x=>x!=null)?'':'Needs one full day of readings.');
  heat();table('#topups',['When','Added','Balance after'],[...s.topups].reverse().map(t=>[when(t.ts),n(t.kwh)+' kWh',n(t.after)+' kWh']))}

function heat(){const H=$('#heat'),m={},days=[];for(const h of S.hours){const d=fmt(h.ts,{day:'2-digit',month:'short'}),k=+fmt(h.ts,{hour:'2-digit'});if(!m[d]){m[d]={};days.push(d)}m[d][k]=h.kwh}
  const top=Math.max(.1,...S.hours.map(h=>h.kwh)),R=['#0e3d7e','#0f4a96','#1757ac','#1b64be','#2370cd','#257de0','#338ced','#519ced','#6aabf1','#84b9f3','#9dc8f7','#b6d5f8','#cce3fd'],o=[el('span')];
  for(let i=0;i<24;i++)o.push(el('span','',i%6?'':String(i).padStart(2,'0')));
  for(const d of days.slice(-10)){o.push(el('span','',d));for(let i=0;i<24;i++){const v=m[d][i],c=el('i');if(v!=null){c.style.background=R[Math.min(12,Math.floor(v/top*12.99))];c.title=`${d} ${String(i).padStart(2,'0')}:00: ${n(v,2)} kWh`}else c.title=`${d} ${String(i).padStart(2,'0')}:00: no data`;o.push(c)}}
  H.replaceChildren(...o);$('#heat-max').textContent=n(top,2)+' kWh'}

async function events(){const E=await(await api('/api/events?limit=60')).json(),box=$('#events');if(E[0]?.id===lastEvent&&box.children.length)return;lastEvent=E[0]?.id||0;
  box.replaceChildren(...(E.length?E.map(e=>{const r=el('div','event'),d=el('div'),ic=el('span','t-'+e.severity);ic.innerHTML=e.severity==='good'?TICK:e.severity==='info'?INFO:WARN;d.append(el('b','',e.title),el('p','',e.body),el('time','',when(e.ts)));
    if(e.photo_after){const p=el('div','pics');for(const[k,t]of[[e.photo_before,'Before'],[e.photo_after,'After']])if(k){const i=el('img');i.src='/api/photo/'+k;i.alt=t;i.title=t;i.loading='lazy';p.append(i)}d.append(p)}r.append(ic,d);return r}):[el('p','sub','No alerts yet.')]))}

async function camera(){const{history:h,status:s}=await(await api('/api/camera')).json(),g=h.filter(x=>x.ok),c=S.camera_day,r=S.reads_day,l=g.at(-1);
  $('#cam-sub').textContent=c.n?`${c.ok||0} of ${c.n} photos arrived in the last 24 hours, ${r.ok||0} of ${r.n} were read and accepted.`:'';
  $('#facts').replaceChildren(...(l?[['Battery',l.battery+'%'+(l.charging?', charging':', NOT charging')],['Temperature',n(l.temp)+' °C'],['Wi-Fi',l.rssi+' dBm, '+(l.rssi>-60?'strong':l.rssi>-75?'fair':l.rssi>-85?'weak':'very weak')],['App restarts',String(s.camera?.restarts??'–')],['Running for',s.uptime_s?span(s.uptime_s):'–']]:[]).map(f=>{const d=el('div');d.append(el('span','',f[0]),el('b','',f[1]));return d}));
  for(const[id,k,z]of[['c-temp','temp',0],['c-rssi','rssi',0],['c-sec','seconds',1]])chart(id,'line',{labels:g.map(x=>clock(x.ts)),datasets:[{data:g.map(x=>x[k]),borderColor:BLUE,borderWidth:2,pointRadius:0}]},{scales:{x:{ticks:{maxTicksLimit:4}},y:{beginAtZero:!!z,grace:'10%',ticks:{maxTicksLimit:4}}}},g.length?'':'No data yet.')}

let live=false,photoAt=0;
function photo(force){if(live||!S||(!force&&S.camera?.ts===photoAt))return;photoAt=S.camera?.ts;const q='?t='+(photoAt||0);$('#photo').src='/api/photo'+q;$('#crop').src='/api/photo?crop=1&'+q.slice(1)}
async function refresh(){try{S=await(await api('/api/summary')).json();draw();photo();await Promise.all([events(),camera()])}catch(e){if(e.message!=='signed out'){$('#dot').className='dot off';$('#state').textContent='No connection to the server';console.error(e)}}}
$('#range').onclick=e=>{const b=e.target.closest('button');if(!b)return;hoursShown=+b.dataset.h;document.querySelectorAll('#range button').forEach(x=>x.setAttribute('aria-pressed',x===b));if(S?.balance!=null)drawHours()};
for(const[b,d]of[['#day-prev',-1],['#day-next',1]])$(b).onclick=()=>{const l=S.days.map(x=>x.day);picked=l[l.indexOf(picked)+d];drawDay()};
$('#seen').onclick=async()=>{await api('/api/events/seen',{method:'POST'});refresh()};
$('#snap').onclick=async e=>{const b=e.target;b.disabled=true;b.textContent='Taking photo…';try{const r=await api('/api/photo',{method:'POST'});if(live)stop();$('#photo').src=URL.createObjectURL(await r.blob());b.textContent='Take photo now';setTimeout(refresh,6000)}catch(x){b.textContent=x.message}b.disabled=false};
let run=0;function stop(msg){run++;live=false;$('#live').textContent=msg||'Live video';photo(true)}
// Ask for the newest frame only after the last one is on screen, so the video never falls behind.
async function play(){const me=++run,end=Date.now()+120000,img=$('#photo');let after=-1,old;live=true;$('#live').textContent='Connecting…';
  try{while(run===me&&Date.now()<end&&!document.hidden){const r=await api('/api/live?after='+after);after=r.headers.get('X-Frame');const u=URL.createObjectURL(await r.blob());if(run!==me){URL.revokeObjectURL(u);break}
      img.src=u;await img.decode().catch(()=>{});if(old)URL.revokeObjectURL(old);old=u;$('#live').textContent='Stop video'}
    if(run===me)stop()}catch(e){if(run===me)stop('Video stopped. Try again')}finally{if(old)setTimeout(()=>URL.revokeObjectURL(old),1000)}}
$('#live').onclick=()=>live?stop():play();
const dlg=$('#settings'),form=dlg.querySelector('form');
$('#open-settings').onclick=()=>{if(!S)return;form.querySelector('.err').textContent='';for(const i of form.querySelectorAll('input'))if(i.type==='checkbox')i.checked=!!S.settings[i.name];else i.value=S.settings[i.name];dlg.showModal()};
form.onsubmit=async e=>{if(e.submitter?.value!=='save')return;e.preventDefault();const o={};for(const i of form.querySelectorAll('input'))o[i.name]=i.type==='checkbox'?+i.checked:+i.value;try{await api('/api/settings',{method:'POST',body:JSON.stringify(o)});dlg.close();refresh()}catch(x){form.querySelector('.err').textContent=x.message}};
$('#test').onclick=async()=>{try{await api('/api/test-alert',{method:'POST'});dlg.close();refresh()}catch(x){form.querySelector('.err').textContent=x.message}};
$('#logout').onclick=$('#logout2').onclick=async()=>{await api('/api/logout',{method:'POST'});location.replace('/login')};
lcd(null);refresh();setInterval(()=>{if(!document.hidden)refresh()},5000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()});
// Fetch reports first, so "no readings yet" shows here instead of on an empty page. The Android app needs the plain link.
if(!/; wv\)/.test(navigator.userAgent))for(const a of document.querySelectorAll('a[href^="/api/report/"]'))a.onclick=async e=>{e.preventDefault();const err=$('#rep-err');err.textContent='';try{const r=await api(a.getAttribute('href')),l=el('a');l.href=URL.createObjectURL(await r.blob());l.download=/filename="([^"]+)"/.exec(r.headers.get('Content-Disposition'))?.[1]||'electricity.pdf';l.click();setTimeout(()=>URL.revokeObjectURL(l.href),10000)}catch(x){err.textContent=x.message}};
