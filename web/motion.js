"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const set = (id, value) => { $(id).textContent = value; };
  const decimal = (n, digits=1) => n.toLocaleString("nl-NL", {maximumFractionDigits:digits});
  const pct = n => decimal(n*100)+"%";
  const mint = "#77ffde", lilac = "#c7a6ff", amber = "#ffb168";
  const scenes = {
    pass:["Waar blijft de bal?", "De camera draait. De bal verdwijnt achter een kist. Waar komt hij terug?"],
    bounce:["En als hij terugkaatst?", "Achter de kist staat een aanslag. De robot kan de botsing niet zien."],
    approach:["Komt hij dichterbij?", "De bal wordt groter in beeld. De tracker schat hoe snel het kader groeit."],
    empty:["Wat beweegt er echt?", "Alleen de camera en de belichting veranderen. Vergelijk het ruwe raster met de correctie."]
  };
  const states = {hidden:"Afgedekt",partial:"Deels zichtbaar",clear:"In beeld",outside:"Aan de rand",empty:"Geen bal"};
  let data, frames, scene, pos, grid="hot", showing=true, playing=false, speed=.5;
  let token=0, timer, w, h, tile, cols, count;
  const cache = new Map();

  function stop() {
    clearTimeout(timer);
    playing=false;
    set("play", pos===frames?.length-1 ? "Opnieuw" : "Afspelen");
  }

  function fail(e) {
    stop();
    $("error").hidden=false;
    set("error","Kon de proef niet laden. "+e.message);
  }

  function load(index) {
    if (!cache.has(index)) {
      if (cache.size>=16) cache.delete(cache.keys().next().value);
      const img = new Image();
      img.src="data:image/webp;base64,"+data.images[index];
      cache.set(index,img.decode().then(()=>img));
    }
    return cache.get(index);
  }

  function tileMap(ctx, row) {
    if (grid==="none") return;
    function block(i, line, fill) {
      const x=(i%cols)*tile, y=Math.floor(i/cols)*tile;
      ctx.fillStyle=fill;
      ctx.fillRect(x,y,tile,tile);
      ctx.strokeStyle=line;
      ctx.lineWidth=.65;
      ctx.strokeRect(x,y,tile,tile);
    }
    if (grid==="hot") row.fresh.forEach(i=>block(i,"#72bcff99","#4c9fef33"));
    row[grid].forEach(i=>block(i,"#ffaf5dd9","#ff942948"));
    if (grid==="hot") row.surprise.forEach(i=>block(i,"#ffccde","#ff38697a"));
  }

  function marker(ctx, t) {
    const [x,y]=t.center, [a,b]=t.hold;
    const c=t.observed ? mint : t.age_ms>1200 ? amber : mint;
    const line=(x,y,u,v)=>{ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(u,v);ctx.stroke();};
    const circle=(r,fill)=>{
      ctx.beginPath();
      ctx.arc(x,y,r,0,Math.PI*2);
      if (fill) {ctx.fillStyle=fill;ctx.fill();}
      ctx.stroke();
    };
    ctx.save();
    ctx.shadowColor="#051019";
    ctx.shadowBlur=4;
    ctx.strokeStyle=c;
    ctx.lineWidth=1.6;
    if (!t.observed) {
      ctx.setLineDash([4,3]);
      circle(t.radius,c+"17");
      ctx.strokeStyle=lilac;
      ctx.lineWidth=1;
      line(a,b,x,y);
      ctx.setLineDash([]);
      ctx.lineWidth=2;
      line(a-5,b-5,a+5,b+5);
      line(a-5,b+5,a+5,b-5);
      ctx.strokeStyle=c;
    } else {
      circle(Math.max(...t.size)*.53);
    }
    circle(6);
    const [vx,vy]=t.velocity;
    if (Math.hypot(vx,vy)>8) {
      const d=Math.atan2(vy,vx), length=Math.min(48,Math.hypot(vx,vy)*.32);
      const ex=x+length*Math.cos(d), ey=y+length*Math.sin(d);
      line(x,y,ex,ey);
      for (const q of [-.54,.54]) line(ex,ey,ex-6*Math.cos(d+q),ey-6*Math.sin(d+q));
    }
    const label="#"+t.id+"   "+(t.observed?"GEMETEN":decimal(t.age_ms,0)+" ms");
    ctx.font="bold 10px ui-monospace, monospace";
    const tw=ctx.measureText(label).width+14;
    const tx=Math.max(2,Math.min(w-tw-2,x-tw/2));
    const ty=Math.max(30,y-25-Math.max(t.radius,Math.max(...t.size)/2));
    ctx.fillStyle="#07151deb";
    ctx.fillRect(tx,ty,tw,18);
    ctx.fillStyle=c;
    ctx.fillText(label,tx+7,ty+12.5);
    ctx.restore();
  }

  function draw(row, first, second) {
    const ctx=$("camera").getContext("2d");
    ctx.setTransform(2,0,0,2,0,0);
    ctx.drawImage(first,0,0,w,h);
    tileMap(ctx,row);
    row.tracks.forEach(t=>marker(ctx,t));
    if (showing && row.truth.center) {
      ctx.beginPath();
      ctx.arc(...row.truth.center,3.8,0,Math.PI*2);
      ctx.fillStyle="#fff";ctx.fill();
      ctx.strokeStyle="#091219";ctx.lineWidth=1.2;ctx.stroke();
    }
    const overhead=$("above").getContext("2d");
    overhead.clearRect(0,0,640,360);
    if (showing) overhead.drawImage(second,0,0,640,360);
  }

  function timeline() {
    const c=$("ticks"), ctx=c.getContext("2d"), step=c.width/frames.length;
    ctx.clearRect(0,0,c.width,c.height);
    frames.forEach((f,i)=>{
      const x=i*step;
      ctx.fillStyle=showing && f.truth.state==="hidden"?"#4a4064":"#23343e";
      ctx.fillRect(x,0,step+1,c.height);
      for (const [k,color] of [["raw","#c59057"],["hot",mint]]) {
        const height=Math.ceil(f[k].length/count*c.height);
        ctx.fillStyle=color;
        ctx.fillRect(x,c.height-height,step-1,height);
      }
    });
    frames.forEach((f,i)=>{
      if (f.surprise.length) {
        ctx.fillStyle="#ff5c8e";
        ctx.fillRect(i*step,0,step,c.height);
      }
    });
    ctx.fillStyle="white";
    ctx.fillRect((pos+.5)*step-2,0,4,c.height);
    $("seek").value=pos;
  }

  function scores(row, t) {
    const state=row.truth.state;
    const details=showing && row.error!==null;
    let a="Voorspellen", b="Vasthouden", title="Positiefout";
    let x=row.error, y=row.hold_error, limit=Math.max(x,y,60), unit=" px";
    let note="De herkenner heeft nog geen volledig spoor. Het raster controleert alle pixels.";
    if (scene==="empty" || !showing) {
      title="Actieve tegels";a="Correctie";b="Ruw";unit="";
      x=row.hot.length;y=row.raw.length;limit=count;
      note=showing ? "Er is geen bal. Ook zonder bewegend object kan het raster reageren op de camera of het licht." :
        "De controle is verborgen. Kijk naar het spoor en voorspel zelf waar de bal verschijnt.";
    } else if (scene==="approach") {
      title="Schijnbare groei";a="Kaderbreedte";b="Kaderhoogte";
      x=t?.size[0]??null;y=t?.size[1]??null;limit=140;
      note=t?.growth!=null ? "De geschatte relatieve groei is "+decimal(t.growth*100)+"% per seconde. Afstand en botsingstijd zijn onbekend." :
        "Voor een groeischatting zijn drie metingen van hetzelfde spoor nodig.";
    } else if (!details) {
      x=y=null;
    } else if (row.tracks.length>1) {
      const old = row.tracks.find(track=>track.id!==t.id);
      title="Positiefout per spoor";
      a="Spoor #"+t.id;b="Spoor #"+old.id;
      y=Math.hypot(...old.center.map((v,i)=>v-row.truth.center[i]));
      limit=Math.max(x,y,60);
      note="De meting valt te ver van de voorspelling. Spoor #"+t.id+" begint. Het oude spoor vervalt vanzelf.";
    } else if (row.surprise.length) {
      note="Links wijken tegels af van het voorspelde spoor. Het raster vraagt meteen om herkenning. De bal is nog niet bevestigd.";
    } else if (t.id>1) {
      note="De tracker volgt nu spoor #"+t.id+". De oude voorspelling kon de terugkaatsing niet verklaren.";
    } else if (state==="hidden") {
      note=scene==="bounce" && pos>50 ?
        "De bal is omgekeerd. De robot ziet dat nog niet en voorspelt verder naar rechts." :
        "De bal is volledig afgedekt. De gestippelde cirkel groeit zolang een nieuwe meting uitblijft.";
    } else if (frames.slice(0,pos+1).some(r=>r.surprise.length)) {
      note="De voorspelling loopt door naar rechts. De afwijking links is al gemeld, de herkenner heeft nog geen nieuwe meting.";
    } else if (frames.some((r,i)=>i<pos && r.truth.state==="hidden") && t.source>50) {
      note="De bal is opnieuw gemeten. De waarneming past bij de voorspelling van spoor #"+t.id+".";
    } else if (t.observed) {
      note="De detector ziet de bal in de modelkopie. Beide methoden starten hier vanaf dezelfde positie.";
    } else {
      note="De tracker rekent door sinds frame "+t.source+". Het paarse kruis corrigeert alleen voor de camera.";
    }
    set("visibility",showing?states[state]:"Controle uit");
    set("metric",title);set("a",a);set("b",b);
    for (const [k,n] of [["A",x],["B",y]]) {
      set("score"+k,n===null?"—":decimal(n)+unit);
      $("bar"+k).style.width=Math.min(100,(n||0)/limit*100)+"%";
    }
    set("note",note);
  }

  async function render(index) {
    pos=Math.max(0, Math.min(index,frames.length-1));
    const id=++token;
    const row=frames[pos], m=row.motion;
    const images=await Promise.all([load(row.image), showing?load(row.overhead):null]);
    if (id!==token) return;
    draw(row,...images);
    const t=row.tracks.reduce((a,b)=>a && a.source>b.source?a:b,null);
    scores(row,t);
    $("blind").hidden=showing;
    $("truth-key").hidden=!showing;
    $("stamp").classList.toggle("alarm", !!row.surprise.length);
    set("stamp",row.surprise.length ? "AFWIJKING  /  F"+pos : t ? (t.observed ? "METING" : "SCHATTING")+"  /  #"+t.id : "GEEN SPOOR");
    set("motion",!m ? "START" : m.status==="uncertain" ? "ONZEKER" :
      "BEELD  "+(m.dx>0?"+":"")+decimal(m.dx)+" px"+(m.offset?"  /  LICHT "+(m.offset>0?"+":"")+m.offset:""));
    set("tiles",grid==="hot" && row.surprise.length ? row.surprise.length+" onverwacht" : grid==="none"?"Raster uit":row[grid].length+" / "+count+" actief");
    set("behind",t ? "Laatste meting   F"+t.source+"   ·   "+t.age_ms+" ms geleden" : "Geen meting");
    set("range","F"+pos+" / "+(frames.length-1)+"    ·    "+(pos/data.fps).toFixed(2).replace(".",",")+" s");
    $("prev").disabled=pos===0;
    $("next").disabled=pos===frames.length-1;
    timeline();
    $("camera").dataset.frame=pos;
    if (!playing) stop();
  }

  function jump(index) {
    stop();
    render(index).catch(fail);
  }

  function play() {
    if (playing) return stop();
    const start=performance.now(), first=pos===frames.length-1 ? 0 : pos;
    playing=true;
    set("play","Pauzeren");
    function tick() {
      if (!playing) return;
      const elapsed=(performance.now()-start)*speed*data.fps/1000;
      const current=Math.floor(elapsed);
      render(first+current).catch(fail);
      if (first+current>=frames.length-1) return stop();
      timer=setTimeout(tick, Math.max(5, (1+current-elapsed)*1000/data.fps/speed));
    }
    tick();
  }

  function press(key,value) {
    document.querySelectorAll("[data-"+key+"]").forEach(b=>b.setAttribute("aria-pressed",b.dataset[key]===value));
  }

  function select(name) {
    stop();
    scene=name;
    const take=data.scenes[name];
    frames=take.frames;
    set("title",scenes[name][0]);set("lead",scenes[name][1]);
    press("scene",name);
    $("seek").max=frames.length-1;
    const s=take.summary, hidden=s.hidden_frames;
    const points=[["Start",0],["Lichtwissel",16]];
    if (hidden.length) points.push(["Achter de kist",hidden[Math.floor(hidden.length/2)]],
      ["Vlak voor terugkeer",hidden.at(-1)],["Terug in beeld",s.after??70]);
    else if (scene==="approach") points.push(["Halverwege",50],["Dichtbij",96]);
    else points.push(["Licht hersteld",32],["Camera draait",50]);
    if (s.surprises.length) points.splice(points.length-1,0,["Afwijking",s.surprises[0]]);
    $("jumps").replaceChildren(...points.map(([label,i])=>{
      const b=document.createElement("button");
      b.textContent=label;b.onclick=()=>jump(i);return b;
    }));
    jump(name==="bounce"?(s.surprises[0]??56):name==="approach"?87:50);
  }

  async function init() {
    if (window.rigRecording) document.querySelectorAll(".local").forEach(a=>a.hidden=true);
    data=window.rigRecording || await (await fetch("/rig.json")).json();
    [w,h]=data.size;tile=data.tile;cols=Math.ceil(w/tile);count=cols*Math.ceil(h/tile);
    set("source","BEWEGINGSLAB　/　3D-SIMULATIE　/　"+data.fps+" FPS");
    $("play").disabled=$("seek").disabled=false;
    $("play").onclick=play;
    $("seek").oninput=e=>jump(+e.target.value);
    $("next").onclick=()=>jump(pos+1);
    $("prev").onclick=()=>jump(pos-1);
    $("speed").onchange=e=>{
      speed=+e.target.value;
      if (playing) {stop();play();}
    };
    $("truth").onclick=()=>{
      showing=!showing;
      $("truth").setAttribute("aria-pressed",showing);
      set("truth",showing?"Zichtbaar":"Verborgen");
      render(pos).catch(fail);
    };
    document.querySelectorAll("[data-scene]").forEach(b=>b.onclick=()=>select(b.dataset.scene));
    document.querySelectorAll("[data-grid]").forEach(b=>b.onclick=()=>{
      grid=b.dataset.grid;press("grid",grid);render(pos).catch(fail);
    });
    document.onkeydown=e=>{
      if (["BUTTON","INPUT","SELECT"].includes(e.target.tagName) || e.altKey || e.ctrlKey || e.metaKey) return;
      if (e.key===" ") {e.preventDefault();play();}
      if (e.key==="ArrowLeft") jump(pos-1);
      if (e.key==="ArrowRight") jump(pos+1);
    };
    select("pass");
  }
  init().catch(fail);
})();
