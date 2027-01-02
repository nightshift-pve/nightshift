// A browser keeps pages, and a phone shows a tab from weeks ago as it was. So a page asks which version is online, and fetches itself again when that is another one.
'use strict';
{
const mine=document.currentScript.dataset.version;let last=-Infinity,busy=false;
async function look(){
 if(busy||!mine||document.hidden||document.querySelector('dialog[open]')||performance.now()-last<30000)return;busy=true;last=performance.now();
 try{
  const now=(await(await fetch('version.txt?at='+Date.now(),{cache:'no-store'})).text()).trim();
  // once for every version: whoever still gets the old page after that keeps it, and is not sent round in circles
  if(!/^[0-9a-f]{12}$/.test(now)||now===mine||history.state?.fresh===now)return;
  const page=await fetch(location.href.split('#')[0],{cache:'reload'});
  if(!page.ok||!(await page.text()).includes(`data-version="${now}"`)||document.querySelector('dialog[open]'))return;
  history.replaceState({...history.state,fresh:now},'');location.reload();
 }catch{}finally{busy=false}}
look();addEventListener('pageshow',look);document.addEventListener('visibilitychange',look);
}
