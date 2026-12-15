const $=s=>document.querySelector(s), NS='http://www.w3.org/2000/svg';
const script=await fetch('script.json').then(r=>r.json());
const timing=await fetch('audio.json').then(r=>r.json());
const audio=$('#audio'), svg=$('#plot'), world=$('#world');
const sigmoid=x=>1/(1+Math.exp(-x)), logit=p=>Math.log(p/(1-p));
const X=x=>140+(x+5)/10*820,Y=p=>515-330*p;
let index=0,playing=false,pan=[0,0],zoom=1,drag=null;
function el(tag,attrs,parent){const n=document.createElementNS(NS,tag);for(const[k,v]of Object.entries(attrs))n.setAttribute(k,v);parent.append(n);return n;}
$('#sigmoid').setAttribute('d',Array.from({length:301},(_,i)=>`${i?'L':'M'}${X(-5+i/30)},${Y(sigmoid(-5+i/30))}`).join(''));
for(const x of[-4,-2,0,2,4]){el('text',{x:X(x),y:540,'text-anchor':'middle'},$('#ticks')).textContent=x;}
const points=[.03,.1,.3,.5,.7,.9,.97].map((p,i)=>{
 const g=el('g',{},$('#cases')),col=['#ffcb78','#ffd45c','#8ed8ca','#78efaa','#8ed8ca','#b99cf7','#b99cf7'][i];
 return{p,x:logit(p),col,path:el('path',{fill:'none',stroke:col,'stroke-width':2},g),circle:el('circle',{r:6,fill:col},g),tangent:el('path',{stroke:col,'stroke-width':3,opacity:0},g)};
});
let typeset=Promise.resolve();
function show(i,autoplay=false){
 index=Math.max(0,Math.min(script.length-1,i));const s=script[index];
 audio.src=timing[index].file;audio.playbackRate=Number($('#speed').value);
 $('#caption').textContent=s.text;$('#chapter').textContent=s.chapter;$('#detail').textContent=s.detail;
 typeset=typeset.then(async()=>{if(window.MathJax?.startup?.promise)await MathJax.startup.promise;
 if(s!==script[index])return;MathJax.typesetClear?.([$('#equation')]);$('#equation').textContent=`\\(${s.eq}\\)`;await MathJax.typesetPromise?.([$('#equation')]);});
 document.querySelectorAll('#chapters button').forEach(b=>b.setAttribute('aria-current',script[Number(b.dataset.i)].chapter===s.chapter));
 $('#count').textContent=`${index+1} / ${script.length}`;
 playing=autoplay;$('#play').textContent=playing?'暂停':'播放';
 if(autoplay)audio.play().catch(e=>{playing=false;$('#play').textContent='播放';$('#detail').textContent='点击播放以启用声音：'+e.message;});
}
function toggle(){if(playing){audio.pause();playing=false;$('#play').textContent='播放';}else{playing=true;audio.play().then(()=>{$('#play').textContent='暂停';}).catch(()=>{playing=false;$('#play').textContent='播放';});}}
function draw(){
 const mode=script[index].mode,q=audio.duration?audio.currentTime/audio.duration:0;
 const delta=['shift','summary','intro'].includes(mode)?.4*(.5-.5*Math.cos(q*Math.PI*2)):0;
 for(const p of points){const x=p.x+delta,y=sigmoid(x);p.circle.setAttribute('cx',X(x));p.circle.setAttribute('cy',Y(y));
 p.path.setAttribute('d',`M${X(p.x)},${Y(p.p)}H${X(x)}V${Y(y)}`);
 p.tangent.setAttribute('opacity',['slope','info','summary'].includes(mode)?1:0);
 const m=y*(1-y);p.tangent.setAttribute('d',`M${X(x-.45)},${Y(y-m*.45)}L${X(x+.45)},${Y(y+m*.45)}`);}
 $('#noise').replaceChildren();$('#inference').replaceChildren();
 if(mode==='noise'){const k=[8,13,9,10,7,12,11,14][Math.min(7,Math.floor(q*8))],p=k/20;
 el('circle',{cx:X(logit(p)),cy:Y(p),r:10,fill:'none',stroke:'white','stroke-width':3},$('#noise'));
 el('text',{x:550,y:585,'text-anchor':'middle'},$('#noise')).textContent=`示意观测 ${k}/20 = ${(p*100).toFixed(0)}%`;}
 if(mode==='estimate'){let z=0;for(let i=0;i<Math.floor(q*5);i++){const p=sigmoid(z);z+=(24-40*p)/(40*p*(1-p));}
 el('circle',{cx:X(z),cy:Y(sigmoid(z)),r:10,fill:'#fff'},$('#inference'));
 el('text',{x:550,y:585,'text-anchor':'middle'},$('#inference')).textContent=`δ̂ = ${z.toFixed(3)} · p̂ = ${(100*sigmoid(z)).toFixed(1)}%`;}
 const beta=mode==='beta';$('#posterior').style.display=beta?'':'none';$('#posteriorLabel').textContent='';
 if(beta){const n=q<.5?4:8,k=q<.5?0:2,a=1.81+k,b=1.68+n-k,p=a/(a+b);
 const vals=Array.from({length:99},(_,i)=>Math.pow((i+1)/100,a-1)*Math.pow(1-(i+1)/100,b-1)),max=Math.max(...vals);
 $('#posterior').setAttribute('d',`M720,430 `+vals.map((v,i)=>`L${720+i*2},${430-v/max*90}`).join('')+' L916,430Z');
 $('#posteriorLabel').textContent=`Beta · ${k}/${n} → ${(100*p).toFixed(1)}%`;
 el('circle',{cx:X(logit(p)),cy:Y(p),r:10,fill:'#ffcd78'},$('#inference'));}
 $('#tag').textContent=['intro','summary'].includes(mode)?'中段找信号 · 两端保留诊断与回归保护':'';
 $('#progress').value=(index+q)/script.length;requestAnimationFrame(draw);
}
let last='';script.forEach((s,i)=>{if(s.chapter===last)return;last=s.chapter;const b=document.createElement('button');b.textContent=s.chapter;b.dataset.i=i;b.onclick=()=>show(i,playing);$('#chapters').append(b);});
$('#play').onclick=toggle;$('#next').onclick=()=>show(index+1,playing);$('#prev').onclick=()=>show(index-1,playing);
audio.onended=()=>{if(index<script.length-1)show(index+1,true);else{playing=false;$('#play').textContent='重播';show(0,false);}};
$('#speed').onchange=()=>{audio.playbackRate=Number($('#speed').value);localStorage.setItem('logit.speed',$('#speed').value);};
const saved=localStorage.getItem('logit.speed');if(['.75','1','1.25','1.5','2'].includes(saved))$('#speed').value=saved;
$('#gear').onclick=()=>{$('#settings').hidden=!$('#settings').hidden;$('#gear').setAttribute('aria-expanded',!$('#settings').hidden);};
$('#captions').onchange=()=>{$('#caption').hidden=!$('#captions').checked;};
$('#progress').oninput=()=>{const t=Number($('#progress').value)*script.length,i=Math.min(script.length-1,Math.floor(t)),off=t-i;show(i,false);audio.addEventListener('loadedmetadata',()=>{audio.currentTime=off*audio.duration;},{once:true});};
function transform(){world.setAttribute('transform',`translate(${pan}) translate(550 350) scale(${zoom}) translate(-550 -350)`);}
svg.addEventListener('wheel',e=>{e.preventDefault();zoom=Math.max(.65,Math.min(2.5,zoom*Math.exp(-e.deltaY*.001)));transform();},{passive:false});
svg.addEventListener('pointerdown',e=>{drag=[e.clientX,e.clientY,...pan];svg.setPointerCapture(e.pointerId);});
svg.addEventListener('pointermove',e=>{if(!drag)return;pan=[drag[2]+(e.clientX-drag[0])*1100/svg.clientWidth,drag[3]+(e.clientY-drag[1])*650/svg.clientHeight];transform();});
svg.addEventListener('pointerup',()=>{drag=null;});svg.addEventListener('pointercancel',()=>{drag=null;});
$('#fit').onclick=()=>{pan=[0,0];zoom=1;transform();};document.addEventListener('keydown',e=>{if(e.code==='Space'&&!e.target.matches('input,select,button')){e.preventDefault();toggle();}});
window.__logit={script,timing,show,ready:()=>typeset,stats:()=>({index,playing,rate:audio.playbackRate,pan,zoom,mode:script[index].mode}),math:{sigmoid,logit},get audio(){return audio;}};
show(0);draw();
