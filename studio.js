"use strict";
const $=id=>document.getElementById(id);
let exportRates={}, api, state={}, selected=new Set(), active=0, projectKey="", media="", working=false;
function node(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e}
function clock(seconds){const n=Math.max(0,Math.floor(seconds||0)),parts=[Math.floor(n/60)%60,n%60];return (n>=3600?Math.floor(n/3600)+":":"")+parts.map(v=>String(v).padStart(2,"0")).join(":")}
function bind(id,fn){$(id).onclick=async()=>{if(working)return;working=true;try{await fn();await refresh()}catch(e){notice(e)}finally{working=false}}}
function notice(e){$("status").textContent=String(e.message||e);$("lamp").className="error"}
const options=()=>[$("model").value,$("device").value,$("method").value,Number($("count").value)];
function interval(low,high){
 if(high<90)return low+"–"+high+" с";
 const a=Math.max(1,Math.round(low/60)),b=Math.max(a,Math.ceil(high/60));
 return (a===b?String(a):a+"–"+b)+" мин";
}
async function forecast(){
 const snapshot=JSON.stringify([state.source,...options()]);
 const {hardware:h,prediction:p,exportRates:rates}=await api.forecast(...options());
 if(snapshot!==JSON.stringify([state.source,...options()]))return;
 exportRates=rates||{};choices();
 $("hardware").textContent=[h.cpu+" · потоков: "+h.threads,h.ram?"ОЗУ: "+h.ram+" ГБ":"",h.gpu?h.gpu+(h.vram?" · "+h.vram+" ГБ":""):"CUDA-видеокарта не определена"].filter(Boolean).join("\n");
 $("estimate").textContent=p?"Анализ ≈ "+interval(p.low,p.high)+(p.cached?" · расшифровка сохранена":"")+(p.measured?" · по замерам ПК":" · по характеристикам ПК"):"";
}
function enlarge(on){
 const player=$("player");
 player.classList.toggle("theater",on);
 $("shrink").hidden=!on;
 if(on){player.setAttribute("role","dialog");player.setAttribute("aria-label","Крупный предпросмотр");player.setAttribute("aria-modal","true");$("shrink").focus()}
 else{player.removeAttribute("role");player.removeAttribute("aria-modal");$("expand").focus()}
}
$("expand").onclick=()=>enlarge(true);$("shrink").onclick=()=>enlarge(false);
$("player").onclick=e=>{if(e.target===$("player")&&$("player").classList.contains("theater"))enlarge(false)};
document.addEventListener("keydown",e=>{
 if(!$("player").classList.contains("theater"))return;
 if(e.key==="Escape"){e.preventDefault();enlarge(false)}
 if(e.key==="Tab"&&((e.shiftKey&&document.activeElement===$("shrink"))||(!e.shiftKey&&document.activeElement===$("video")))){
   e.preventDefault();(e.shiftKey?$("video"):$("shrink")).focus();
 }
});
function choices(){
 const clips=state.project?.clips||[],n=selected.size;
 const seconds=[...selected].reduce((sum,i)=>sum+(clips[i].end-clips[i].start),0)*(exportRates[$("crop").value]||0);
 $("exportEta").textContent=seconds?"Экспорт ≈ "+interval(Math.max(1,Math.round(seconds*.65)),Math.max(2,Math.ceil(seconds*1.75))):"";
 $("export").textContent="Экспортировать · "+n;
 $("export").disabled=state.busy||!n;$("play").disabled=state.busy||!clips.length;
 $("all").checked=n>0&&n===clips.length;$("all").indeterminate=n>0&&n<clips.length;
 $("checked").textContent="Выбрано: "+n;
 document.querySelectorAll(".card").forEach((c,i)=>{c.classList.toggle("current",i===active);c.querySelector("input").checked=selected.has(i)});
 const clip=clips[active];$("detail").hidden=!clip;
 $("cliptitle").textContent=clip?.title||"";$("transcript").textContent=clip?.text||"";
 const p=state.preview,url=p&&p.index===active&&p.style===$("style").value&&p.mode===$("crop").value?p.url:"";
 if(media!==url){media=url;const v=$("video");v.pause();if(url)v.src=url;else v.removeAttribute("src");v.load()}
 $("expand").disabled=!url;if(!url&&$("player").classList.contains("theater"))enlarge(false);$("video").hidden=!url;$("screen").hidden=!!url;
}
function cards(){
 const clips=state.project?.clips||[];$("cards").replaceChildren();$("empty").hidden=!!clips.length;$("results").hidden=!clips.length;$("total").textContent=clips.length;
 clips.forEach((c,i)=>{
  const row=node("article",undefined,"card"),box=node("input");row.tabIndex=0;box.type="checkbox";box.setAttribute("aria-label","Экспортировать: "+c.title);
  box.onchange=()=>{if(box.checked)selected.add(i);else selected.delete(i);choices()};box.onclick=e=>e.stopPropagation();
  const body=node("div"),title=node("h3",c.title),excerpt=node("p",c.text),meta=node("div",undefined,"meta");
  title.title=c.title;const tag=node("span",c.kind,"tag "+(c.kind==="Идея"?"idea":c.kind==="Эмоции"||c.kind==="Конфликт"?"emotion":""));
  const score=node("span",undefined,"score"),meter=node("span",undefined,"meter"),fill=node("i");fill.style.width=Math.min(100,Math.max(0,c.score))+"%";meter.append(fill);score.append(meter,node("span",c.score+"/100"));
  meta.append(tag,node("span",clock(c.start)+" – "+clock(c.end)),node("span",Math.round(c.end-c.start)+" с"),score);body.append(title,excerpt,meta);row.append(box,body);
  function inspect(){active=i;$("detail").open=true;choices()}
  row.onclick=inspect;row.onkeydown=e=>{if(e.target===row&&["Enter"," "].includes(e.key)){e.preventDefault();inspect()}};
  $("cards").append(row);
 });choices()
}
function controls(){
 const busy=state.busy;
 for(const id of ["pick","model","device","method","count","browse","style","crop"])$(id).disabled=busy;
 $("cancel").disabled=!busy;$("analyze").disabled=busy||!state.source;
 $("folder").hidden=!state.export;$("status").textContent=state.status;$("lamp").className=state.phase;
 const pct=String(state.status).match(/(\d{1,3})%/);$("track").className=busy?"on"+(pct?"":" unknown"):"";
 $("track").firstElementChild.style.width=pct?pct[1]+"%":"";
 $("elapsed").textContent=busy?"Прошло "+clock(Date.now()/1000-state.started):"";
 choices()
}
let polling=false;
async function refresh(){
 if(!api||polling)return;polling=true;
 try{const next=await api.state();if(next.version===state.version){if(next.busy)$("elapsed").textContent="Прошло "+clock(Date.now()/1000-next.started);return}
 const prev=state;state=next;const key=JSON.stringify(next.project);
 if(projectKey!==key){projectKey=key;selected=new Set((next.project?.clips||[]).map((_,i)=>i));active=0;$("detail").open=false;cards()}
 const name=(next.source||"").split(/[\\/]/).pop();$("filename").textContent=name||"Выбрать видео";$("filename").title=name||"";$("pick").title=next.source||"Выбрать локальное видео";
 $("filemeta").textContent=next.duration?clock(next.duration)+" · исходное видео":"MP4, MOV, MKV, WebM…";
 $("projectname").textContent=next.project?.title||name||"Выберите исходник для монтажа";$("projectname").title=$("projectname").textContent;controls();if(prev.source!==next.source||prev.duration!==next.duration||(prev.busy&&!next.busy))await forecast()
 }catch(e){notice(e)}finally{polling=false}
}
function page(projects){$("studioPage").hidden=projects;$("projectsPage").hidden=!projects;$("studioNav").classList.toggle("active",!projects);$("projectsNav").classList.toggle("active",projects)}
async function library(){page(true);const rows=await api.projects();$("library").replaceChildren();if(!rows.length)$("library").append(node("p","Сохранённых проектов пока нет. После анализа подборка появится здесь."));
 for(const row of rows){const b=node("button",row.title,"project");b.disabled=state.busy;b.append(node("small",row.date+" · Клипов: "+row.count));b.onclick=async()=>{try{await api.open_project(row.key);page(false);await refresh()}catch(e){notice(e)}};$("library").append(b)}}
