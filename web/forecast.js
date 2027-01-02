(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const set = (id, value) => { $(id).textContent = value; };
  const names = {go:"Doorrollen",stop:"Afremmen",return:"Omkeren"};
  const colors = {go:"#62f4d0",stop:"#ffc261",return:"#c7a2ff"};
  const old = "#ff91a8";
  const scenes = {
    bounce:[63,"De bal kaatst terug achter de kist. Wanneer verandert de voorspelling?"],
    pass:[53,"Dezelfde aanloop. Nu rolt de bal achter de kist door naar rechts."],
    dual:[46,"Een tweede bal komt dichterbij. Beide sporen delen dezelfde twaalf controles."],
    stop:[61,"De bal stopt achter de kist. Hoelang blijft het oude spoor bestaan?"],
    approach:[81,"De bal groeit in beeld en komt dichter bij het midden."],
    empty:[16,"De camera draait en het licht verspringt. De hal blijft leeg."]
  };
  const percent = v => (v*100).toFixed(1).replace(".",",")+"%";
  const active = b => $(b).getAttribute("aria-pressed") === "true";
  const press = (b,flag) => b.setAttribute("aria-pressed",String(flag));
  let data, hardware, take, scene, pos, policy="matched", raf=0, generation=0;
  let cache = new Map();

  function image(key) {
    if (!cache.has(key)) {
      const img = new Image();
      img.src = "data:image/webp;base64,"+data.images[key];
      cache.set(key,img.decode().then(()=>img));
      if (cache.size>20) cache.delete(cache.keys().next().value);
    }
    return cache.get(key);
  }

  function paint(frame,row,img) {
    const canvas=$("camera"), ctx=canvas.getContext("2d");
    const [w,h]=data.size, tile=data.tile, cols=Math.ceil(w/tile);
    ctx.setTransform(canvas.width/w,0,0,canvas.height/h,0,0);
    ctx.drawImage(img,0,0,w,h);
    ctx.fillStyle="#04101a31";
    ctx.fillRect(0,0,w,h);
    if(active("probes")) for(const p of row.plan) {
      ctx.fillStyle=colors[p.mode]+"40";
      ctx.strokeStyle=colors[p.mode]+"c9";
      ctx.lineWidth=.85;
      for(const i of p.tiles){
        const x=i%cols*tile, y=Math.floor(i/cols)*tile;
        ctx.fillRect(x,y,tile,tile);
        ctx.strokeRect(x+.6,y+.6,tile-1.2,tile-1.2);
      }
    }
    ctx.lineJoin="round";
    function stroke(color,width=2) {
      ctx.strokeStyle="#05171edb";
      ctx.lineWidth=width+2.4;
      ctx.stroke();
      ctx.strokeStyle=color;
      ctx.lineWidth=width;
      ctx.stroke();
    }
    function circle(x,y,r,color) {
      ctx.beginPath(); ctx.arc(x,y,r,0,Math.PI*2);
      ctx.fillStyle=color; ctx.fill(); stroke("#0c1a21",.6);
    }
    function tag(x,y,text,color){
      ctx.font="bold 11px ui-monospace,monospace";
      const tw=ctx.measureText(text).width+14;
      x=Math.max(2,Math.min(w-tw-2,x-tw/2));
      y=Math.max(14,Math.min(h-8,y));
      ctx.fillStyle="#07151bf0"; ctx.fillRect(x,y-13,tw,19);
      ctx.fillStyle=color; ctx.fillText(text,x+7,y);
    }
    for (const t of frame.v04.tracks) {
      const [x,y]=t.center;
      if (x<0 || x>w || y<0 || y>h) continue;
      ctx.beginPath(); ctx.moveTo(x,y-10); ctx.lineTo(x+10,y);
      ctx.lineTo(x,y+10); ctx.lineTo(x-10,y); ctx.closePath(); stroke(old);
      if(!row.tracks.some(b=>Math.hypot(b.center[0]-x,b.center[1]-y)<76))
        tag(x,y-23,"0.4  #"+t.id,old);
    }
    for(const p of [...row.plan].sort((a,b)=>a.weight-b.weight)){
      const [x,y]=p.center, [fx,fy]=p.future, tone=colors[p.mode];
      ctx.globalAlpha=.6+.4*p.weight;
      const angle=Math.atan2(fy-y,fx-x);
      if(Math.hypot(fx-x,fy-y)>7){
        ctx.setLineDash([4,3]); ctx.beginPath(); ctx.moveTo(x,y); ctx.lineTo(fx,fy);
        stroke(tone,1.3); ctx.setLineDash([]);
        ctx.beginPath();
        for(const a of [-.55,.55]) {
          ctx.moveTo(fx-7*Math.cos(angle+a),fy-7*Math.sin(angle+a)); ctx.lineTo(fx,fy);
        }
        stroke(tone,1.5);
      }
      circle(x,y,3+p.weight*4,tone);
      ctx.globalAlpha=1;
    }
    for(const t of row.tracks) {
      const [x,y]=t.center;
      if(x<0 || x>w || y<0 || y>h) continue;
      const [bw,bh]=t.size;
      if(t.observed) {
        ctx.beginPath(); ctx.rect(x-bw/2,y-bh/2,bw,bh); stroke("white",1.3);
      } else {
        ctx.beginPath(); ctx.arc(x,y,13,0,Math.PI*2); stroke("#e3fff8",1.45);
      }
      tag(x,y-Math.max(27,bh/2+13),"#"+t.id+(t.observed?"  METING":"  "+names[t.mode||"go"].toUpperCase()),"#f3fffe");
    }
    if(active("truth") && frame.center){
      const [x,y]=frame.center;
      ctx.beginPath(); ctx.moveTo(x-8,y); ctx.lineTo(x+8,y); ctx.moveTo(x,y-8); ctx.lineTo(x,y+8);
      stroke("white",2.3);
    }
    canvas.dataset.frame=pos;
  }

  function explanation(frame,row) {
    const summary=take.summary[policy];
    if(scene==="empty") return "Er is geen spoor. De gewone pixelscan en de periodieke herkenning lopen door.";
    if(scene==="dual"){
      const near=row.plan.filter(p=>p.center[1]>=205).reduce((a,p)=>a+p.tiles.length,0);
      if(row.plan.length===6) return "De voorste bal krijgt "+near+" van de "+take.tiles+" tegels. "+
        (policy==="flat"?"Het gevolg telt nu voor elk pad even zwaar.":"Ook de onzekerheid over de achterste bal telt mee.");
    }
    if(scene==="approach") return "Een groot, groeiend beeld dicht bij het midden telt zwaarder. De camera meet hier geen afstand.";
    if(scene==="stop" && !row.tracks.length && pos>50)
      return "De laatste meting is te oud. Zonder nieuw bewijs vervalt het spoor. Zet Werkelijkheid aan om de bal te zien.";
    if(row.surprise) return "Het grid ziet iets veranderen buiten de verwachte plek. Het vraagt direct aandacht voor die regio.";
    if(summary.after!==null && pos>=summary.after) {
      if(scene==="bounce") return summary.same_id?
        "Het oude spoor klopt weer. 0.5 houdt hetzelfde nummer. De tracker van 0.4 begint een nieuw spoor.":
        "De detector vindt de bal terug, maar de koppeling met het oude spoor mislukt.";
      if(scene==="pass") return "De bal rolt door. Beide versies herkennen hem weer en houden dezelfde identiteit vast.";
    }
    if(row.plan.length && scene==="bounce" && row.plan[2].weight>row.plan[0].weight && row.plan[2].weight>row.plan[1].weight)
      return "Omkeren krijgt de meeste steun. De detector heeft de bal sinds de afdekking nog niet opnieuw gemeten.";
    if(frame.center && !frame.visible && pos>=40)
      return "Het zicht is geblokkeerd. Geen van de drie voorspellingen kan de positie nu bevestigen.";
    return row.tracks.length?"Elke kleur volgt een eigen baan. Het grid verdeelt de extra controles over de drie verwachtingen.":
      "Het grid vergelijkt het hele beeld. Er is nog geen spoor om te volgen.";
  }

  function panel(frame,row) {
    const groups=new Map();
    for(const p of row.plan) {
      if(!groups.has(p.id)) groups.set(p.id,[]);
      groups.get(p.id).push(p);
    }
    document.querySelector(".allocation").classList.toggle("dual",groups.size>1);
    const total=row.plan.reduce((n,p)=>n+p.tiles.length,0);
    set("pool",total+" / "+take.tiles+" tegels");
    const make = paths => {
      const p=paths[0], n=paths.reduce((a,b)=>a+b.tiles.length,0);
      const html=paths.map(b=>
        '<div class="item" style="--tone:'+colors[b.mode]+'"><strong><i class="dot"></i>'+names[b.mode]+
        '</strong><span>'+percent(b.weight)+'</span><span>'+(policy==="flat"?"–":Math.round(b.consequence*100))+
        '</span><b>'+b.tiles.length+'</b></div>').join("");
      const strips=paths.map(b=>('<i style="--tone:'+colors[b.mode]+'"></i>').repeat(b.tiles.length)).join("");
      return '<section><div class="band"><strong>Spoor '+p.id+(scene==="dual"?(p.center[1]>=205?" · voor":" · achter"):"")+
        '</strong><b>Onzekerheid '+Math.round(p.uncertainty*100)+'/100</b></div>'+
        '<div class="item title"><div>Scenario</div><span>Gewicht</span><span>Gevolg</span><span>Tegels</span></div>'+
        html+'<div class="split">'+strips+'<i></i>'.repeat(take.tiles-n)+'</div></section>';
    };
    $("groups").innerHTML=Array.from(groups.values(),make).join("")||
      '<div class="band"><strong>Geen actief pad</strong></div><div class="split">'+'<i></i>'.repeat(take.tiles)+'</div>';
    set("notice",explanation(frame,row));
    const cap=take.summary.v04.calls;
    set("limit","max. "+cap);
    for(const [key,value] of [["old",cap],["new",take.summary[policy].calls]]){
      set(key+"calls",value);
      $(key+"bar").style.width=(100*value/cap)+"%";
    }
  }

  function timeline(){
    const c=$("ticks"), ctx=c.getContext("2d"), n=take.frames.length;
    ctx.clearRect(0,0,c.width,c.height);
    const x=i=>8+(c.width-16)*i/(n-1);
    for(let i=0;i<n;i++) {
      const f=take.frames[i];
      for(const [k,y,color] of [["v04",4,old],[policy,26,"#71ead1"]]){
        ctx.fillStyle=f[k].reason?color:"#30434b";
        ctx.fillRect(x(i)-3,y,6,16);
      }
    }
    ctx.fillStyle="white";ctx.fillRect(x(pos)-3,0,6,48);
  }

  function interrupts(){
    const trial=hardware.runs.find(t=>t.scene===scene);
    $("hardware").hidden=!trial || data.seed!==hardware.seed || take.tiles!==12;
    if($("hardware").hidden) return;
    const event=trial.events[pos-1];
    const a=event?.normal.clock, b=event?.predict.clock;
    const gain=a && b?a-b:null;
    const fmt=v=>v==null?"–":v.toLocaleString("nl-NL");
    set("irqSummary","F"+pos+" · "+(!event?"Eerste beeld":!b?"Geen signaal":!a?"Extra signaal":gain?fmt(gain)+" kloktikken eerder":"Tegelijk"));
    set("ordinary",fmt(a)); set("armed",fmt(b)); set("rtlFrame","F"+pos); set("gain",fmt(gain));
    set("rtlNote","Hele scène · "+trial.earlier+" van "+trial.comparisons+" vergelijkingen eerder, "+
      trial.extra+(trial.extra===1?" extra melding. ":" extra meldingen. ")+(event?event.armed+" tegels vooraf aangewezen voor dit frame.":""));
  }

  function show(index){
    pos=Math.max(0,Math.min(take.frames.length-1,index));
    const token=++generation, frame=take.frames[pos], row=frame[policy];
    $("seek").value=pos;
    set("frame","F"+String(pos).padStart(3,"0")+" / "+(take.frames.length-1));
    set("time",(pos/data.fps).toFixed(2).replace(".",",")+" s");
    const visible=frame.visible;
    set("phase",scene==="empty"?"Lege hal":!frame.center || frame.center[0]<0 || frame.center[0]>=data.size[0]?
      "Buiten beeld":visible===0?"Afgedekt":visible<.98?"Deels zichtbaar":"Volledig zichtbaar");
    set("stamp",row.surprise?"AFWIJKING":row.tracks.some(t=>t.observed)?"METING":row.plan.length?"VOORSPELLING":"PIXELSCAN");
    $("ground").hidden=!active("truth");
    for(const b of $("moments").children) press(b,Number(b.dataset.pos)===pos);
    panel(frame,row);
    timeline();
    interrupts();
    image(frame.image).then(img=>{if(token===generation) paint(frame,row,img);}).catch(fail);
    if(pos===take.frames.length-1) stop();
  }

  function stop(){
    cancelAnimationFrame(raf);raf=0;
    set("play",take && pos===take.frames.length-1?"Opnieuw":"Afspelen");
  }
  function play(){
    if(raf) return stop();
    if(pos===take.frames.length-1) show(0);
    let at=performance.now();
    function advance(now) {
      const elapsed=now-at, step=1000/(data.fps*Number($("speed").value));
      if(elapsed>=step){at=now-elapsed%step; show(pos+1);}
      if(raf) raf=requestAnimationFrame(advance);
    }
    set("play","Pauzeren");
    raf=requestAnimationFrame(advance);
  }
  function choose(name,mode,index){
    stop();
    scene=name;take=data.scenes[name];
    policy=take.summary[mode]?mode:"matched";
    $("seek").max=take.frames.length-1;
    set("lead",scenes[scene][1].replace("twaalf",take.tiles));
    const m=take.summary[policy];
    const jumps=scene==="empty"?[[12,"Rust"],[16,"Licht aan"],[32,"Licht uit"]]:
      scene==="approach"?[[5,"Ver weg"],[55,"Groei"],[96,"Dichtbij"]]:
      scene==="stop"?[[36,"Aanloop"],[54,"Afgedekt"],[84,"Spoor vervalt"]]:
      [[36,"Aanloop"],[50,"Afgedekt"],...(m.surprises.length?[[m.surprises[0],"Afwijking"]]:[]),
       ...(m.after!==null?[[m.after,"Terug in beeld"]]:[])];
    $("moments").replaceChildren(...jumps.map(([i,text])=>{
      const b=document.createElement("button");
      b.textContent=text;b.dataset.pos=i;b.onclick=()=>{stop();show(i);};return b;
    }));
    document.querySelectorAll("[data-mode]").forEach(b=>{
      b.hidden=!take.summary[b.dataset.mode];
      press(b,b.dataset.mode===policy);
    });
    show(index??scenes[name][0]);
  }
  function fail(e){
    stop();$("error").hidden=false;set("error","De opname kon niet worden geladen. "+e.message);
  }
  async function init(){
    if(window.forecastRecording) document.querySelectorAll(".local").forEach(a=>a.hidden=true);
    [data,hardware]=await Promise.all([
      window.forecastRecording||fetch("/forecast.json").then(r=>r.json()),
      window.irqRecording||fetch("/interrupts.json").then(r=>r.json())
    ]);
    $("scene").onchange=()=>choose($("scene").value,policy);
    for(const b of document.querySelectorAll("[data-mode]")) b.onclick=()=>choose(scene,b.dataset.mode,pos);
    for(const id of ["truth","probes"]) $(id).onclick=()=>{press($(id),!active(id));show(pos);};
    $("seek").oninput=()=>{stop();show(Number($("seek").value));};
    $("play").onclick=play;
    $("prev").onclick=()=>{stop();show(pos-1);};
    $("next").onclick=()=>{stop();show(pos+1);};
    choose("bounce","matched");
  }
  init().catch(fail);
})();
