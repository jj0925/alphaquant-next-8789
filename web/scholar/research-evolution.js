"use strict";

function evolutionLayout(nodes, edges, best, highlight) {
  const order = new Map(nodes.map((node, index) => [node.id, index]));
  const neighbors = new Map(nodes.map(node => [node.id, []]));
  const incoming = new Map(nodes.map(node => [node.id, []]));
  const hasDependency = new Set();
  for (const edge of edges) {
    neighbors.get(edge.from).push(edge.to);
    neighbors.get(edge.to).push(edge.from);
    incoming.get(edge.to).push(edge);
    if (edge.dependency) {
      hasDependency.add(edge.from);
      hasDependency.add(edge.to);
    }
  }
  const unseen = new Set(order.keys());
  const connected = [], independent = [];
  while (unseen.size) {
    const first = unseen.values().next().value;
    unseen.delete(first);
    const group = [first];
    for (const member of group) {
      for (const peer of neighbors.get(member)) if (unseen.delete(peer)) group.push(peer);
    }
    (group.length > 1 ? connected : independent).push(group);
  }
  connected.sort((a,b) => Number(b.includes(best)) - Number(a.includes(best)) || b.length - a.length ||
    order.get(a[0]) - order.get(b[0]));
  const groups = connected.map(group => {
    group.sort((a,b) => order.get(a)-order.get(b));
    const columns = [], depth = new Map();
    for (const id of group) {
      // Ungrouped studies can sit near a source without treating a citation as a dependency.
      const parents = incoming.get(id).filter(edge=>edge.dependency || !hasDependency.has(id));
      const level = Math.max(0,...parents.map(edge=>(depth.get(edge.from) ?? -1)+1));
      depth.set(id,level);
      (columns[level] ||= []).push(id);
    }
    return columns;
  });
  const width=Math.max(1060,...groups.map(columns=>columns.length*278+72));
  const positions=new Map(), clusters=[];
  const size=id=>id===best ? {w:238,h:103} : {w:202,h:83};
  let top=20;
  for (const columns of groups) {
    const lanes=Math.max(...columns.map(column=>column.length));
    const rank=new Map();
    for (const [index,column] of columns.entries()) {
      const position=id=>{
        const ranks=incoming.get(id).map(edge=>rank.get(edge.from)).filter(Number.isFinite);
        return ranks.length ? ranks.reduce((sum,value)=>sum+value,0)/ranks.length : order.get(id);
      };
      column.sort((a,b)=>Number(highlight.has(b))-Number(highlight.has(a)) || position(a)-position(b) || order.get(a)-order.get(b));
      const x=columns.length===1 ? width/2 : 144+index*(width-288)/(columns.length-1);
      column.forEach((id,row)=>{
        rank.set(id,row);
        const offset=index===0 && column.length===1 ? (lanes-1)*55 : 0;
        positions.set(id,{x,y:top+58+offset+row*110,...size(id)});
      });
    }
    const height=22+lanes*110;
    if (groups.length>1) clusters.push({top,height});
    top+=height+11;
  }
  if (independent.length) {
    const columns=Math.floor((width-32)/230);
    independent.flat().forEach((id,index)=>positions.set(id,{x:(index%columns+.5)*width/columns,
      y:top+60+Math.floor(index/columns)*103,...size(id)}));
    top+=Math.ceil(independent.length/columns)*103+17;
  }
  return {width,height:top+10,positions,clusters};
}


function evolutionSegments(points) {
  return points.slice(1).map((point,index)=>{
    const before=points[index], horizontal=before.y===point.y;
    const key=horizontal?"x":"y";
    return {horizontal, fixed:horizontal?point.y:point.x,
      start:Math.min(before[key],point[key]),end:Math.max(before[key],point[key])};
  }).filter(line=>line.start!==line.end);
}

function evolutionBlocked(line, box) {
  if (line.horizontal)
    return line.fixed>box.top && line.fixed<box.bottom && line.end>box.left && line.start<box.right;
  return line.fixed>box.left && line.fixed<box.right && line.end>box.top && line.start<box.bottom;
}

function evolutionShorten(points) {
  const simplified=[];
  for (const point of points) {
    const before=simplified.at(-1), previous=simplified.at(-2);
    if (before?.x===point.x && before?.y===point.y) continue;
    if (previous && ((previous.x===before.x && before.x===point.x && (before.y-previous.y)*(point.y-before.y)>0) ||
        (previous.y===before.y && before.y===point.y && (before.x-previous.x)*(point.x-before.x)>0))) simplified.pop();
    simplified.push(point);
  }
  return simplified;
}

function evolutionRounded(points) {
  let d="M "+points[0].x+" "+points[0].y;
  for (let i=1;i<points.length-1;i++) {
    const before=points[i-1], corner=points[i], after=points[i+1];
    const distance=p=>Math.abs(corner.x-p.x)+Math.abs(corner.y-p.y);
    const radius=Math.min(8,distance(before)/2,distance(after)/2);
    const near=p=>[corner.x+Math.sign(p.x-corner.x)*radius,corner.y+Math.sign(p.y-corner.y)*radius].join(" ");
    d+=" L "+near(before)+" Q "+corner.x+" "+corner.y+" "+near(after);
  }
  return d+" L "+points.at(-1).x+" "+points.at(-1).y;
}