function tooltip(el){const t=$("tip");t.textContent=el.dataset.help;t.hidden=false;const r=el.getBoundingClientRect();t.style.left=Math.max(6,Math.min(innerWidth-t.offsetWidth-8,r.right+6))+"px";t.style.top=Math.max(6,Math.min(innerHeight-t.offsetHeight-6,r.top))+"px"}
for(const e of document.querySelectorAll(".info")){e.setAttribute("aria-label","Справка: "+e.parentElement.firstChild.textContent);e.setAttribute("aria-describedby","tip");for(const name of ["mouseenter","focus","click"])e.addEventListener(name,()=>tooltip(e));for(const name of ["mouseleave","blur"])e.addEventListener(name,()=>$("tip").hidden=true)}
document.addEventListener("scroll",()=>$("tip").hidden=true,true);document.addEventListener("keydown",e=>{if(e.key==="Escape")$("tip").hidden=true});
[8,15,10,24,16,34,21,40,17,29,42,23,31,16,26,14,9].forEach(h=>{const bar=node("i");bar.style.height=h+"px";document.querySelector(".wave").append(bar)});
function launch(){if(api)return;api=window.pywebview.api;
 bind("pick",()=>api.pick());bind("analyze",()=>api.analyze(...options()));bind("cancel",()=>api.cancel());bind("folder",()=>api.folder());
 bind("play",()=>api.render([active],$("style").value,$("crop").value,true));
 bind("export",()=>api.render([...selected].sort((a,b)=>a-b),$("style").value,$("crop").value,false));
 bind("projectsNav",library);bind("studioNav",()=>page(false));bind("browse",async()=>{await api.open_project();if((await api.state()).project)page(false)});
 $("all").onchange=()=>{selected=$("all").checked?new Set(state.project.clips.map((_,i)=>i)):new Set();choices()};
 for(const id of ["method","count","device","model"])$(id).onchange=forecast;for(const id of ["crop","style"])$(id).onchange=choices;
 refresh();setInterval(refresh,400)}
window.addEventListener("pywebviewready",launch);if(window.pywebview?.api)launch();

