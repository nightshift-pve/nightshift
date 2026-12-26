// Below the night: the real interface as a stage with a camera, the receipt and the terminal.
'use strict';
{
const $=(s,e=document)=>e.querySelector(s),$$=(s,e=document)=>[...e.querySelectorAll(s)],calm=matchMedia('(prefers-reduced-motion:reduce)').matches,root=document.documentElement;
const lim=(x,a=0,b=1)=>x<a?a:x>b?b:x;
const head=$('header'),night=$('#night');
const top0=()=>head.classList.toggle('solid',scrollY>night.offsetTop+night.offsetHeight-90);addEventListener('scroll',top0,{passive:true});top0();

// ---------- The stage. The demo is the real page of Nightshift with a made-up cluster; it tells where its story happens
const show=$('#show'),stage=$('.stage',show),app=$('.app',show),frame=$('iframe',show),caps=$$('.cap',show),dots=$$('.dots button',show),AW=1480,AH=1240;
const PLAY=['night','windows','roll','round','software','home'],box={};let ready=false,chap=-1,playing='',w=0,h=0,small=false,hy=0,hh=1,raf=0,vis=false,last=0,want=null;
const cam={x:0,y:0,s:.5,r:0,vx:0,vy:0,vs:0,vr:0},whole=()=>({x:0,y:0,w:AW,h:AH});
function size(){w=innerWidth;h=stage.clientHeight;small=w<=900;hy=show.offsetTop;hh=show.offsetHeight-h;aim();kick()}
// Where the box should end up on the screen: beside the words, or below them on a phone
function aim(){const k=Math.max(0,chap),b=k===0||k===5?whole():box[PLAY[k]]||whole(),all=b.w===AW&&b.h===AH;let s,x,y,pan=0;
 if(all){s=small?.58:Math.min(w*.8/AW,h*.74/900);x=small?12:(w-AW*s)/2;y=small?h*.38:h*.3;if(small)pan=AW*s-w+24;if(k===5&&!small)y=h*.34}
 else{const l=small?12:w*.37,r=small?w-12:w*.955,t=small?h*.375:h*.125,d=small?h*.97:h*.93,W=(r-l)/b.w;s=lim(Math.min(W,(d-t)/b.h),Math.min(small?Math.max(W,.62):W,small?1:1.12),1.6);if(small)pan=k===4?0:Math.max(0,b.w*s-(r-l));const bw=b.w*s,bh=b.h*s;x=small?l-b.x*s:l+Math.max(0,(r-l-bw)/2)-b.x*s;y=(bh>d-t?t:t+(d-t-bh)/2)-b.y*s}
 want={x,y,s,pan}}
function tell(m){if(ready)frame.contentWindow.postMessage({nightshift:1,...m},'*')}
function chapter(k){if(k===chap)return;chap=k;caps.forEach((c,i)=>{c.classList.toggle('on',i===k);c.classList.toggle('was',i<k);c.inert=i!==k});dots.forEach((d,i)=>d.setAttribute('aria-current',i===k));stage.dataset.k=k;aim();story();kick()}
function story(){if(!ready||!vis||chap<0)return;const p=calm&&chap===0?'home':PLAY[chap];if(p===playing)return;playing=p;tell({play:p})}
addEventListener('message',e=>{const d=e.data;if(e.source!==frame.contentWindow||!d||d.nightshift!==1)return;if(d.ready){ready=true;app.classList.add('live');story()}if(d.box&&d.of){box[d.of]=d.box;aim();kick()}});
const step=(a,k,to,dt,e)=>{const f=26,g=10.2;a['v'+k]+=((to-a[k])*f-a['v'+k]*g)*dt;a[k]+=a['v'+k]*dt;return Math.abs(to-a[k])<e&&Math.abs(a['v'+k])<e*4};
function draw(now){raf=0;const dt=Math.min(.032,(now-last)/1000||.016);last=now;const p=lim((scrollY-hy)/hh),N=PLAY.length,f=p*N,k=Math.min(N-1,f|0);chapter(k);
 // Coming in: the screen stands up from lying down
 const inn=lim((scrollY-hy+h)/(h*1.05)),tilt=calm?0:(1-inn)**1.4*38,drift=calm||k===0||k===5?0:(f-k-.5)*-h*.05,u=lim((f-k-.12)/.76),pan=want.pan*u*u*(3-2*u);let still;
 if(calm){Object.assign(cam,want);cam.x-=pan;cam.r=0;still=true}
 else{const a=[step(cam,'s',want.s,dt,.0004),step(cam,'x',want.x-pan,dt,.12),step(cam,'y',want.y,dt,.12)];cam.r=tilt;still=a.every(Boolean)}
 app.style.transform=`translate3d(${cam.x}px,${cam.y+drift+(1-inn)*h*.1}px,0) scale(${cam.s})`+(cam.r>.05?` rotateX(${cam.r}deg)`:'');app.style.willChange=still?'auto':'transform';
 $('.bar',show).style.transform=`scaleX(${p})`;if(vis&&!still)kick()}
const kick=()=>{if(!raf&&vis)raf=requestAnimationFrame(draw)};
addEventListener('scroll',kick,{passive:true});let rw=0;addEventListener('resize',()=>{if(innerWidth===rw&&small)return;rw=innerWidth;size()});
const near=new IntersectionObserver(([e])=>{if(e.isIntersecting&&!frame.src){frame.src=frame.dataset.src;near.disconnect()}},{rootMargin:'180% 0px'});near.observe(show);
new IntersectionObserver(([e])=>{vis=e.isIntersecting;last=performance.now();if(vis){size();story();kick()}else if(playing){playing='';tell({stop:1})}},{rootMargin:'10% 0px'}).observe(show);
dots.forEach((d,i)=>d.onclick=()=>scrollTo({top:hy+hh*(i+.5)/PLAY.length,behavior:calm?'instant':'smooth'}));
size();Object.assign(cam,want);cam.s*=.9;

// ---------- Taking the controls: the same page, full size, in a window of its own
const dlg=$('#try');$$('[data-try]').forEach(b=>b.onclick=()=>{const f=document.createElement('iframe');f.title='Nightshift demo';f.src='demo.html#try';$('.fr',dlg).replaceChildren(f);dlg.showModal();f.focus()});
$('.close',dlg).onclick=()=>dlg.close();dlg.addEventListener('close',()=>$('.fr',dlg).replaceChildren());

// ---------- Things that come alive when they enter the screen
const seen=new IntersectionObserver(L=>{for(const e of L)if(e.isIntersecting){e.target.classList.add('in');seen.unobserve(e.target)}},{threshold:.25});$$('.rv').forEach(e=>seen.observe(e));
addEventListener('pointermove',e=>{const t=e.target.closest?.('.glow');if(!t)return;const r=t.getBoundingClientRect();t.style.setProperty('--mx',e.clientX-r.left+'px');t.style.setProperty('--my',e.clientY-r.top+'px')},{passive:true});
// The receipt prints while you scroll
const slip=$('.slip'),paper=$('.paper');function lower(){const H=innerHeight;if(slip){const r=slip.getBoundingClientRect();if(r.top<H&&r.bottom>0){const p=calm?1:lim((H*.86-r.top)/(H*.62));paper.style.setProperty('--out',Math.round(p*40)/40)}}}
addEventListener('scroll',lower,{passive:true});lower();
// The command types itself once; whoever copies gets all of it at any moment
const cmd=$('#cmd'),full=cmd.textContent;if(!calm){cmd.setAttribute('aria-label',full);new IntersectionObserver(([e],o)=>{if(!e.isIntersecting)return;o.disconnect();let i=0;const caret='\u2588',t=()=>{i=Math.min(full.length,i+2);cmd.textContent=full.slice(0,i)+(i<full.length?caret:'');if(i<full.length)setTimeout(t,16+(full[i-1]===' '?70:0));else $('.term').classList.add('done')};t()},{threshold:.7}).observe($('.term'))}else $('.term').classList.add('done');
$('#copy').onclick=async e=>{const b=e.currentTarget;try{await navigator.clipboard.writeText(full)}catch{const s=getSelection(),r=document.createRange();r.selectNodeContents(cmd);s.removeAllRanges();s.addRange(r);document.execCommand('copy');s.removeAllRanges()}b.textContent='Copied';dispatchEvent(new Event('begin'));setTimeout(()=>b.textContent='Copy',1800)};
window.__show={go:i=>{scrollTo({top:hy+hh*(i+.5)/PLAY.length,behavior:'instant'})},cam,box,get chap(){return chap},get ready(){return ready}};
}
