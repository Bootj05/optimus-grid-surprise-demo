"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const number = (n, precision = 0) => n.toLocaleString("nl-NL", {maximumFractionDigits:precision});
  const ms = n => number(n, 1) + " ms";
  const set = (id, value) => { $(id).textContent = value; };
  const names = {person:"Persoon",truck:"Truck",car:"Auto",bicycle:"Fiets",bus:"Bus",motorcycle:"Motor"};
  let delay = 500, mode = "result", overlay = true, live = false, running = false;
  let frames = [], take, frame, position = 0, lastDraw = 0, timer, runId = 0, abort;
  let first = 0, span = 59, summary = null;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;

  function fail(error) {
    $("error").hidden = false;
    set("error", error.message);
    stop();
  }

  function bitmap(body) {
    return new Promise((resolve, reject) => {
      if (!body) return resolve(null);
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => reject(new Error("Een voorbeeldbeeld kon niet worden gelezen."));
      img.src = "data:image/jpeg;base64," + body;
    });
  }

  function draw(canvas, img, row, layer) {
    const [w,h] = row.size;
    canvas.width = 1200;
    canvas.height = Math.round(1200*h/w);
    const ctx = canvas.getContext("2d");
    if (!img) return;
    ctx.scale(canvas.width/w, canvas.height/h);
    ctx.drawImage(img, 0, 0, w, h);
    const tile = row.tile, cols = Math.ceil(w/tile);
    function block(i, color, line) {
      const x = (i % cols)*tile, y = Math.floor(i/cols)*tile;
      ctx.fillStyle = color;
      ctx.fillRect(x,y,tile,tile);
      if (line) {
        ctx.lineWidth = w/800;
        ctx.strokeStyle = line;
        ctx.strokeRect(x,y,tile,tile);
      }
    }
    if (layer === "age") {
      row.age.forEach((value,i) => block(i, value < 1 ? "#32edbc38" : "rgba(120,51,238,"+Math.min(0.82,value/1350)+")"));
    }
    if (layer === "camera" && overlay) {
      (row.revealed || []).forEach(i => block(i,"#72bcff44","#72bcff99"));
      const high = new Set(row.strong);
      row.hot.forEach(i => block(i,high.has(i)?"#ff8f2f47":"#ffba531f",high.has(i)?"#ffb566":"#ffc67691"));
      (row.surprise || []).forEach(i => block(i,"#ff38697a","#ffccde"));
    }
    if (layer === "tracks") {
      const px = w/525;
      for (const branch of row.forecast || []) {
        const color = {go:"#71ead1",stop:"#ffbd70",return:"#c0a3ff"}[branch.mode];
        branch.tiles.forEach(i => block(i,color+"38",color+"bb"));
        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.arc(...branch.future,(1.6+3*branch.weight)*px,0,Math.PI*2);
        ctx.fill();
      }
      for (const t of row.tracks) {
        const [cx,cy] = t.center, [bw,bh] = t.size;
        if (cx<0 || cy<0 || cx>=w || cy>=h) continue;
        ctx.strokeStyle = ctx.fillStyle = t.age_ms > 600 ? "#ffbd70" : "#71ead1";
        ctx.lineWidth = 1.8*px;
        ctx.setLineDash(t.observed ? [] : [5*px,3*px]);
        ctx.strokeRect(cx-bw/2,cy-bh/2,bw,bh);
        ctx.font = "600 "+(10*px)+"px system-ui";
        const text = "#"+t.id+" "+(names[t.label]||t.label)+" · "+ms(t.age_ms);
        const width = ctx.measureText(text).width+8*px;
        const x = Math.max(0,Math.min(w-width,cx-width/2));
        const y = Math.max(0,cy-bh/2-16*px);
        ctx.fillStyle = "#07151beb";
        ctx.fillRect(x,y,width,15*px);
        ctx.fillStyle = ctx.strokeStyle;
        ctx.fillText(text,x+4*px,y+11*px);
      }
    }
    if (layer !== "result") return;
    const px = w/525;
    row.last.boxes.forEach(({box,label,confidence},i) => {
      const [x,y,x2,y2] = box;
      ctx.strokeStyle = "#70ffe0";
      ctx.lineWidth = 2*px;
      ctx.setLineDash(row.last.current[i] ? [] : [5*px,3*px]);
      ctx.strokeRect(x,y,x2-x,y2-y);
      const text = (names[label] || label) + " " + Math.round(100*confidence) + "%";
      ctx.font = "600 "+(11*px)+"px system-ui";
      const tw = ctx.measureText(text).width + 10*px;
      const tx = Math.max(0, Math.min(w-tw, (x+x2-tw)/2));
      const ty = Math.max(0, y-18*px);
      ctx.fillStyle = "#091a1bf2";
      ctx.fillRect(tx,ty,tw,17*px);
      ctx.fillStyle = "#89ffe4";
      ctx.fillText(text,tx+5*px,ty+12*px);
    });
  }

  function timeline(row) {
    const c = $("ticks");
    const width = c.width = 1600;
    const ctx = c.getContext("2d");
    const fraction = i => Math.max(0, (i-first) / Math.max(1,span));
    ctx.fillStyle = "#34464e";
    ctx.fillRect(0,5,width,5);
    ctx.fillRect(0,22,width,5);
    function bar(i,y,color) {
      ctx.fillStyle = color;
      const end = Math.min(width, width*fraction(i));
      ctx.fillRect(0,y,end,5);
      ctx.fillRect(Math.min(width-5,end),y-5,5,15);
    }
    bar(row.index,5,"#ffbd70");
    if (row.last) bar(row.last.source,22,"#71ead1");
    $("seek").value = row.index;
  }

  async function render(row) {
    if (!row) return;
    frame = row;
    const token = ++lastDraw;
    const {index, pts, stats, last, hot, age} = row;
    const images = take ? take.images[index].map(i=>take.pool[i]) : [row.camera,row.model];
    const record = last && (last.image || take?.pool[take.images[last.source][1]]);
    const [left,right] = await Promise.all([bitmap(images[0]),bitmap(mode === "result" ? record : images[1])]);
    if (token !== lastDraw) return;
    draw($("camera"),left,row,"camera");
    draw($("model"),right,row,mode);
    $("waiting").hidden = !!right;
    set("now","F"+index+"  ·  "+ms(pts));
    set("focus",hot.length+" van "+age.length+" tegels met een afwijking"+(row.surprise?.length?" · afwijking van spoor":row.reason==="onset"?" · nieuwe plek":""));
    set("then","F"+index+"  ·  MODEL");
    if (mode === "result") {
      set("then",last ? "F"+last.source+"  ·  "+ms(last.pts) : "NANODET");
      set("meaning",!last ? "De herkenner verwerkt het beeldmodel." : last.error ? "Fout bij herkenning" :
        last.boxes.length+" objecten · "+last.current.filter(v=>!v).length+" kaders inmiddels verouderd");
    } else if (mode === "tracks") {
      const m = row.motion;
      const shift = !m ? "Start" : m.status==="uncertain" ? "Geen betrouwbare correctie" :
        "Beeldverschuiving "+number(m.dx,1)+" × "+number(m.dy,1)+" px";
      const detail = row.forecast?.length ? row.forecast.length+" scenario’s · "+
        row.forecast.reduce((sum,p)=>sum+p.tiles.length,0)+" tegels" : shift+" · blauw is nieuw beeld";
      set("meaning",row.tracks.length+" sporen · "+detail);
    } else if (mode === "age") {
      set("meaning","Paars = ouder · oudste tegel "+ms(age.reduce((a,b)=>Math.max(a,b),0)));
    } else {
      set("meaning","Versie "+(index+1)+" · "+age.filter(a=>!a).length+" tegels ververst");
    }
    set("range","Frame "+index+(live?"":" / "+span));
    set("behind",last ? (index-last.source)+(index-last.source===1?" frame verschil · ":" frames verschil · ")+ms(pts-last.pts) : "Nog geen resultaat");
    set("attention",ms(row.attention_ms));
    set("imports",number(row.import_pct,1)+"%");
    set("done",stats.completed+" / "+stats.requested);
    set("work",stats.coalesced+" samengevoegd · "+stats.failed+" fouten");
    set("pending",stats.pending);
    set("loss",stats.overflow+" verloren · "+(stats.busy?"bezig":"vrij"));
    timeline(row);
  }

  function showEnd(packet) {
    const s = packet.stats;
    set("notice","Na afhandeling van de wachtrij zijn "+s.completed+" van "+s.requested+
      " opdrachten uitgevoerd, "+s.coalesced+" samengevoegd, "+s.failed+" mislukt en "+s.overflow+
      " geweigerd. Er waren "+packet.onsets+" nieuwe uitschieters in "+packet.high_contrast_frames+
      " frames met sterk contrast. P99 voor aandacht was "+ms(packet.attention_p99_ms)+
      ". De panelen tonen het moment van het laatste invoerbeeld.");
  }

  function stop() {
    running = false;
    clearTimeout(timer);
    runId++;
    if (abort) abort.abort();
    set("play",live ? "Start video" : position >= span ? "Opnieuw" : "Afspelen");
  }

  function jump(index) {
    position = Math.max(0, Math.min(index,span));
    render(frames[position]).catch(fail);
    if (position === span) {
      stop();
      showEnd(summary);
    } else {
      set("notice","");
      if (!running) set("play","Afspelen");
    }
  }

  function replay() {
    if (!frames.length) return;
    if (position >= span) position = 0;
    running = true;
    set("play","Pauzeren");
    const start = performance.now()-frames[position].pts;
    function tick() {
      if (!running) return;
      const elapsed = performance.now()-start;
      let next = position;
      while (next < span && frames[next+1].pts <= elapsed) next++;
      jump(next);
      if (running) timer = setTimeout(tick, Math.max(5, frames[position+1].pts-elapsed));
    }
    tick();
  }

  async function begin() {
    if (running) return stop();
    if (!live) return replay();
    const id = ++runId;
    running = true;
    set("notice","");
    $("error").hidden = true;
    set("play","Stoppen");
    abort = new AbortController();
    try {
      let response;
      for (let attempt=0;attempt<12;attempt++) {
        response = await fetch("/api/watch?delay="+delay,{signal:abort.signal});
        if (response.status !== 503 || id !== runId) break;
        await new Promise(resolve=>setTimeout(resolve,200));
        if (id !== runId) return;
      }
      if (!response.ok) throw new Error((await response.json()).error);
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
      let pending = "";
      while (id === runId) {
        const {done,value} = await reader.read();
        if (done || id !== runId) break;
        const lines = (pending+value).split("\n");
        pending = lines.pop();
        for (const line of lines) {
          const packet = JSON.parse(line);
          if (packet.type === "error") throw new Error(packet.error);
          if (packet.type === "summary") showEnd(packet);
          else {
            span = Math.max(30,packet.index);
            await render(packet);
          }
        }
      }
      if (id === runId) stop();
    } catch (e) {
      if (id === runId) fail(e);
    }
  }

  function selectDelay(n) {
    const resume = running;
    stop();
    delay = n;
    document.querySelectorAll("[data-delay]").forEach(b=>b.setAttribute("aria-pressed",Number(b.dataset.delay)===delay));
    if (take) {
      frames = take.runs[delay].frames;
      summary = take.runs[delay].summary;
      span = frames.length-1;
      $("seek").max = span;
      jump(position);
    }
    if (resume) begin();
  }

  async function init() {
    const offline = !!window.gridRecording;
    const info = offline ? {name:"vtest.avi",live:false} : await (await fetch("/api/watch-info")).json();
    live = info.live;
    if (offline) $("branches").hidden = $("sim").hidden = $("rig").hidden = true;
    if (info.motion) {
      $("track-view").hidden = false;
      mode = "tracks";
      document.querySelectorAll("[data-view]").forEach(b=>b.setAttribute("aria-pressed",b.dataset.view===mode));
    }
    if (!live) {
      const data = window.gridRecording || await (await fetch("/take.json")).json();
      const scene = $("scene");
      scene.hidden = false;
      $("moment").onclick = () => { stop(); jump(3); };
      $("proof").onclick = () => {
        stop();
        const index = frames.findIndex(f=>f.last?.source === 3);
        if (index >= 0) jump(index);
        else set("notice","Er kwam geen zichtbaar resultaat van frame 3.");
      };
      scene.onchange = () => {
        stop();
        const pulse = scene.value === "pulse";
        $("pulse-note").hidden = !pulse;
        take = data[scene.value];
        position = pulse ? 3 : 16;
        set("source","VIDEOLAB   /   OPGENOMEN PROEF   /   "+(pulse ? "20":"10")+" FPS");
        selectDelay(delay);
      };
      scene.onchange();
      set("credit","Bronmateriaal uit OpenCV (vtest.avi). De proef van 100 ms gebruikt twee samengestelde beelden uit die opname. Beide runs per proef gebruiken dezelfde zestig beelden. Wissel op een stilgezet frame om de extra wachttijd te vergelijken. De tijden komen uit een CPU-proef op een testmachine.");
    } else {
      set("source","VIDEOLAB   /   "+info.name+"   /   "+(info.native?"C++":"OpenCV"));
      set("credit","De server verwerkt je videobestand op afspeelsnelheid. De knop voor wachttijd herstart de proef. Bij zware belasting kan de browser voorvertoningen overslaan.");
      $("next").hidden = true;
      $("seek").hidden = true;
      set("play","Start video");
    }
    $("play").disabled = false;
    $("seek").disabled = $("next").disabled = live;
    $("play").onclick = begin;
    $("next").onclick = () => { stop(); jump(position+1); };
    $("seek").oninput = e => { stop(); jump(+e.target.value); };
    $("overlay").onclick = e => {
      overlay = !overlay;
      e.currentTarget.setAttribute("aria-pressed",overlay);
      set("overlay",overlay?"Raster aan":"Raster uit");
      render(frame).catch(fail);
    };
    document.querySelectorAll("[data-delay]").forEach(b=>b.onclick=()=>selectDelay(+b.dataset.delay));
    document.querySelectorAll("[data-view]").forEach(b=>b.onclick=()=>{
      mode = b.dataset.view;
      document.querySelectorAll("[data-view]").forEach(t=>t.setAttribute("aria-pressed",t===b));
      render(frame).catch(fail);
    });
    if (live && !reduced) begin();
  }
  init().catch(fail);
})();
