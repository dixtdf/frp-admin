'use strict';
'require view';
'require rpc';
'require ui';
'require poll';

const zh = /^zh/i.test(document.documentElement.lang || navigator.language);
const t = (cn, en) => zh ? cn : en;
const api = (method, params) => rpc.declare({object:'frp-admin',method,params,reject:true});
const status = api('status',[]);
const read = api('read',['role','source']);
const write = api('write',['role','text','revision','action']);
const service = api('service',['role','action']);
const labels = {
 missing:t('未找到配置或程序','File or program missing'), invalid:t('配置校验失败，请检查语法及字段','Invalid configuration'),
 conflict:t('配置已更改，请重新载入后再编辑','Configuration changed. Reload first.'),
 busy:t('正在应用远程配置，请稍后重试','Configuration transaction in progress'),
 large:t('配置不能为空且不得超过 96 KiB','Expected 1 byte to 96 KiB'),
 write:t('无法写入配置','Write failed'), restart:t('启动失败，请检查配置','Service failed. Check settings.')
};
function result(x) {
 if(x.error) throw Error(labels[x.error] || x.error);
 return x;
}
function notify(text,bad) { ui.addNotification(null,E('p',{},[String(text)]),bad?'error':'info'); }
function download(name,data){
 const href=URL.createObjectURL(new Blob([data],{type:'text/plain'}));
 E('a',{href,download:name}).click();
 setTimeout(()=>URL.revokeObjectURL(href),3000);
}
function button(label,fn,style){
 return E('button',{type:'button',class:'cbi-button '+(style||''),click:async function(){
  this.disabled=true;
  try { await fn(); } catch(e){ notify(e.message,true); } finally { this.disabled=false; }
 }},[label]);
}
function panel(role,initial){
 const title=role==='frpc'?t('客户端 frpc','Client frpc'):t('服务端 frps','Server frps');
 if(!initial.installed) return E('p',{},[title+' · '+t('未安装','Not installed')]);
 let base='',revision='',snapshot={},enabled=false;
 const summary=E('div',{class:'frp-stats'});
 const area=E('textarea',{class:'frp-code',rows:20,spellcheck:'false',wrap:'off','aria-label':title+' TOML'});
 const gutter=E('pre',{class:'frp-lines','aria-hidden':'true'});
 const preview=E('pre',{class:'frp-preview'});
 const upload=E('input',{type:'file',accept:'.toml',style:'display:none'});
 const toggle=E('input',{type:'checkbox',change:()=>control(toggle.checked?'start':'stop').catch(e=>{toggle.checked=enabled;notify(e.message,true);})});
 const editor=E('div',{class:'frp-editor'},[gutter,area]);
 const mark=E('small');
 function update(){
  gutter.textContent=area.value.split('\n').map((_,i)=>i+1).join('\n');
  mark.textContent=area.value===base?'':t('未保存','Unsaved');
  preview.replaceChildren();
 }
 function display(data){
  enabled=!!data.enabled;toggle.checked=enabled;
  let d={};try{d=JSON.parse(data.detail||'{}');}catch(e){}
  snapshot={version:data.version,pid:data.pid,rss:data.rss,enabled,detail:d};
  const items=[
   [t('服务','Service'),data.pid?t('运行中','Running'):t('已停止','Stopped')],
   [t('版本','Version'),data.version],
   ['PID',data.pid],['RAM',data.rss?data.rss+' KiB':'—'],
   [t('运行时间','Uptime'),d.uptime!=null?Math.floor(d.uptime/60)+' min':'—'],
   [t('映射','Proxies'),d.proxies],
   [t('连接','Connection'),d.online==null?'—':d.online?t('已连接','Connected'):t('未连接','Disconnected')],
   [t('设备','Device'),d.label ? d.label+' · '+d.clientID : d.clientID],
   [t('服务器','Server'),d.server],
   [t('管理状态','Management'),d.registered?t('已注册','Registered'):d.mode],
   [t('已应用','Applied'),d.applied==null?'—':'v'+d.applied],
   [t('异常','Errors'),d.failed],
   [t('最近错误','Last error'),d.error]
  ];
  summary.replaceChildren(...items.filter(x=>x[1]!==undefined&&x[1]!==''&&x[1]!=='—').map(x=>E('div',{},[E('small',{},[x[0]]),E('strong',{},[String(x[1])])])));
 }
 async function refresh(){display((await status())[role]);}
 async function control(action){result(await service(role,action));await refresh();}
 async function load(source){
  if(source==='current'&&area.value!==base&&!window.confirm(t('放弃本地编辑？','Discard edits?')))return;
  const data=result(await read(role,source));
  if(source==='current'){base=data.text;revision=data.revision;}
  area.value=data.text.replace('@ID@',()=>base.match(/^clientID\s*=\s*"([^"]+)"/m)?.[1]||'OpenWrt-'+crypto.getRandomValues(new Uint32Array(1))[0].toString(16));
  update();
 }
 async function save(action){
  if(area.readOnly)return;
  const controls=section.querySelectorAll('.frp-write button');
  area.readOnly=true;
  controls.forEach(el=>el.disabled=true);
  try {
  const submitted=area.value;
  const data=result(await write(role,submitted,revision,action));
  if(action!=='verify'){base=submitted;revision=data.revision;update();}
  notify(action==='verify'?t('校验通过','Valid configuration'):t('已保存','Saved'));
  await refresh();
  } finally {
   controls.forEach(el=>el.disabled=false);
   area.readOnly=false;
  }
 }
 function inspect(diff){
  const old=base.split('\n'),lines=area.value.split('\n');
  const hide=s=>/password|secret|token|key|authorization|proxyurl/i.test(s)?s.split('=')[0]+'= "••••"':s;
  preview.replaceChildren();
  for(let i=0;i<Math.max(old.length,lines.length);i++){
   const line=lines[i]||'';
   if(diff){
    if(old[i]===lines[i])continue;
    if(old[i]!=null)preview.append(E('span',{style:'color:#d25555'},['- '+hide(old[i])+'\n']));
    if(lines[i]!=null)preview.append(E('span',{style:'color:#159966'},['+ '+hide(line)+'\n']));
   }else{
    const s=hide(line),n=s.indexOf('=');
    preview.append(E('span',{style:'color:'+(/^\s*#/.test(s)?'#87948f':'#418bdf')},[n<0?s:s.slice(0,n)]),document.createTextNode((n<0?'':s.slice(n))+'\n'));
   }
  }
 }
 area.addEventListener('input',update);
 area.addEventListener('scroll',()=>gutter.scrollTop=area.scrollTop);
 area.addEventListener('keydown',e=>{if(e.key==='Tab'){e.preventDefault();area.setRangeText('  ',area.selectionStart,area.selectionEnd,'end');update();}});
 upload.addEventListener('change',async()=>{if(upload.files[0]){area.value=await upload.files[0].text();update();}});
 display(initial);
 load('current').catch(e=>notify(e.message,true));
 poll.add(refresh,5);
 const section=E('section',{class:'cbi-section frp-panel'},[
  E('h3',{},[title]),
  E('div',{class:'frp-bar'},[
    E('label',{},[toggle,' '+t('启用并开机启动','Enable and start at boot')]),
    button(t('重启','Restart'),()=>control('restart')),button(t('刷新','Refresh'),refresh),
    button(t('导出诊断','Export diagnostics'),()=>download(role+'-status.json',JSON.stringify(snapshot,null,2))),
    button(t('状态日志','Status log'),()=>{preview.textContent=(snapshot.detail.events||[]).join('\n')||'—';})
  ]),summary,
  E('h4',{},['TOML · '+t('完整配置','Full configuration'),' ',mark]),
  E('div',{class:'frp-bar'},[
    button(t('载入','Reload'),()=>load('current')),button(t('默认模板','Defaults'),()=>load('default')),
    button(t('上一版','Previous'),()=>load('previous')),button(t('从原版导入','Import original'),()=>load('original')),
    upload,button(t('导入','Import'),()=>upload.click()),button(t('导出','Export'),()=>download(role+'.toml',area.value)),
    button(t('全屏','Full screen'),()=>section.classList.toggle('frp-full'))
  ]),editor,
  E('div',{class:'frp-bar frp-write'},[
    button(t('脱敏预览','Masked preview'),()=>inspect(false)),button(t('对比','Diff'),()=>inspect(true)),
    button(t('校验配置','Validate'),()=>save('verify')),button(t('保存','Save'),()=>save('save'),'cbi-button-save'),
    button(t('保存并应用','Save and apply'),()=>save('apply'),'cbi-button-apply')
  ]),preview
 ]);
 return section;
}
return view.extend({
 load:()=>status(),
 render:data=>E('div',{},[
  E('h2',{},['FRP Admin']),
  E('style',{},[`
   .frp-panel{padding:1rem}.frp-bar,.frp-stats{display:flex;flex-wrap:wrap;gap:.6rem;align-items:center;margin:.8rem 0}
   .frp-stats>div{min-width:8rem;border-inline-start:3px solid #4693ea;padding:0 .7rem;overflow-wrap:anywhere}
   .frp-stats strong{display:block}.frp-editor{display:flex;min-width:0}
   .frp-panel .frp-code,.frp-panel .frp-lines{margin:0;padding:10px;font:14px/21px monospace;white-space:pre;border:1px solid #8886;border-radius:0;height:22rem;box-sizing:border-box}
   .frp-panel .frp-lines{overflow:hidden;text-align:right;opacity:.65;width:4rem}
   .frp-panel .frp-code{flex:1;min-width:0;resize:none;tab-size:2}
   .frp-preview{max-height:18rem;overflow:auto;white-space:pre}.frp-preview:empty{display:none}
   .frp-panel.frp-full{position:fixed;inset:0;z-index:5000;overflow:auto;margin:0;background:Canvas;color:CanvasText}
   .frp-full .frp-code,.frp-full .frp-lines{height:60vh}
  `]),panel('frpc',data.frpc),panel('frps',data.frps)
 ]),
 handleSave:null,handleSaveApply:null,handleReset:null
});
