// Scroll, clock, words and the sections below the night.
'use strict';
{
const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)],calm=matchMedia('(prefers-reduced-motion:reduce)').matches,root=document.documentElement;
const{M,state,twin1,twin2,broken,todo,updates}=Night;root.classList.add('js');
let city=null;try{city=City($('#sky'),calm)}catch(e){console.warn(e)}const flat=()=>root.classList.add('flat');if(!city)flat();$('#sky').addEventListener('webglcontextlost',flat);

// ---------- Where are we in the night?
const steps=$$('.step'),cards=steps.map(s=>s.firstElementChild),CLOCK=[[0,-2],[1,0],[2,20],[3,40],[4,170],[5,220],[6,290],[7,455],[8,560]];let parts=[];
const measure=()=>{parts=steps.map((s,i)=>{const a=s.offsetTop;return[a,(steps[i+1]?steps[i+1].offsetTop:a+s.offsetHeight-innerHeight)-a]})};
const target=()=>{const y=scrollY;for(let i=0;i<parts.length;i++){const[a,h]=parts[i];if(y<a+h||i===parts.length-1)return i+clamp((y-a)/h)}return 0};
let T=0,lastC='',lastN='';const clock=$('#clock'),count=$('#count'),rail=$('#rail i');
function words(){const y=scrollY,h=innerHeight;parts.forEach(([a,l],i)=>{const b=a+l,c=cards[i],inn=i?span(y,a-h*.02,a+h*.24):1,outt=i===parts.length-1?0:span(y,b-h*.28,b-h*.02),o=Math.min(inn,1-outt);if(c._o===o)return;c._o=o;c.style.opacity=o;c.style.visibility=o<.01?'hidden':'';if(!calm)c.style.transform=`translateY(${(1-out(inn))*54-ease(outt)*46}px)`;});
 let i=0;while(i<CLOCK.length-2&&T>CLOCK[i+1][0])i++;const m=Math.round(lerp(CLOCK[i][1],CLOCK[i+1][1],span(T,CLOCK[i][0],CLOCK[i+1][0]))+22*60+1440)%1440,c=String(m/60|0).padStart(2,'0')+':'+String(m%60).padStart(2,'0');if(c!==lastC)clock.textContent=lastC=c;
 const st=M.map(x=>state(x,T)[0]),n=x=>st.filter(s=>s===x).length,left=n('wait')+n('busy')+n('bad')+n('fix'),txt=T<1.1?`${M.length} machines, 3 hosts`:T<1.8?'checking':left?`${M.length-left} of ${M.length} up to date`+(n('busy')?`, ${n('busy')} at work`:''):T<6?`all ${M.length} up to date`:T<6.97?`${M.length} of ${M.length} running`:`all ${M.length} up to date`;if(txt!==lastN)count.textContent=lastN=txt;
 rail.style.transform=`scaleY(${T/8})`}
$('#sum').innerHTML=[['machines updated',todo],['updates installed',updates],['repaired',1]].map(([a,b])=>`<div><dt>${a}</dt><dd>${b}</dd></div>`).join('');

// ---------- Labels that hang in the 3D scene
const tags=$$('#tags b');
function label(i,p,txt,k,a,dy=0){const e=tags[i],q=a>.01&&p&&city.project(p);if(!q){if(e._s){e._s='';e.style.opacity=0}return}if(e._t!==txt+k){e._t=txt+k;e.textContent=txt;e.className=k}const w=e.offsetWidth;e.style.opacity=a;e._s=1;e.style.transform=`translate(${clamp(q[0]-w/2,10,innerWidth-w-10)}px,${Math.max(q[1]+dy,innerWidth<=900&&innerHeight>=500?126:86)}px)`}
function labels(){const a4=span(T,4.06,4.2)*(1-span(T,4.94,5.03)),lo=m=>[m.s.p[0],m.s.p[1]-.42,m.s.p[2]+.1];
 if(a4>0){[twin1,twin2].forEach((m,i)=>{const s=state(m,T)[0];label(i,lo(m),m.name+({wait:m===twin2&&T>twin1.t0?' waits':' next',busy:' updating',ok:' is back'}[s]||''),{busy:'hot',ok:'good'}[s]||'wait',a4,8)});return}
 const a5=span(T,5.12,5.22)*(1-span(T,5.86,5.95)),[s,p]=state(broken,T),z=s==='bad'?'0x80073712':s==='fix'?p<.34?'reading the log':p<.74?'repairing components':'trying again':s==='ok'?'repaired, up to date':'updating';label(0,lo(broken),'files01  '+z,{bad:'bad',fix:'blue',ok:'good'}[s]||'hot',a5,10);
 const l6=T-6,a6=span(l6,.02,.07)*(1-span(l6,.96,1.02));label(1,[0,city.height[1]+3.1,1.9],l6<.33?'node-02 is being emptied':l6<.6?'node-02 restarts':l6<.69?'quorum, storage, services: fine':'welcome back',l6>=.6?'good':'hot',a6,-26)}