function evolutionDetour(start, end, boxes, width, height) {
  // Search lanes along obstacle boundaries if neither endpoint can reach a shared lane directly.
  const lanes=(values,max)=>[...new Set(values)].filter(value=>value>=7 && value<=max-7).sort((a,b)=>a-b);
  const xs=lanes([9,width-9,start.x,end.x,...boxes.flatMap(box=>[box.left,box.right])],width);
  const ys=lanes([9,height-9,start.y,end.y,...boxes.flatMap(box=>[box.top,box.bottom])],height);
  const first=[xs.indexOf(start.x),ys.indexOf(start.y)], last=[xs.indexOf(end.x),ys.indexOf(end.y)];
  const queue=[first], visited=new Map([[first.join(),null]]);
  for (const at of queue) {
    if (at[0]===last[0] && at[1]===last[1]) {
      const path=[];
      for (let cursor=at;cursor;cursor=visited.get(cursor.join())) path.push({x:xs[cursor[0]],y:ys[cursor[1]]});
      return path.reverse();
    }
    const next=[[at[0]-1,at[1]],[at[0]+1,at[1]],[at[0],at[1]-1],[at[0],at[1]+1]];
    for (const [i,j] of next) {
      if (i<0 || j<0 || i>=xs.length || j>=ys.length || visited.has([i,j].join())) continue;
      const line=evolutionSegments([{x:xs[at[0]],y:ys[at[1]]},{x:xs[i],y:ys[j]}])[0];
      if (boxes.some(box=>evolutionBlocked(line,box))) continue;
      const peer=[i,j];
      visited.set(peer.join(),at);
      queue.push(peer);
    }
  }
  return [];
}

function evolutionRoutes(layout, edges) {
  const {positions,width,height}=layout;
  const sockets=new Map(), lanes=new Map();
  const boxes=[...positions].map(([id,node])=>({id,left:node.x-node.w/2-7,right:node.x+node.w/2+7,
    top:node.y-node.h/2-7,bottom:node.y+node.h/2+7}));
  const sizes=new Map();
  for (const node of positions.values()) sizes.set(node.x,Math.max(sizes.get(node.x)||0,node.w/2));
  const key=edge=>edge.from+"/"+edge.to;
  const requests=edges.map(edge=>{
    const first=positions.get(edge.from), last=positions.get(edge.to);
    const alignment=first.x===last.x;
    const sign=Math.sign(last.x-first.x) || (first.x<width/2?1:-1);
    const ends=[{id:edge.from,node:first,peer:last,side:sign,start:true},
      {id:edge.to,node:last,peer:first,side:alignment?sign:-sign,start:false}];
    for (const port of ends) {
      const k=port.id+":"+port.side;
      if (!sockets.has(k)) sockets.set(k,[]);
      sockets.get(k).push(port);
    }
    return {edge,ends};
  });
  for (const ports of sockets.values()) {
    ports.sort((a,b)=>a.peer.y-b.peer.y || a.peer.x-b.peer.x || Number(b.start)-Number(a.start));
    ports.forEach((port,index)=>{
      const step=Math.min(20,(port.node.h-26)/Math.max(1,ports.length-1));
      const y=port.node.y+(index-(ports.length-1)/2)*step;
      port.mark={x:port.node.x+port.side*(port.node.w/2+(port.start?5:12)),y};
      const offsets=[0,4,8,12];
      port.stub={x:port.node.x+port.side*(sizes.get(port.node.x)+20+offsets[index%offsets.length]),y};
    });
  }
  const routes=new Map();
  const buffer=new Set([9,height-9,...boxes.flatMap(box=>[box.top,box.bottom])]);
  for (const {edge,ends:[a,b]} of requests.sort((m,n)=>Number(n.edge.dependency)-Number(m.edge.dependency))) {
    const {mark:start,stub:s}=a, {mark:end,stub:t}=b;
    const nonEndpoint=boxes.filter(box=>box.id!==edge.from && box.id!==edge.to);
    const obstructed=(segment,obstacles)=>obstacles.some(box=>evolutionBlocked(segment,box));
    if (evolutionSegments([start,s]).some(line=>obstructed(line,nonEndpoint)) ||
        evolutionSegments([t,end]).some(line=>obstructed(line,nonEndpoint))) {
      routes.set(key(edge),null);
      continue;
    }
    const existing=kind=>lanes.get(kind)||[];
    const choices=[...new Set([s.y,t.y,s.y+(t.y-s.y)/2,...buffer])];
    const proposed=choices.map(y=>[s,{x:s.x,y},{x:t.x,y},t]);
    const mid=(s.x+t.x)/2;
    if (s.x!==t.x && a.side!==b.side) proposed.unshift([s,{x:mid,y:s.y},{x:mid,y:t.y},t]);
    if (a.side===b.side) {
      const outer=(a.side>0?Math.max(s.x,t.x):Math.min(s.x,t.x))+a.side*12;
      if (outer>9 && outer<width-9) proposed.unshift([s,{x:outer,y:s.y},{x:outer,y:t.y},t]);
    }
    let best=null, optimal=Infinity;
    for (const path of proposed) {
      const points=evolutionShorten([start,...path,end]);
      const lines=evolutionSegments(points);
      if (evolutionSegments(path).some(line=>obstructed(line,boxes))) continue;
      const cost=lines.reduce((sum,line)=>sum+line.end-line.start+8+
        existing((line.horizontal?"x":"y")+line.fixed).reduce((overlap,prev)=>
          overlap+4*Math.max(0,Math.min(prev.end,line.end)-Math.max(prev.start,line.start)),0),0);
      if (cost<optimal) {best=points;optimal=cost;}
    }
    if (!best) {
      const detour=evolutionDetour(s,t,boxes,width,height);
      if (detour.length) best=evolutionShorten([start,...detour,end]);
      else {
        // The explicit node relation list remains available if a lane cannot be drawn.
        routes.set(key(edge),null);
        continue;
      }
    }
    const segments=evolutionSegments(best);
    for (const line of segments) {
      const lane=(line.horizontal?"x":"y")+line.fixed;
      if (!lanes.has(lane)) lanes.set(lane,[]);
      lanes.get(lane).push(line);
    }
    const label=segments.slice().sort((x,y)=>(y.end-y.start)-(x.end-x.start)).find(line=>line.horizontal) || segments[0];
    const center=(label.start+label.end)/2;
    routes.set(key(edge),{points:best,segments,d:evolutionRounded(best),
      x:label.horizontal?center:label.fixed+9,y:label.horizontal?label.fixed-12:center});
  }
  return routes;
}

