"use strict";
let presets={};
fetch("presets.json").then(r=>r.json()).then(data=>presets=data);
const cap=$("editCaption"),heading=$("editHeading"),frame=$("editFrame");
const defaults={preset:"Lime",enabled:true,x:.5,y:.74,size:78,color:"#ffffff",accent:"#d2ff74",outline:5,shadow:3,words:4,upper:false};
function initLook(clip){
 const old=clip.look||{};
 edit.look={captions:{...defaults,...old.captions},crop:{mode:"center",x:.5,y:.5,zoom:1,...old.crop},title:{text:"",x:.5,y:.2,size:76,color:"#ffffff",end:4,...old.title}};
 chooseTool("Границы клипа");paintLook()
}
const toolIcons=["M3 5h10M3 11h10M6 3v10m4-10v10","M3 4h10M8 4v9m-3 0h6","M5 2v9h9M2 5h9v9","m3 13 5-10 5 10M5 9h6"];
const toolNames=["Границы клипа","Субтитры","Кадрирование","Заголовки"];
for(const [i,name] of toolNames.entries()){
 const b=node("button",undefined);const ns="http://www.w3.org/2000/svg",icon=document.createElementNS(ns,"svg"),path=document.createElementNS(ns,"path");
 icon.setAttribute("class","glyph");icon.setAttribute("viewBox","0 0 16 16");path.setAttribute("d",toolIcons[i]);icon.append(path);b.append(icon," "+name);b.onclick=()=>chooseTool(name);$("editTools").append(b)
}
function chooseTool(name){
 edit.tool=name;
 [...$("editTools").children].forEach((el,i)=>el.classList.toggle("active",toolNames[i]===name));
 const panel=$("visualOptions"),look=edit.look;
 $("cutOptions").hidden=name!==toolNames[0];panel.hidden=!$("cutOptions").hidden;panel.replaceChildren();
 if(name===toolNames[0])return;
 panel.append(node("h2",name));
 function field(label,obj,key,type,min,max,step){
  const l=node("label",label),input=node("input");input.type=type;
  if(type==="checkbox")input.checked=obj[key];else input.value=obj[key];
  if(min!==undefined){input.min=min;input.max=max;input.step=step}
  input.oninput=()=>{obj[key]=type==="checkbox"?input.checked:["number","range"].includes(type)?input.valueAsNumber:input.value;changed()};
  l.append(input);panel.append(l)
 }
 function action(label,fn){const b=node("button",label);b.onclick=fn;panel.append(b)}
 const c=look.captions,t=look.title,v=look.crop;
 if(name==="Субтитры"){
  const grid=node("div",undefined,"presetGrid");
  for(const [preset,[accent,size,fx]] of Object.entries(presets)){
   const b=node("button",undefined,preset===c.preset?"active":"");const sample=node("strong","Пример");sample.style.color=accent;sample.dataset.fx=fx;b.append(sample,node("small",preset));
   b.onclick=()=>{Object.assign(c,{preset,accent,size});changed();chooseTool(name)};grid.append(b)
  }
  panel.append(grid);
  field("Субтитры",c,"enabled","checkbox");field("Размер",c,"size","range",36,125,1);
  field("Цвет текста",c,"color","color");field("Акцент",c,"accent","color");field("Обводка",c,"outline","range",0,10,1);
  field("Тень",c,"shadow","range",0,10,1);field("Слов в блоке",c,"words","range",1,7,1);field("Заглавные",c,"upper","checkbox");
  action("Сбросить положение и размер",()=>{Object.assign(c,{x:.5,y:.74,size:78});changed();chooseTool(name)});
  action("Применить к выбранным клипам",()=>{edit.apply=[...selected];changed()});
 }else if(name==="Кадрирование"){
  const select=node("select");for(const [value,title] of [["auto","По говорящему"],["center","По центру"],["manual","Ручное"]]){const o=node("option",title);o.value=value;select.append(o)}
  select.value=v.mode;select.onchange=()=>{v.mode=select.value;changed();chooseTool(name)};panel.append(select);
  if(v.mode==="manual"){field("Масштаб",v,"zoom","range",1,2.5,.01);field("По горизонтали",v,"x","range",0,1,.01);field("По вертикали",v,"y","range",0,1,.01)}
  if(v.mode==="auto")panel.append(node("p","Движение камеры по говорящему доступно в итоговом рендере."));
  action("Сбросить",()=>{Object.assign(v,{x:.5,y:.5,zoom:1});changed();chooseTool(name)});
 }else{
  field("Текст",t,"text","text");field("Размер",t,"size","range",36,125,1);field("Цвет",t,"color","color");field("Показывать первые, с",t,"end","number",.2,60,.1);
  action("Удалить заголовок",()=>{t.text="";changed();chooseTool(name)});
 }
}
function changed(){edit.dirty=true;paintLook()}
function paintLook(){
 if(!edit?.look)return;
 const {captions:c,title:t,crop:v}=edit.look,time=editVideo.currentTime;
 const block=edit.speech.find(s=>s.start<=time&&time<s.end);
 const words=(block?.words||[]).filter(w=>w.end>edit.bounds[0]&&w.start<edit.bounds[1]);
 const i=words.findIndex(w=>w.start<=time&&time<w.end),fx=presets[c.preset]?.[2];
 const start=Math.floor(Math.max(0,i)/c.words)*c.words;
 const wordKey=JSON.stringify([block?.start,i,c.words,c.upper,c.accent,c.preset,c.enabled,edit.bounds]);
 if(cap.dataset.wordKey!==wordKey){cap.dataset.wordKey=wordKey;cap.replaceChildren();
 if(c.enabled&&i>=0)for(const [j,w] of (fx==="solo"?[words[i]]:words.slice(start,start+c.words)).entries()){
  const span=node("span",c.upper?w.text.trim().toUpperCase():w.text.trim());if(fx!=="plain"&&(fx==="solo"||start+j===i))span.style.color=c.accent;if(fx==="solo"||start+j===i)span.className="accentWord";cap.append(span," ");
 }
 }
 cap.hidden=!cap.textContent;heading.textContent=t.text;heading.hidden=!t.text||time<edit.bounds[0]||time>edit.bounds[0]+t.end;
 for(const [el,o] of [[cap,c],[heading,t]]){
  Object.assign(el.style,{left:o.x*100+"%",top:o.y*100+"%",color:o.color,fontSize:(o.size/10.8)+"cqw",textShadow:"0 2px "+(o.shadow||3)+"px #000",webkitTextStroke:(o.outline||2)/15+"cqw #000"});
 }
 cap.dataset.fx=fx||"";
 editVideo.style.objectPosition=v.mode==="manual"?`${v.x*100}% ${v.y*100}%`:"center";
 editVideo.style.transformOrigin=editVideo.style.objectPosition;
 editVideo.style.transform=v.mode==="manual"?`scale(${v.zoom})`:"none";
}
for(const [el,key] of [[cap,"captions"],[heading,"title"]]){
 el.onwheel=e=>{e.preventDefault();const o=edit.look[key];o.size=Math.min(125,Math.max(36,o.size-Math.sign(e.deltaY)*3));changed()};
 el.onpointerdown=e=>{
  el.setPointerCapture(e.pointerId);const rect=frame.getBoundingClientRect(),o=edit.look[key];
  const move=ev=>{const snap=f=>Math.abs(f-.5)<.025?.5:Math.min(.94,Math.max(.06,f));o.x=snap((ev.clientX-rect.left)/rect.width);o.y=snap((ev.clientY-rect.top)/rect.height);changed()};
  el.onpointermove=move;el.onlostpointercapture=()=>el.onpointermove=null;
 }
}
const safe=node("select");
 for(const [value,label] of [["off","Безопасные зоны"],["tiktok","TikTok"],["reels","Reels"],["shorts","Shorts"]]){const o=node("option",label);o.value=value;safe.append(o)}
 safe.onchange=()=>{$("safeGuide").hidden=safe.value==="off";$("safeGuide").dataset.platform=safe.value};
 document.querySelector(".editTransport").append(safe);


