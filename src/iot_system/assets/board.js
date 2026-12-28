// Streamlit v2 retains the component root between data updates.
export default function ({ parentElement, data, setTriggerValue }) {
  const root = parentElement.querySelector('#farm');
  const labels = ['温度', '湿度', '气压'], units = ['°C', '%', 'hPa'];
  const colors = ['#10895d','#4089cf','#9b69c8'];
  const motion = !matchMedia('(prefers-reduced-motion: reduce)').matches;
  const state = root.view ||= { house:0, metric:0, rows:[] };
  const number = (v,i) => v == null ? '–' : v.toFixed(i===2 ? 0 : 1);
  if (!root.firstChild) {
    root.innerHTML = `<div class="grid">${data.map((h,i)=>`
      <button class="house" style="--offset:${50*i}%">
        <div class="cover"><span>0${i+1} 号棚</span><strong>${h.crop}</strong><b></b></div>
        <div class="numbers">${labels.map((name,j)=>`<span><small>${name}</small><output></output><em>${units[j]}</em></span>`).join('')}</div>
      </button>`).join('')}</div>
      <div class="details">
        <section class="panel">
          <div class="tools"><div><h2></h2><small></small></div>
            <div class="tabs">${labels.map(s=>`<button>${s}</button>`).join('')}</div></div>
          <canvas role="img"></canvas>
        </section>
        <section class="panel summary"><h2>巡棚建议</h2><small></small>
          <div class="advice" aria-live="polite"></div><div class="limits"></div>
          <button class="predict">查看未来 24 小时温度 <span>→</span></button>
        </section>
      </div>`;
  }
  const find = selector => root.querySelector(selector);
  const cards = root.querySelectorAll('.house'), tabs = root.querySelectorAll('.tabs button');
  const canvas = find('canvas');
  const ctx = canvas.getContext('2d');
  let animation, observer, hover = null;
  function paint(rows, m) {
    const width=canvas.clientWidth, height=canvas.clientHeight;
    const ratio=window.devicePixelRatio || 1;
    canvas.width=width*ratio; canvas.height=height*ratio;
    ctx.scale(ratio,ratio);
    ctx.font='12px system-ui'; ctx.fillStyle='#62796f';
    const points = rows.filter(p=>p[m+2]!=null);
    if (!points.length) {ctx.fillText('暂无该指标读数', 12, 64);return;}
    const vals=points.map(p=>p[m+2]);
    const min=Math.floor(Math.min(...vals)-1),max=Math.ceil(Math.max(...vals)+1);
    const left=39, right=width-19, bottom=height-28, top=22;
    const X=t=>right+t/1440*(right-left), Y=v=>top+(max-v)/(max-min)*(bottom-top);
    ctx.lineWidth=1;ctx.strokeStyle='#e9efeb';ctx.textAlign='right';
    for(let i=0;i<=4;i++){
      const v=min+(max-min)*i/4;
      ctx.fillText(Number(v.toFixed(1)),left-9,Y(v)+4);
      ctx.beginPath();ctx.moveTo(left,Y(v));ctx.lineTo(right,Y(v));ctx.stroke();
    }
    ctx.textAlign='center';
    const [hours,minutes]=rows.at(-1)[1].split(':').map(Number);
    for(let ago=24;ago>=0;ago-=width>430?4:8){
      const hh=String((hours-ago+24)%24).padStart(2,'0');
      ctx.fillText(hh+':'+String(minutes).padStart(2,'0'),X(-ago*60),height-5);
    }
    const gradient=ctx.createLinearGradient(0,top,0,bottom);
    gradient.addColorStop(0,colors[m]+'48');gradient.addColorStop(1,colors[m]+'02');
    ctx.lineWidth=2.5;ctx.lineJoin='round';ctx.strokeStyle=colors[m];
    let start=null,end=null;
    function finish(){
      if(start===null)return;
      ctx.stroke();ctx.lineTo(end,bottom);ctx.lineTo(start,bottom);ctx.closePath();
      ctx.fillStyle=gradient;ctx.fill();start=null;
    }
    for(const p of rows){
      const value=p[m+2];
      if(value==null){finish();continue;}
      end=X(p[0]);
      if(start===null){start=end;ctx.beginPath();ctx.moveTo(end,Y(value));}
      else ctx.lineTo(end,Y(value));
    }
    finish();
    const near=hover===null ? points.at(-1) : points.reduce((a,b)=>
      Math.abs(X(b[0])-hover)<Math.abs(X(a[0])-hover)?b:a);
    const x=X(near[0]), y=Y(near[m+2]);
    ctx.fillStyle=colors[m];ctx.beginPath();ctx.arc(x,y,5,0,Math.PI*2);ctx.fill();
    ctx.strokeStyle='white';ctx.lineWidth=2;ctx.stroke();
    if(hover!==null){
      const center=Math.max(65,Math.min(width-65,x));
      const pos=y<48?y+14:y-39;
      ctx.fillStyle='#193d30';ctx.beginPath();ctx.roundRect(center-62,pos,124,29,10);ctx.fill();
      ctx.fillStyle='white';ctx.fillText(near[1]+'   '+number(near[m+2],m)+' '+units[m],center,pos+19);
    }
  }
  function update(){
    const i=state.house,m=state.metric,h=data[i],rows=h.rows;
    cards.forEach((c,j)=>c.setAttribute('aria-pressed',i===j));
    tabs.forEach((c,j)=>c.setAttribute('aria-pressed',m===j));
    find('h2').textContent=h.crop+'棚 · '+labels[m]+'趋势';
    find('.tools small').textContent='近 24 小时（'+units[m]+'）  '+(h.time||'等待数据');
    find('.summary small').textContent=h.site+' / '+h.device;
    const advice=find('.advice');
    advice.classList.toggle('warn',!!h.issues.length);
    const missing=!rows.length || rows.at(-1).slice(2,4).includes(null);
    advice.innerHTML=h.issues.length?h.issues.map(([n,a])=>`<b>${n}</b><p>${a}。</p>`).join(''):
      missing?'<b>等待温湿度读数</b><p>检查回放范围和采集状态。</p>':
      '<b>温湿度在演示范围内</b><p>保持日常巡查，留意夜间温度变化。</p>';
    find('.limits').innerHTML=`<span>温度 ${h.limits[0].join('–')} °C</span><span>湿度 ${h.limits[1].join('–')} %</span>`;
    find('.predict').disabled=!rows.length;
    canvas.setAttribute('aria-label',h.crop+'棚最近 24 小时'+labels[m]+'曲线');
    paint(rows,m);
  }
  cards.forEach((c,i)=>{
    c.onclick=()=>{state.house=i;update();};
    const h=data[i],last=h.rows.at(-1),badge=c.querySelector('b');
    badge.textContent=h.issues[0]?.[0]||(!last?'暂无数据':last.slice(2,4).includes(null)?'数据不全':'正常');
    badge.classList.toggle('warn',!!h.issues.length);
    c.title=h.time || '等待入库';
  });
  tabs.forEach((b,i)=>b.onclick=()=>{state.metric=i;update();});
  find('.predict').onclick=()=>setTriggerValue('forecast',state.house);
  canvas.onpointermove=e=>{hover=e.offsetX;paint(data[state.house].rows,state.metric);};
  canvas.onpointerleave=()=>{hover=null;paint(data[state.house].rows,state.metric);};
  const start=performance.now(),old=state.rows,outputs=root.querySelectorAll('output');
  function tick(time){
    const k=motion?Math.min(1,Math.max(0,(time-start)/430)):1;
    const blend=(v,b)=>v==null||b==null?v:b+(v-b)*k;
    outputs.forEach((el,n)=>{
      const i=Math.floor(n/3),j=n%3,v=data[i].rows.at(-1)?.[j+2];
      el.textContent=number(blend(v,old[i]?.at(-1)?.[j+2]),j);
    });
    const i=state.house,now=data[i].rows;
    if(old[i]?.length && now.length && hover===null){
      const delta=now.length-old[i].length;
      const shift=old[i].at(-1)[1]===now.at(-1)[1]?0:1;
      const animated=now.map((p,n)=>{
        const previous=old[i][n-delta+shift];
        return [p[0],p[1],...p.slice(2).map((v,j)=>blend(v,previous?.[j+2]))];
      });
      paint(animated,state.metric);
    }
    if(k<1)animation=requestAnimationFrame(tick);
  }
  update();tick(start);
  state.rows=data.map(h=>h.rows);
  observer=new ResizeObserver(()=>paint(data[state.house].rows,state.metric));observer.observe(canvas);
  return ()=>{cancelAnimationFrame(animation);observer.disconnect();};
}