function evolutionHit(route, point, tolerance) {
  return route.segments.some(line=>{
    const along=line.horizontal?point.x:point.y;
    const across=line.horizontal?point.y:point.x;
    return Math.hypot(across-line.fixed,along-Math.max(line.start,Math.min(line.end,along)))<=tolerance;
  });
}

async function renderResearchEvolution(container) {
  const make = (tag, classes, ...parts) => {
    const node = document.createElement(tag);
    if (classes) node.className = classes;
    node.append(...parts.filter(part=>part != null));
    return node;
  };
  const button = (label, action, classes) => {
    const control = make("button",classes,label);
    control.type = "button";
    control.addEventListener("click",action);
    return control;
  };
  const link = (label, href) => {
    const anchor = make("a","",label);
    anchor.href = href;
    return anchor;
  };
  const graphic = (tag, attrs = {}) => {
    const item = document.createElementNS("http://www.w3.org/2000/svg",tag);
    for (const [key,value] of Object.entries(attrs)) item.setAttribute(key,value);
    return item;
  };
  const modes = {exploration:"探索",verification:"驗證",optimization:"效能突破"};
  const symbols = {exploration:"◇",verification:"◉",optimization:"✦"};
  const score = value => value.toFixed(5);
  const section = make("section","ev-atlas");
  const stats = make("dl","ev-stats");
  const hero = make("header","ev-hero",make("div","ev-hero-copy",
    make("p","ev-eyebrow","HOME CREDIT · 集體科研"),make("h1","","科研演化"),
    make("p","ev-intro","從一張地圖看懂研究如何分支，以及前人的成果如何進入下一輪實驗。")),stats);
  const viewport = make("div","ev-viewport");
  viewport.setAttribute("aria-label","科研地圖，可拖曳、縮放及選取研究");
  viewport.tabIndex=0;
  const world = make("div","ev-world");
  viewport.append(world);
  const toolbar = make("div","ev-toolbar");
  const legend = make("div","ev-legend",make("span","ev-key ev-key-best","最佳成果脈絡"),
    make("span","ev-key","實線承接方法或產物"),make("span","ev-key ev-key-reference","虛線引用、授權或取得"),
    make("span","ev-key-direction","箭頭由來源指向後續研究"));
  const index = make("div","ev-index");
  const drawer = make("section","ev-detail");
  drawer.hidden = true;
  drawer.tabIndex=-1;
  drawer.setAttribute("aria-label","研究與繼承證據");
  const summaries = make("div","ev-trails");
  const root = make("div","ev-page",hero,section,summaries);
  section.append(toolbar,viewport,legend,index,drawer);
  container.append(root);
  let data, byId, layout, signature, selected, selectedTrigger, spotlight, scoped;
  let routeCache, routeLayoutKey;
  let showReferences=false, showIndex=matchMedia("(max-width: 780px)").matches;
  let resize, timer, refreshBusy=false, cameraTouched=false;
  const camera={x:0,y:0,scale:1,fit:1};
  const pointers=new Map();
  let dragDistance=0, suppressClick=false, wheelFrame=0, wheelGoal=null;
  const edgeKey=edge=>edge.from+"/"+edge.to;
  const clipped = (text, limit) => {
    const words = String(text || "").split(/[：:；;。！？\n]/);
    return words.find(part=>part.trim() && part.trim().length<=limit)?.trim() || "";
  };
  const label = node => node.annotation?.label || clipped(node.title,25) || clipped(node.subject,25) || clipped(node.narrative?.idea?.text,25) || "研究名稱待整理";
  const description = node => node.annotation?.action || clipped(node.narrative?.action?.text,30) ||
    clipped(node.narrative?.idea?.text,30) || modes[node.mode] || "研究稿";
  const finding = node => node.annotation?.finding || clipped(node.narrative?.finding?.text,30) ||
    node.outcome || node.evidence.governance || "成果整理中";
  const caption = edge => edge.details.find(item=>item.caption)?.caption ||
    (edge.confirmedUse?"使用前序產物": edge.details.some(item=>item.kind==="revision")?"修訂前序研究":
      edge.dependency?"沿用前序配方":"查看引用與來源");

  function traverse(start, edges, forward=false) {
    const seen = new Set(start ? [start] : []);
    for (const current of seen) for (const edge of edges) {
      if (forward && edge.from===current) seen.add(edge.to);
      if (!forward && edge.to===current) seen.add(edge.from);
    }
    return seen;
  }

  function fit() {
    if (!layout) return;
    clearWheel();
    const margin=20;
    camera.fit=Math.min((viewport.clientWidth-margin)/layout.width,(viewport.clientHeight-margin)/layout.height,1.2);
    camera.scale=camera.fit;
    camera.x=(viewport.clientWidth-layout.width*camera.scale)/2;
    camera.y=(viewport.clientHeight-layout.height*camera.scale)/2;
    cameraTouched=false;
    applyCamera(true);
  }

  function applyCamera(animate) {
    world.classList.toggle("ev-glide",animate && !pointers.size);
    world.style.transform="translate("+camera.x+"px,"+camera.y+"px) scale("+camera.scale+")";
    viewport.classList.toggle("ev-map-overview",camera.scale<.53);
    viewport.classList.toggle("ev-map-detail",camera.scale>=.83);
  }

  const limitedScale=scale=>Math.min(Math.max(scale,camera.fit*.88),2.25);

  function scaleAt(scale,x,y,animate=true) {
    const next=limitedScale(scale);
    camera.x=x-(x-camera.x)*next/camera.scale;
    camera.y=y-(y-camera.y)*next/camera.scale;
    camera.scale=next;
    cameraTouched=true;
    applyCamera(animate && !pointers.size);
  }

  function focus(id) {
    const point=layout.positions.get(id);
    if (!point) return;
    clearWheel();
    camera.scale=Math.max(camera.fit,viewport.clientWidth<600?.92:1.05);
    camera.x=viewport.clientWidth/2-point.x*camera.scale;
    camera.y=viewport.clientHeight/2-point.y*camera.scale;
    cameraTouched=true;
    applyCamera(true);
  }

  function centerRelation(edge) {
    const route=routeCache?.get(edgeKey(edge));
    const first=layout.positions.get(edge.from), last=layout.positions.get(edge.to);
    if (!first || !last) return;
    clearWheel();
    const horizontal=[first.x-first.w/2,last.x-last.w/2,first.x+first.w/2,last.x+last.w/2,...(route?.points.map(p=>p.x)||[])];
    const vertical=[first.y-first.h/2,last.y-last.h/2,first.y+first.h/2,last.y+last.h/2,...(route?.points.map(p=>p.y)||[])];
    const frame=(values,length)=>[Math.min(...values),Math.max(...values),length-32];
    const [x1,x2,w]=frame(horizontal,viewport.clientWidth), [y1,y2,h]=frame(vertical,viewport.clientHeight);
    camera.scale=limitedScale(Math.min(w/Math.max(1,x2-x1),h/Math.max(1,y2-y1),1.15));
    camera.x=(viewport.clientWidth-(x1+x2)*camera.scale)/2;
    camera.y=(viewport.clientHeight-(y1+y2)*camera.scale)/2;
    cameraTouched=true;
    applyCamera(true);
  }

  function controls() {
    toolbar.replaceChildren(make("div","ev-board-title",make("h2","","研究圖譜"),
      make("span","ev-board-hint","拖曳探索 · 滾輪縮放")));
    const actions=make("div","ev-tools");
    const references=button("引用連線",()=>{showReferences=!showReferences; draw(false);},"ev-text-control");
    references.setAttribute("aria-pressed",String(showReferences));
    const list=button("研究索引",()=>{showIndex=!showIndex; renderIndex(); controls();},"ev-text-control");
    list.setAttribute("aria-pressed",String(showIndex));
    const all=button("全貌",()=>{scoped=null; selected=null; renderDrawer(); draw(true);},"ev-text-control ev-fit");
    for (const [txt,ratio,accessible] of [["−",.8,"縮小"],["+",1.25,"放大"]]) {
      const control=button(txt,()=>{clearWheel();scaleAt(camera.scale*ratio,viewport.clientWidth/2,viewport.clientHeight/2);},"ev-zoom");
      control.setAttribute("aria-label",accessible);
      actions.append(control);
    }
    toolbar.append(actions);
    actions.prepend(references,list,all);
  }

  function renderIndex() {
    index.hidden=!showIndex;
    index.replaceChildren();
    if (showIndex) for (const node of data.nodes) {
      index.append(button(label(node),event=>selectNode(node,event.currentTarget,true,true),"ev-index-link"));
    }
  }

  function renderStats() {
    const best=byId.get(data.best);
    stats.replaceChildren();
    const values=[["可見研究",String(data.nodes.length)],["已准入",String(data.nodes.filter(n=>n.status==="admitted").length)],
      ["最佳 Kaggle Private AUC",best?.official ? score(best.official.private) : "—"]];
    for (const [key,value] of values) stats.append(make("div","ev-stat",make("dt","",key),make("dd","",value)));
  }

  function draw(resetCamera) {
    const scope=scoped ? new Set([...traverse(scoped,data.edges),...traverse(scoped,data.edges,true)]) : null;
    const nodes=data.nodes.filter(n=>!scope||scope.has(n.id));
    const keep=new Set(nodes.map(n=>n.id));
    const edges=data.edges.filter(edge=>keep.has(edge.from)&&keep.has(edge.to));
    const routeKey=JSON.stringify([data.best,nodes.map(node=>node.id),edges.map(edge=>[edgeKey(edge),edge.dependency])]);
    if (routeKey!==routeLayoutKey) {
      layout=evolutionLayout(nodes,edges,data.best,spotlight);
      routeCache=evolutionRoutes(layout,edges);
      routeLayoutKey=routeKey;
    }
    world.style.width=layout.width+"px";
    world.style.height=layout.height+"px";
    world.replaceChildren();
    const svg=graphic("svg",{viewBox:`0 0 ${layout.width} ${layout.height}`, "aria-label":"研究方向與關係"});
    const defs=graphic("defs");
    for (const [id,color] of [["ev-arrow","#87c5b0"],["ev-arrow-best","#f3c970"],["ev-arrow-ref","#c4d6d0"]]) {
      const marker=graphic("marker",{id,markerWidth:13,markerHeight:12,refX:12,refY:6,orient:"auto",markerUnits:"userSpaceOnUse"});
      marker.append(graphic("path",{d:"M0 0 L13 6 L0 12 L3 6 Z",fill:color,stroke:"#142e28","stroke-width":1}));
      defs.append(marker);
    }
    svg.append(defs);
    for (const cluster of layout.clusters) {
      const background=make("div","ev-cluster");
      background.style.top=cluster.top+"px";
      background.style.height=cluster.height+"px";
      world.append(background);
    }
    world.append(svg);
    const labelPositions=[];
    const activeEdge=edges.find(edge=>selected?.kind==="edge" && selected.id===edgeKey(edge));
    const selectedNode=selected?.kind==="node"?selected.id:null;
    const adjacentNodes=new Set(edges.filter(edge=>[edge.from,edge.to].includes(selectedNode)).flatMap(edge=>[edge.from,edge.to]));
    const drawn=[];
    function openHit(edge, hit, event) {
      if (!event.detail) {selectEdge(edge,hit);return;}
      const inverse=svg.getScreenCTM()?.inverse();
      if (!inverse) {selectEdge(edge,hit);return;}
      const point=new DOMPoint(event.clientX,event.clientY).matrixTransform(inverse);
      const tolerance=Math.hypot(inverse.a,inverse.b)*(event.pointerType==="touch"?15:9);
      const options=drawn.filter(item=>evolutionHit(item.route,point,tolerance)).map(item=>item.edge);
      if (options.length<2) {selectEdge(edge,hit);return;}
      selectedTrigger=hit;
      selected={kind:"choices",keys:options.map(edgeKey)};
      draw(false);
      renderDrawer(true);
    }
    // Consider all hit targets at an intersection, including the one the browser
    // put underneath the topmost transparent SVG stroke.
    function emphasize(edge, active) {
      world.classList.toggle("ev-relation-active",active);
      for (const tile of world.querySelectorAll(".ev-node")) {
        tile.classList.toggle("ev-node-related",active && [edge.from,edge.to].includes(tile.dataset.node));
      }
    }
    for (const edge of edges) {
      const highlighted=edge.dependency && spotlight.has(edge.from) && spotlight.has(edge.to);
      const adjacent=[edge.from,edge.to].includes(selectedNode);
      const active=selected?.kind==="edge" && selected.id===edgeKey(edge);
      const choosing=selected?.kind==="choices" && selected.keys.includes(edgeKey(edge));
      if (!edge.dependency && !showReferences && !adjacent && !active && !choosing) continue;
      const curve=routeCache.get(edgeKey(edge));
      if (!curve) continue;
      drawn.push({edge,route:curve});
      const stroke=graphic("path",{d:curve.d,"class":"ev-line"+
        (edge.dependency?"":" ev-line-ref")+(highlighted?" ev-line-best":"")+(active?" ev-line-selected":"")+
        (adjacent||choosing?" ev-line-adjacent":""),"data-edge":edgeKey(edge),
        "marker-end":`url(#${highlighted?"ev-arrow-best":edge.dependency?"ev-arrow":"ev-arrow-ref"})`});
      const hit=graphic("path",{d:curve.d,"class":"ev-line-hit",role:"button",tabindex:"0","data-edge":edgeKey(edge),
        "aria-label":label(byId.get(edge.from))+" 至 "+label(byId.get(edge.to))+"，"+caption(edge)});
      const mark = enabled => {
        stroke.classList.toggle("ev-line-emphasis",enabled);
        if (enabled) emphasize(edge,true);
        else if (activeEdge) emphasize(activeEdge,true);
        else emphasize(edge,false);
      };
      for (const event of ["pointerenter","focus"]) hit.addEventListener(event,()=>mark(true));
      for (const event of ["pointerleave","blur"]) hit.addEventListener(event,()=>mark(false));
      hit.addEventListener("click",event=>openHit(edge,hit,event));
      hit.addEventListener("keydown",event=>{if(event.key==="Enter"||event.key===" "){event.preventDefault();selectEdge(edge,hit);}});
      svg.append(stroke,hit);
      if (!highlighted && !active && !edge.confirmedUse) continue;
      if (labelPositions.some(point=>Math.abs(point.x-curve.x)<129&&Math.abs(point.y-curve.y)<23)) continue;
      if ([...layout.positions.values()].some(point=>Math.abs(point.x-curve.x)<point.w/2+67 &&
                                                Math.abs(point.y-curve.y)<point.h/2+18)) continue;
      labelPositions.push(curve);
      const marker=button(caption(edge),event=>selectEdge(edge,event.currentTarget),"ev-edge-label"+(highlighted?" ev-edge-best":""));
      marker.style.left=curve.x+"px";
      marker.style.top=curve.y+"px";
      marker.addEventListener("pointerenter",()=>mark(true));
      marker.addEventListener("pointerleave",()=>mark(false));
      world.append(marker);
    }
    for (const node of nodes) {
      const point=layout.positions.get(node.id);
      const best=node.id===data.best;
      const tile=button("",event=>selectNode(node,event.currentTarget,true),"ev-node"+
        (best?" ev-node-best":spotlight.has(node.id)?" ev-node-lineage":"")+
        (node.id===selectedNode?" ev-node-selected":"")+(adjacentNodes.has(node.id)?" ev-node-adjacent":""));
      tile.dataset.node=node.id;
      tile.style.cssText=`left:${point.x-point.w/2}px;top:${point.y-point.h/2}px;width:${point.w}px;height:${point.h}px`;
      const eyebrow=make("span","ev-node-kind",make("span","ev-glyph",symbols[node.mode]||"◇"),
        best?"目前最佳":(modes[node.mode] || "研究"));
      tile.append(eyebrow,make("strong","ev-node-name",label(node)),
        make("span","ev-node-action",description(node)),make("span","ev-node-result",
          node.official?score(node.official.private)+" · Private AUC":finding(node)));
      tile.setAttribute("aria-label",label(node)+(best?"，目前最佳":""));
      world.append(tile);
    }
    world.classList.remove("ev-relation-active");
    world.classList.toggle("ev-node-focus",Boolean(selectedNode));
    if (activeEdge) emphasize(activeEdge,true);
    if (!nodes.length) world.append(make("p","ev-empty","目前沒有可見研究。"));
    controls();
    renderIndex();
    if (resetCamera || !cameraTouched) fit();
    else applyCamera(false);
  }

  function selectNode(node, trigger, reveal=false, center=false) {
    if (suppressClick) return;
    selectedTrigger=trigger;
    selected={kind:"node",id:node.id};
    draw(false);
    renderDrawer(reveal);
    if (center || (reveal && camera.scale<.55)) focus(node.id);
  }

  function selectEdge(edge, trigger, locate=false) {
    if (suppressClick) return;
    selectedTrigger=trigger;
    selected={kind:"edge",id:edgeKey(edge)};
    draw(false);
    if (locate) centerRelation(edge);
    renderDrawer(true);
  }

  function sources(items, label="原始證據") {
    if (!items?.length) return null;
    return make("details","ev-sources",make("summary","",label),
      make("div","ev-source-links",...items.filter(s=>s?.href).map(s=>link(s.label||"查看來源",s.href))));
  }

  function visual(value) {
    if (!value) return null;
    if (value.type==="comparison") return make("div","ev-compare",
      make("div","",make("small","","前序"),make("p","",value.before)),make("span","ev-compare-arrow","→"),
      make("div","",make("small","","後續"),make("p","",value.after)));
    const bar=make("div","ev-blend-bar");
    for (const part of value.parts) {
      const segment=make("span","",part.weight+"%");
      segment.style.flexBasis=part.weight+"%";
      bar.append(segment);
    }
    return make("div","ev-blend",bar,make("div","ev-blend-key",
      ...value.parts.map(part=>make("span","",part.label+" · "+part.weight+"%"))));
  }

  function proof(item) {
    return make("article","ev-proof",make("h4","",item.label),visual(item.visual),
      make("p","",item.summary),sources(item.sources));
  }

  function renderDrawer(reveal=false) {
    drawer.replaceChildren();
    drawer.hidden=!selected;
    if (!selected) return;
    const selectedId=selected.id;
    const close=button("關閉證據",()=>{
      const trigger=selectedTrigger?.isConnected ? selectedTrigger : null;
      selected=null;
      renderDrawer();
      draw(false);
      const replacement=[...world.querySelectorAll("button[data-node],.ev-line-hit")].find(
        item=>item.dataset.node===selectedId || item.dataset.edge===selectedId);
      (trigger?.isConnected ? trigger : replacement || viewport).focus({preventScroll:true});
    },"ev-close");
    const head=make("header","ev-drawer-head");
    if (selected.kind==="choices") {
      const options=data.edges.filter(edge=>selected.keys.includes(edgeKey(edge)));
      if (!options.length) {selected=null;renderDrawer();return;}
      head.append(make("div","",make("h3","","選擇研究關係"),
        make("p","ev-drawer-sub","此處有多條路徑。選取來源和後續研究即可查閱證據。")),close);
      drawer.append(head,make("div","ev-related",...options.map(edge=>
        button(label(byId.get(edge.from))+" → "+label(byId.get(edge.to)),event=>selectEdge(edge,event.currentTarget,true),"ev-related-link"))));
    } else if (selected.kind==="edge") {
      const edge=data.edges.find(item=>edgeKey(item)===selected.id);
      if (!edge) {selected=null;renderDrawer();return;}
      const before=byId.get(edge.from), after=byId.get(edge.to);
      head.append(make("div","",make("p","ev-eyebrow","繼承證據"),make("h3","",caption(edge)),
        make("p","ev-drawer-sub",label(before)+" → "+label(after))),close);
      drawer.append(head);
      const items=make("div","ev-proof-grid");
      if (before.annotation?.handoff) items.append(make("article","ev-proof",
        make("h4","","前序留下的成果"),make("p","",before.annotation.handoff)));
      for (const item of edge.details.filter(d=>d.kind!=="citation")) items.append(proof(item));
      if (!edge.details.some(d=>d.kind==="acquisition")) {
        items.append(make("article","ev-proof ev-unknown",make("h4","","取得與傳送"),make("p","",
          edge.confirmedUse?"已有使用證據，原始取得途徑未確認。":"目前無可核對的取得紀錄。")));
      }
      if (!edge.details.some(d=>d.kind==="reuse"||d.kind==="change"||d.kind==="recipe"||d.kind==="revision")) {
        items.append(make("article","ev-proof ev-unknown",make("h4","","實際使用"),make("p","","目前無可核對的使用證據。")));
      }
      if (after.official) items.append(make("article","ev-proof ev-result-proof",make("h4","","後續結果"),
        make("strong","",score(after.official.private)),make("p","","Kaggle Private AUC"),
        link("查看核驗收據",after.official.href)));
      if (!after.official) items.append(make("article","ev-proof",make("h4","","後續結果"),
        make("p","",finding(after)),link("查閱核驗與評估",after.evidence.href)));
      if (after.annotation?.handoff) items.append(make("article","ev-proof",make("h4","","交付給下一輪"),
        make("p","",after.annotation.handoff),link("查閱科研材料",after.href+"#materials")));
      for (const item of edge.details.filter(d=>d.kind==="citation")) items.append(proof(item));
      drawer.append(items,make("div","ev-drawer-links",button("在圖上定位",()=>{
        centerRelation(edge);
        viewport.scrollIntoView({block:"nearest"});
      },"ev-text-control")));
      if (edge.details.some(d=>d.visual?.type==="blend")) drawer.append(make("p","ev-note","融合比例描述輸出如何組成。各分支對分數的因果貢獻需要獨立實驗。"));
    } else {
      const node=byId.get(selected.id);
      if (!node) {selected=null;renderDrawer();return;}
      const info=[modes[node.mode],node.evidence.governance,node.operator,
        new Date(node.at).toLocaleDateString("zh-TW",{timeZone:"Asia/Taipei"})].filter(Boolean).join(" · ");
      head.append(make("div","",make("p","ev-eyebrow",info),make("h3","",label(node)),make("p","ev-drawer-sub",node.title)),close);
      const grid=make("div","ev-proof-grid");
      grid.append(make("article","ev-proof",make("h4","","研究做了什麼"),
        make("p","",node.annotation?.summary || node.narrative?.action?.text || node.title),
        sources(node.annotation?.sources || [node.narrative?.action?.source])));
      grid.append(make("article","ev-proof",make("h4","","代表結果"),make("p","",finding(node)),
        node.official ? link(score(node.official.private)+" · 官方 Private AUC",node.official.href) : null,
        ...(node.evidence.verification.length ? [link(node.evidence.verification.join(" · "),node.evidence.href)] : [])));
      if (node.annotation?.handoff) grid.append(make("article","ev-proof",make("h4","","留下的資源"),make("p","",node.annotation.handoff)));
      drawer.append(head,grid);
      const related=data.edges.filter(edge=>edge.from===node.id||edge.to===node.id);
      if (related.length) drawer.append(make("div","ev-related",make("h4","","前序與延伸"),
        ...related.map(edge=>button((edge.from===node.id?"後續 · ":"前序 · ")+label(byId.get(edge.from===node.id?edge.to:edge.from)),
          event=>selectEdge(edge,event.currentTarget,true),"ev-related-link"))));
      drawer.append(make("div","ev-drawer-links",link("完整論文",node.href),link("科研材料",node.href+"#materials"),
        link("評估與核驗",node.evidence.href),
        button("聚焦此研究",()=>{scoped=node.id;draw(true);viewport.scrollIntoView({block:"nearest"});},"ev-text-control"),
        button("靠近節點",()=>focus(node.id),"ev-text-control")));
    }
    if (reveal) {
      drawer.focus({preventScroll:true});
      drawer.scrollIntoView({block:"nearest",behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"instant":"smooth"});
    }
  }

  function renderTrails() {
    summaries.replaceChildren();
    const best=byId.get(data.best);
    const bestEdges=data.edges.filter(edge=>edge.dependency&&spotlight.has(edge.from)&&spotlight.has(edge.to));
    if (best) {
      const current=make("div","ev-trail");
      current.append(make("h2","","最佳成果如何形成"));
      if (bestEdges.length) {
        const path=make("div","ev-trail-path");
        for (const node of data.nodes.filter(n=>spotlight.has(n.id))) path.append(button(label(node),
          event=>selectNode(node,event.currentTarget,true,true),"ev-trail-stop"));
        current.append(path);
      } else current.append(make("p","","目前只有此研究的官方成績可核對，上游承接仍待確認。"));
      current.append(make("p","",best.annotation?.summary || description(best)));
      summaries.append(current);
    }
    const previous=data.edges.filter(edge=>edge.confirmedUse && byId.get(edge.from)?.official && byId.get(edge.to)?.official);
    if (!previous.length) return;
    const transfer=make("div","ev-trail",make("h2","","如何重用前人的官方預測"));
    for (const edge of previous) {
      const from=byId.get(edge.from),to=byId.get(edge.to);
      transfer.append(button(score(from.official.private)+" → "+score(to.official.private),
        event=>selectEdge(edge,event.currentTarget),"ev-trail-transfer"));
    }
    summaries.append(transfer);
  }

  function clearWheel() {
    cancelAnimationFrame(wheelFrame);
    wheelFrame=0;
    wheelGoal=null;
  }

  function animateWheel() {
    const {scale,x,y}=wheelGoal;
    const remaining=scale-camera.scale;
    if (Math.abs(remaining)<.001) {
      scaleAt(scale,x,y,false);
      clearWheel();
      return;
    }
    scaleAt(camera.scale+remaining*.29,x,y,false);
    wheelFrame=requestAnimationFrame(animateWheel);
  }

  viewport.addEventListener("pointerdown",event=>{
    if(event.button!==0) return;
    if(!pointers.size) {
      dragDistance=0;
      suppressClick=false;
      clearWheel();
    }
    pointers.set(event.pointerId,{x:event.clientX,y:event.clientY});
    world.classList.remove("ev-glide");
    if(pointers.size>1) {
      suppressClick=true;
      for(const id of pointers.keys()) {
        if(!viewport.hasPointerCapture(id)) viewport.setPointerCapture(id);
      }
    }
  });
  viewport.addEventListener("pointermove",event=>{
    const before=pointers.get(event.pointerId);
    if(!before) return;
    const old=[...pointers.values()];
    pointers.set(event.pointerId,{x:event.clientX,y:event.clientY});
    const dx=event.clientX-before.x,dy=event.clientY-before.y;
    dragDistance+=Math.hypot(dx,dy);
    if(dragDistance>5) {
      suppressClick=true;
      if(!viewport.hasPointerCapture(event.pointerId)) viewport.setPointerCapture(event.pointerId);
    }
    if(pointers.size===2) {
      const [a,b]=[...pointers.values()],rect=viewport.getBoundingClientRect();
      const separation=Math.hypot(old[0].x-old[1].x,old[0].y-old[1].y);
      if(separation>0) {
        const x=(old[0].x+old[1].x)/2-rect.left,y=(old[0].y+old[1].y)/2-rect.top;
        camera.x+=dx/2;
        camera.y+=dy/2;
        scaleAt(camera.scale*Math.hypot(a.x-b.x,a.y-b.y)/separation,x+dx/2,y+dy/2,false);
      }
    } else if(pointers.size===1 && suppressClick) {
      camera.x+=dx;
      camera.y+=dy;
      cameraTouched=true;
      applyCamera(false);
    }
  });
  for(const name of ["pointerup","pointercancel","lostpointercapture"]) viewport.addEventListener(name,event=>{
    pointers.delete(event.pointerId);
    if(!pointers.size && suppressClick) window.setTimeout(()=>{if(!pointers.size) suppressClick=false;},70);
  });
  viewport.addEventListener("click",event=>{
    if(suppressClick && event.detail>0) {
      event.preventDefault();
      event.stopPropagation();
    }
  },true);
  viewport.addEventListener("wheel",event=>{
    const unit=event.deltaMode===1 ? 16 : event.deltaMode===2 ? viewport.clientHeight : 1;
    const delta=Math.max(-105,Math.min(105,event.deltaY*unit));
    if(!delta || !layout || pointers.size) return;
    event.preventDefault();
    const rect=viewport.getBoundingClientRect();
    wheelGoal={scale:limitedScale((wheelGoal?.scale ?? camera.scale)*Math.exp(-delta*.00125)),
               x:event.clientX-rect.left,y:event.clientY-rect.top};
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      scaleAt(wheelGoal.scale,wheelGoal.x,wheelGoal.y,false);
      clearWheel();
    } else if (!wheelFrame) wheelFrame=requestAnimationFrame(animateWheel);
  },{passive:false});
  viewport.addEventListener("keydown",event=>{
    if(event.target!==viewport) return;
    const moves={ArrowUp:[0,40],ArrowDown:[0,-40],ArrowLeft:[40,0],ArrowRight:[-40,0]};
    if(moves[event.key]) {
      event.preventDefault();
      camera.x+=moves[event.key][0];
      camera.y+=moves[event.key][1];
      cameraTouched=true;
      applyCamera(true);
    }
  });
  root.addEventListener("keydown",event=>{if(event.key==="Escape"&&!drawer.hidden) drawer.querySelector(".ev-close").click();});

  async function refresh() {
    const update=await exchangeReply("research-evolution");
    const next=JSON.stringify(update);
    if(next===signature) return;
    signature=next;
    data=update;
    byId=new Map(data.nodes.map(node=>[node.id,node]));
    if(!byId.has(scoped)) scoped=null;
    spotlight=traverse(data.best,data.edges.filter(edge=>edge.dependency));
    renderStats();
    draw(!cameraTouched);
    renderDrawer();
    renderTrails();
  }
  await refresh();
  const params=new URLSearchParams(location.search);
  const requested=data.edges.find(e=>e.from===params.get("from")&&e.to===params.get("to"));
  if(requested) {
    if(!requested.dependency)showReferences=true;
    selectEdge(requested,null,true);
  } else if(byId.has(params.get("node"))) selectNode(byId.get(params.get("node")),null,true,true);
  resize=new ResizeObserver(()=>{if(!cameraTouched) fit();});
  resize.observe(viewport);
  timer=window.setInterval(async()=>{
    if(!root.isConnected) {clearInterval(timer);resize.disconnect();clearWheel();return;}
    if(document.hidden||refreshBusy) return;
    refreshBusy=true;
    try { await refresh(); }
    catch (_) {
      root.replaceChildren(formalHeading("科研圖譜暫時無法更新","重新載入後可查閱最新研究。"));
      clearInterval(timer);
      resize.disconnect();
    } finally { refreshBusy=false; }
  },20000);
}
