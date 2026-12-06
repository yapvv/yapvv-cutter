"use strict";
let edit = null;
const editVideo = $("editVideo"), track = $("editTrack");
function openClipEditor(index){
 if(state.busy || edit)return;
 const clip=state.project.clips[index];
 edit={index,key:state.thumbnailKey,initial:[clip.start,clip.end],original:clip.original_bounds||[clip.start,clip.end],
       bounds:[clip.start,clip.end],center:(clip.start+clip.end)/2,undo:[],redo:[],speech:[]};
 $("editTitle").textContent=$("editTitle").title=clip.title;
 initLook(clip);
 $("editMessage").textContent="";
 $("studioPage").hidden=true;$("editPage").hidden=false;
 $("video").pause();editVideo.src="/edit-source/"+edit.key;
 editVideo.onloadedmetadata=()=>{if(edit)editVideo.currentTime=edit.bounds[0]};
 editVideo.onerror=()=>{$("editMessage").textContent="Формат исходника не поддерживается встроенным плеером."};
 const current=edit;
 api.trim_context(edit.key,index).then(rows=>{if(edit===current){edit.speech=rows;drawTrack()}}).catch(editError);
 drawTrack();
}
function editError(error){if(edit)$("editMessage").textContent=String(error.message||error)}
function closeClipEditor(force=false){
 if(!edit)return true;
 if(edit.saving)return false;
 if(!force && (edit.dirty||edit.bounds.some((v,i)=>v!==edit.initial[i])) && !window.confirm("Выйти без сохранения правок?"))return false;
 edit=null;editVideo.pause();editVideo.removeAttribute("src");editVideo.load();
 $("editPage").hidden=true;$("studioPage").hidden=false;
 return true;
}
function drawTrack(){
 if(!edit)return;
 const span=Math.min(state.duration,Math.max(edit.bounds[1]-edit.bounds[0]+2,Number($("editZoom").value)));
 edit.left=Math.max(0,Math.min(state.duration-span,edit.center-span/2));edit.span=span;
 $("editFrames").replaceChildren();$("editRuler").replaceChildren();$("editTranscript").replaceChildren();
 for(let i=0;i<8;i++){
  const image=node("img");image.alt="";image.src="/edit-frame/"+edit.key+"/"+(edit.left+(i+.5)*span/8).toFixed(2);$("editFrames").append(image);
  $("editRuler").append(node("small",clock(edit.left+i*span/8)));
 }
 for(const s of edit.speech){
  if(s.end<edit.left || s.start>edit.left+span)continue;
  const cue=node("button",s.text);cue.title=clock(s.start)+" · "+s.text;cue.onclick=()=>seekEdit(s.start);
  const a=Math.max(0,(s.start-edit.left)/span*100), b=Math.min(100,(s.end-edit.left)/span*100);
  
  const line=node("button",cue.title);line.onclick=cue.onclick;$("editTranscript").append(line);
 }
 $("editScroll").max=Math.max(0,state.duration-span);
 $("editScroll").value=edit.left;
 paintEdit();
}
const editTime=t=>clock(t)+"."+String(Math.floor(t*100)%100).padStart(2,"0");
function paintEdit(){
 if(!edit)return;
 const pct=t=>(t-edit.left)/edit.span*100;
 $("editSelection").style.left=pct(edit.bounds[0])+"%";
 $("editSelection").style.width=(pct(edit.bounds[1])-pct(edit.bounds[0]))+"%";
 $("editCursor").style.left=pct(editVideo.currentTime)+"%";
 $("editTimes").textContent=edit.bounds.map(editTime).join(" – ")+" · "+(edit.bounds[1]-edit.bounds[0]).toFixed(2)+" с";
 $("editUndo").disabled=!edit.undo.length;$("editRedo").disabled=!edit.redo.length;
}
function seekEdit(time){if(editVideo.readyState)editVideo.currentTime=Math.max(0,Math.min(state.duration,time));paintEdit()}
function remember(old){if(old.some((v,i)=>v!==edit.bounds[i])){edit.undo.push(old);edit.redo.length=0}paintEdit()}
function historyEdit(from,to){if(edit?.[from].length){edit[to].push(edit.bounds);edit.bounds=edit[from].pop();paintEdit()}}
track.onpointerdown=e=>{
 if(!edit || e.button!==0)return;
 const handle=e.target.id, edge=handle==="editIn"?0:handle==="editOut"?1:-1;
 const rect=track.getBoundingClientRect(), old=[...edit.bounds];
 const move=ev=>{
  if(!edit)return;
  const t=edit.left+edit.span*Math.max(0,Math.min(1,(ev.clientX-rect.left)/rect.width));
  if(edge===0)edit.bounds[0]=Math.max(0,edit.bounds[1]-60,Math.min(t,edit.bounds[1]-20));
  if(edge===1)edit.bounds[1]=Math.min(state.duration,edit.bounds[0]+60,Math.max(t,edit.bounds[0]+20));
  seekEdit(edge<0?t:edit.bounds[edge]);
 };
 editVideo.pause();track.setPointerCapture(e.pointerId);
 track.onpointermove=move;
 track.onlostpointercapture=()=>{track.onpointermove=null;if(edit)remember(old)};
 move(e);
};
$("editZoom").oninput=()=>drawTrack();
$("editJump").onclick=()=>seekEdit(edit.bounds[0]);
$("editToggle").onclick=()=>{if(editVideo.paused)editVideo.play().catch(editError);else editVideo.pause()};
editVideo.onplay=()=>{$("editToggle").textContent="Пауза"};
editVideo.onpause=()=>{$("editToggle").textContent="Воспроизвести"};
editVideo.ontimeupdate=()=>{paintEdit();paintLook()};
$("editScroll").oninput=e=>{edit.center=Number(e.target.value)+edit.span/2;drawTrack()};
$("editBack").onclick=()=>closeClipEditor();
$("editUndo").onclick=()=>historyEdit("undo","redo");
$("editRedo").onclick=()=>historyEdit("redo","undo");
$("editReset").onclick=()=>{const old=edit.bounds;edit.bounds=[...edit.original];remember(old)};
$("editSave").onclick=async()=>{
 if(!edit||edit.saving)return;
 edit.saving=true;$("editSave").disabled=true;
 try{await api.trim_clip(edit.key,edit.index,...edit.bounds,edit.look,edit.apply||[]);edit.saving=false;active=edit.index;closeClipEditor(true);await refresh()}
 catch(error){edit.saving=false;editError(error)}
 finally{$("editSave").disabled=false}
};
document.addEventListener("keydown",e=>{
 if(!edit || ["INPUT","BUTTON","VIDEO"].includes(e.target.tagName))return;
 if(e.ctrlKey&&["z","y"].includes(e.key.toLowerCase())){e.preventDefault();(e.key.toLowerCase()==="z"?$("editUndo"):$("editRedo")).click()}
 else if(e.code==="Space"){e.preventDefault();$("editToggle").click()}
 else if(["ArrowLeft","ArrowRight"].includes(e.key)){e.preventDefault();seekEdit(editVideo.currentTime+(e.key==="ArrowLeft"?-1:1)/30)}
});