// ---------- The loop: only while the night is on screen, and lighter when the computer cannot keep up
let raf=0,vis=true,seeN=true,seeE=false,fin=false,rise=0,begun=0;const end=$('#end'),sky=$('#sky'),SHIFT=[[0,.9],[2.6,1.95],[3,3],[9,4],[11,4.95],[11.3,5.1],[13.6,5.95]];
let lastT=0,t0=performance.now(),slow=0,seenF=0,hov=null;const ptr={x:0,y:0};
function frame(now){raf=0;const t=(now-t0)/1000+.001,dt=now-lastT;lastT=now;const G=target();T=calm||!isFinite(T)?G:Math.abs(G-T)<.0003?G:lerp(T,G,1-Math.exp(-Math.min(dt,100)/130));
 if(fin){const g=clamp(1-(end.getBoundingClientRect().bottom-innerHeight)/(innerHeight*.9));rise=calm?1:lerp(rise,g,1-Math.exp(-Math.min(dt,100)/320));
  let f=.6;if(begun){const s=calm?99:(now-begun)/1000;let i=0;while(i<SHIFT.length-2&&s>SHIFT[i+1][0])i++;f=lerp(SHIFT[i][1],SHIFT[i+1][1],span(s,SHIFT[i][0],SHIFT[i+1][0]))}
  city.draw(f,t,ptr,null,{k:rise})}
 if(city){if(!fin){city.draw(T,t,ptr,hov);labels()}if(!calm&&dt<200&&++seenF>30){slow=slow*.96+(dt>24?1:0)*.04;if(slow>.6&&seenF>90){slow=0;seenF=0;if(!city.slower())slow=-99}}}
 words();if(city&&!calm&&T<6&&Math.random()<.0014)city.shoot(innerWidth*(.45+Math.random()*.5),innerHeight*(.1+Math.random()*.2),t);
 if(vis&&(!calm||T!==G))raf=requestAnimationFrame(frame)}
const kick=()=>{if(!raf&&vis)raf=requestAnimationFrame(frame)};
measure();T=target();kick();addEventListener('load',()=>{measure();kick()});
let rw=innerWidth,rh=innerHeight;addEventListener('resize',()=>{if(innerWidth===rw&&Math.abs(innerHeight-rh)<140&&innerWidth<=900)return;rw=innerWidth;rh=innerHeight;measure();city?.size();kick()});addEventListener('scroll',kick,{passive:true});
const seen=new IntersectionObserver(L=>{for(const e of L)e.target===end?seeE=e.isIntersecting:seeN=e.isIntersecting;vis=seeN||seeE&&!!city;const f=!!city&&seeE&&!seeN;
 if(f!==fin&&(f||seeN)){fin=f;(f?$('#dusk'):$('#stage')).prepend(sky);if(f)rise=0}lastT=performance.now();seenF=0;kick()});seen.observe($('#night'));seen.observe(end);
addEventListener('begin',()=>{begun=performance.now();kick()});end.addEventListener('pointermove',e=>{if(e.pointerType==='touch')return;ptr.x=(e.clientX/innerWidth-.5)*2;ptr.y=(e.clientY/innerHeight-.5)*2});
document.addEventListener('visibilitychange',()=>{lastT=performance.now();seenF=0;kick()});

// ---------- Point at a window, click for a shooting star
const night=$('#night'),tip=$('#tip');
if(city){
night.addEventListener('pointermove',e=>{if(e.pointerType==='touch')return;ptr.x=(e.clientX/innerWidth-.5)*2;ptr.y=(e.clientY/innerHeight-.5)*2;const y=e.clientY-$('#stage').getBoundingClientRect().top;hov=T>4.95&&T<6?null:city.pick(e.clientX,y);tip.hidden=!hov;if(hov){const s=state(hov,T)[0],p=city.where(hov),q=city.project([p[0],p[1]+.45,p[2]]);tip.innerHTML=`${hov.name}<small>${hov.os}, ${{new:'not checked yet',wait:hov.up+(hov.up===1?' update waiting':' updates waiting'),busy:'updating',ok:'up to date',bad:'update failed',fix:'being repaired'}[s]}</small>`;tip.style.transform=`translate(${clamp(q[0]-tip.offsetWidth/2,8,innerWidth-tip.offsetWidth-8)}px,${Math.max(80,q[1]-tip.offsetHeight-8)}px)`}kick()});
night.addEventListener('pointerleave',()=>{hov=null;tip.hidden=true;ptr.x=ptr.y=0});
night.addEventListener('click',e=>{if(calm||T>6.6||e.target.closest('a'))return;city.shoot(e.clientX,e.clientY,(performance.now()-t0)/1000)});}

window.__night={set:x=>{const i=Math.min(parts.length-1,x|0),[a,h]=parts[i];scrollTo({top:a+(x-i)*h,behavior:'instant'});T=x},get T(){return T},city};
}
