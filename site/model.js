// The cluster of the story: three hosts, one window per machine. Everything is a function of T, the place in the night (0 to 8), so scrolling back rewinds it.
'use strict';
const clamp=(x,a=0,b=1)=>x<a?a:x>b?b:x,lerp=(a,b,t)=>a+(b-a)*t,span=(x,a,b)=>clamp((x-a)/(b-a)),ease=t=>t<.5?4*t*t*t:1-(2-2*t)**3/2,out=t=>1-(1-t)**3,soft=t=>t*t*(3-2*t);
const Night=(()=>{
let seed=7;const rnd=()=>{seed=(seed*16807)%2147483647;return seed/2147483647};
const ROWS=[9,11,8],SLOTS=[],M=[];
ROWS.forEach((n,h)=>{for(let r=0;r<n;r++)for(let c=0;c<3;c++)SLOTS.push({h,r,c,m:null,p:[(h-1)*5.6+(c-1)*1.32,(n-1-r)*1.02+1.35,2.26]})});
const KIND=[['web','Debian 13'],['db','Ubuntu 24.04'],['mail','Debian 12'],['app','Alpine 3.22'],['cache','Debian 13'],['files','Windows Server 2022'],['git','Ubuntu 24.04'],['monitor','Debian 12'],['build','Ubuntu 26.04'],['print','Windows Server 2025'],['wiki','Alpine 3.22'],['home','Home Assistant OS']],used={files:1};
const at=(h,r,c)=>SLOTS.find(s=>s.h===h&&s.r===r&&s.c===c);
const put=(s,name,os,x={})=>{const m={name,os,s,up:0,ph:rnd(),...x};s.m=m;M.push(m);return m};
const twin1=put(at(0,3,2),'dns01','Debian 13',{up:9,t0:4.24,t1:4.5}),twin2=put(at(2,2,0),'dns02','Debian 13',{up:9,t0:4.62,t1:4.88});
const broken=put(at(0,5,1),'files01','Windows Server 2022',{up:3,t0:5.1,t1:5.8,bad:1});
[17,18,14].forEach((n,h)=>{const free=SLOTS.filter(s=>s.h===h&&!s.m);let have=M.filter(m=>m.s.h===h).length;while(have++<n){const s=free.splice(rnd()*free.length|0,1)[0],k=KIND[rnd()*KIND.length|0];used[k[0]]=(used[k[0]]||0)+1;put(s,k[0]+String(used[k[0]]).padStart(2,'0'),k[1],{up:rnd()<.68?1+(rnd()**2*40|0):0})}});
const lanes=[[],[],[]];M.filter(m=>m.up&&!m.t0).forEach(m=>lanes[m.s.h].push(m));
lanes.forEach(L=>L.forEach((m,i)=>{const w=.94/Math.ceil(L.length/2);m.t0=3.03+(i>>1)*w+(i&1)*w*.45;m.t1=m.t0+w*1.02}));
const free=[0,2].flatMap(h=>SLOTS.filter(s=>s.h===h&&!s.m)),go=M.filter(m=>m.s.h===1).sort((a,b)=>a.s.r-b.s.r||a.s.c-b.s.c);
go.forEach((m,i)=>{m.to=free.splice((i*7)%free.length,1)[0];m.f0=6.07+i*.0135;m.f1=m.f0+.13;m.b0=6.7+i*.0125;m.b1=m.b0+.13});
// What a machine is doing at time T: [state, progress]
const seen=m=>1.12+.62*(m.s.r+.5)/11;
const state=(m,T)=>{if(!m.up)return['ok',1];if(T<seen(m))return['new',0];if(T<m.t0)return['wait',0];if(T>=m.t1)return['ok',1];const p=(T-m.t0)/(m.t1-m.t0);
 if(m.bad)return p<.2?['busy',p/.4]:p<.44?['bad',0]:p<.76?['fix',(p-.44)/.32]:['busy',.55+(p-.76)/.24*.45];return['busy',p]};
return{ROWS,SLOTS,M,twin1,twin2,broken,state,seen,rnd,todo:M.filter(m=>m.up).length,updates:M.reduce((a,m)=>a+m.up,0)}})();
