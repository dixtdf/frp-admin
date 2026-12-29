'use strict';
'require view';
'require rpc';
'require ui';
'require poll';

const zh = /^zh/i.test(document.documentElement.lang || navigator.language);
const t = (cn, en) => zh ? cn : en;
const asset = name => L.resource('frp-admin/' + name) + '?v=@PACKAGE@';
const api = (method, params) => rpc.declare({object:'frp-admin', method, params, reject:true});
const status = api('status', []);
const read = api('read', ['role','source']);
const write = api('write', ['role','text','revision','action']);
const service = api('service', ['role','action']);
const releases = 'https://github.com/dixtdf/frp-admin/releases';
const labels = {
 missing:t('未找到配置或程序','File or program missing'),
 invalid:t('配置校验失败，请检查语法及字段','Invalid configuration. Check syntax and fields.'),
 conflict:t('磁盘配置已更改，请对比后重新载入','Configuration changed on disk. Compare before reloading.'),
 busy:t('配置正在写入或等待确认，请稍后重试','Configuration transaction in progress'),
 large:t('配置不能为空且不得超过 96 KiB','Expected 1 byte to 96 KiB'),
 write:t('无法写入配置','Write failed'), disabled:t('服务已禁用','Service disabled'),
 restart:t('启动失败，请检查已保存的配置','Startup failed. Check saved settings.'),
 started:t('服务已启动','Service started'), starting:t('正在启动','Starting'),
 connected:t('已连接','Connected'), authenticated:t('已认证','Authenticated'),
 disconnected:t('连接中断','Disconnected'), restarting:t('正在重启','Restarting'),
 registered:t('已注册','Registered'), applied:t('已应用','Applied'), confirmed:t('已确认','Confirmed'),
 'clients changed':t('在线客户端数量变化','Client count changed'),
 'rolled back':t('已回退','Rolled back'), 'login failed':t('登录失败','Login failed'),
 'apply failed':t('应用失败','Apply failed'), 'management registration rejected':t('管理注册被拒绝','Registration rejected'),
 'invalid full configuration':t('完整配置无效','Invalid full configuration'),
 'management requires a client ID and verified TLS (CA or server pin)':t('托管需要客户端 ID 和已验证的 TLS','Management requires a client ID and verified TLS')
};
function checked(x) {
 if (x.error) throw Object.assign(new Error(labels[x.error] || x.error),{code:x.error,line:x.line});
 return x;
}
function el(tag, cls, ...children) {
 const node = E(tag, cls ? {class:cls} : {});
 for (const child of children) if (child != null) node.append(child);
 return node;
}
function box(cls,...children) { return el('div',cls,...children); }
function link(label, href) {
 const a=el('a','fa-link',label);
 a.href=href; a.target='_blank'; a.rel='noopener noreferrer';
 return a;
}
function button(label, fn, cls='') {
 const b=el('button','fa-btn '+cls,label);
 b.type='button';
 b.addEventListener('click',async()=>{
  if (b.disabled) return;
  b.disabled=true;
  try { await fn(); }
  catch(e) { ui.addNotification(null,el('p','',e.message),'error'); }
  finally { b.disabled=false; b.closest(".frp-panel")?.dispatchEvent(new Event("frp-sync")); }
 });
 return b;
}
function download(name,data) {
 const href=URL.createObjectURL(new Blob([data],{type:'text/plain'}));
 const a=el('a'); a.href=href; a.download=name; a.click();
 setTimeout(()=>URL.revokeObjectURL(href),3000);
}
function css(name) {
 if (document.getElementById('frp-'+name)) return;
 const l=el('link'); l.rel='stylesheet'; l.id='frp-'+name; l.href=asset(name);
 document.head.append(l);
}
let library;
function tools() {
 if (!library) library=new Promise((resolve,reject)=>{
  css('editor.css');
  const js=el('script'); js.src=asset('editor.js');
  js.onload=()=>resolve(window.frpEditor);
  js.onerror=()=>{ library=null; reject(Error(t('编辑器加载失败，请刷新页面','Editor unavailable. Reload the page.'))); };
  document.head.append(js);
 });
 return library;
}
const hiddenValue='••••••';
function masked(text) {
 // Unknown fields, inline tables, comments and multiline payloads are private by default.
 let multiline=false;
 return text.split('\n').map(line=>{
  if (/"""|'''/.test(line)) multiline=true;
  if (!line.trim()) return '';
  if (multiline) return hiddenValue;
  if (/^\s*\[\[?[\w.-]+\]\]?\s*$/.test(line)) return line;
  if (/^\s*#/.test(line)) return '# …';
  const m=line.match(/^(\s*([\w.-]+)\s*=\s*)(.*)$/);
  if (!m) return hiddenValue;
  const safe=/^(serverAddr|serverPort|bindAddr|bindPort|clientID|adminMode|adminLowPower|adminInterval|adminPortReuse|adminAutoCert|loginFailExit|localIP|localPort|remotePort|type|enabled|webServer\.(addr|port)|transport\.(protocol|tcpMux|poolCount|tls\.(enable|force|useSystemCa))|protocol|tcpMux|poolCount|useSystemCa|enable|level|log\.level|auth\.method)$/i;
  const scalar=/^(?:true|false|\d+|"[a-zA-Z0-9._:\[\]-]*"|'[a-zA-Z0-9._:\[\]-]*')\s*$/;
  return m[1]+(safe.test(m[2]) && scalar.test(m[3]) ? m[3] : '"'+hiddenValue+'"');
 });
}
function preview(text) {
 const frag=document.createDocumentFragment();
 masked(text).forEach((line,i)=>{
  const split=line.indexOf('=');
  const row=box('fa-line',el('span','fa-ln',String(i+1)));
  row.append(split<0 ? el('span','fa-key',line) : el('span','',el('span','fa-key',line.slice(0,split)),line.slice(split)));
  frag.append(row);
 });
 return frag;
}
async function differences(a,b) {
 const {diff}=await tools();
 const left=masked(a), right=masked(b);
 const parts=diff.diffArrays(a.split('\n'),b.split('\n'),{timeout:300,maxEditLength:2000});
 if (!parts) return el('p','',t('差异过大，请分别查看脱敏预览','Large change. Review the masked versions separately.'));
 const out=el('pre','fa-diff');
 let x=0,y=0;
 for (const part of parts) {
  if (part.removed || part.added) {
   const lines=part.added?right.slice(y,y+part.count):left.slice(x,x+part.count);
   out.append(el('span',part.added?'fa-plus':'fa-minus',lines.map(l=>(part.added?'+ ':'− ')+l+'\n').join('')));
  }
  if (!part.added) x+=part.count;
  if (!part.removed) y+=part.count;
 }
 if (!out.childNodes.length) out.textContent=t('没有差异','No differences');
 return out;
}
function duration(sec) {
 if (sec==null) return '—';
 return (sec>=86400 ? Math.floor(sec/86400)+t('天 ','d '):'')+
  (sec>=3600 ? Math.floor(sec/3600)%24+t('小时 ','h '):'')+
  (sec>=60 ? Math.floor(sec/60)%60+t('分','m'):sec+t('秒','s'));
}
function dashboard(d) {
 if (!d || !d.webPort) return null;
 const host=d.webAddr || '127.0.0.1';
 if (/^(127\.|localhost$|::1$)/i.test(host)) return el('span','fa-muted',t('面板仅监听回环地址','Local dashboard only'));
 const target=['0.0.0.0','::'].includes(host)?location.hostname:host;
 if (!/^[\w.:[\]-]+$/.test(target)) return null;
 const addr=target.includes(':') && !target.startsWith('[')?'['+target+']':target;
 return link(t('打开管理面板 ↗','Dashboard ↗'),(d.tls?'https':'http')+'://'+addr+':'+d.webPort+'/static/#/');
}
function menu(title, ...actions) {
 const pop=box('fa-pop',...actions);
 const m=el('details','fa-menu',el('summary','fa-btn',title+' ▾'),pop);
 m.addEventListener('toggle',()=>{
  if (!m.open) return;
  for (const other of m.closest('.frp-panel').querySelectorAll('details.fa-menu[open]')) if(other!==m) other.open=false;
  pop.style.transform='';
  const b=pop.getBoundingClientRect();
  const x=b.left<8?8-b.left:Math.min(0,innerWidth-b.right-8);
  pop.style.transform='translateX('+x+'px)';
 });
 m.addEventListener('click',e=>{ if(e.target.closest('button'))m.open=false; });
 m.addEventListener('focusout',e=>{ if(e.relatedTarget && !m.contains(e.relatedTarget))m.open=false; });
 return m;
}
function panel(role, platform, refresh) {
 const client=role==='frpc', title=client?t('客户端','Client'):t('服务端','Server');
 let data=platform[role], d={}, base='', revision='', draft='', remote=null;
 let cm=null, locked=false, loaded=false, visible=false, fetching=false, pending=false, operation=null;
 const root=el('section','frp-panel'); root.dataset.role=role;
 const serviceBox=box('fa-card'), stage=box('fa-card fa-stage');
 const info=box('fa-note'), conflict=box('fa-conflict'), mark=el('span','fa-muted');
 info.setAttribute('role','status'); conflict.setAttribute('role','alert');
 const screen=box('fa-screen'), raw=box('fa-raw'), maskedBox=box('fa-masked');
 const views=[box('fa-config'),box('fa-events'),box('fa-history')];
 const compare=box('fa-compare'), tabbar=box('fa-tabs');
 const main=views[0], log=views[1], history=views[2];
 const banner=box('fa-message'), head=box('fa-row'), metrics=box('fa-metrics'), badges=box('fa-row fa-badges');
 const meta=box('fa-meta'), versions=box('fa-check'), address=box('fa-identity');
 const check=button(t('检查更新','Check updates'),checkVersion);
 const more=el('details','fa-details',el('summary','',t('运行信息与升级','Runtime & updates')),meta,versions);
 const toggle=E('input',{type:'checkbox','aria-label':t('启用并开机启动','Enable and start at boot')});
 const run=el('strong','fa-run'), build=el('span','fa-muted');
 const restart=button(t('重启','Restart'),()=>control('restart'));
 const toggleLabel=el('label','fa-switch',toggle,el('span',''),t('启用并开机启动','Enable and start at boot'));
 toggle.addEventListener('change',()=>control(toggle.checked?'start':'stop').catch(e=>{toggle.checked=!!data.enabled; message(e.message,true);}));
 const dirty=()=>loaded && draft!==base;
 const ask=()=>!dirty() || window.confirm(t('将覆盖未保存的编辑，继续吗？','Replace unsaved edits?'));
 function message(text,bad=false) {
  info.textContent=text; info.classList.toggle('fa-error',bad);
 }
 function snapshot() {
  const {version,pid,rss,enabled,package:pkg}=data;
  const {build,online,registered,applied,proxies,failed,uptime,mode,error,events}=d;
  return {role,version,pid,rss,enabled,pkg,build,online,registered,applied,proxies,failed,uptime,mode,error,events};
 }
 function row(k,v) {return box('fa-cell',el('span','fa-muted',k),el('strong','',String(v==null||v===''?'—':v)));}
 function badge(label,ok) {return el('span','fa-badge '+(ok?'fa-good':''),label);}
 head.append(el('h3','',title+' '+role),run,build,el('span','fa-spacer'),toggleLabel,restart,
  menu(t('更多','More'),button(t('刷新','Refresh'),refresh),button(t('导出诊断','Export diagnostics'),()=>download(role+'-status.json',JSON.stringify(snapshot(),null,2)))));
 const pkgName='openwrt-'+platform.arch+'.tar';
 const guide=link(t('安装说明 ↗','Package guide ↗'),'https://github.com/dixtdf/frp-admin/blob/main/docs/openwrt.md');
 const updateText=box('fa-muted');
 versions.append(box('fa-row',check,guide),updateText,el('p','fa-muted',
  platform.manager==='apk'?t('使用本次发行公钥验证 APK，再用 apk 升级。','Verify APKs with this release’s key before upgrading via apk.'):
  t('验证软件源签名和包摘要，再用 opkg 安装 IPK。','Verify the feed signature and checksums before installing IPKs with opkg.')));
 async function checkVersion() {
  const stop=new AbortController(), timer=setTimeout(()=>stop.abort(),12000);
  try {
   const res=await fetch('https://api.github.com/repos/dixtdf/frp-admin/releases/latest',{credentials:'omit',referrerPolicy:'no-referrer',signal:stop.signal});
   if (!res.ok) throw Error();
   const release=await res.json();
   const version=v=>/^v?(\d+)\.(\d+)\.(\d+)(?:-admin\.|-r)(\d+)$/.exec(v)?.slice(1).map(Number);
   const from=version(data.package), to=version(release.tag_name);
   if (!from || !to || !release.assets.some(x=>x.name===pkgName)) throw Error();
   const first=to.findIndex((n,i)=>n!==from[i]);
   const newer=first>=0 && to[first]>from[first];
   updateText.replaceChildren(newer?t('可升级到 ','Update available '):t('当前包已是最新或更高版本。','Package is up to date. '),
    link(release.tag_name+' · '+pkgName,releases+'/tag/'+release.tag_name));
  } catch(e) { updateText.replaceChildren(t('无法自动确认，请核对 ','Check manually '),link(pkgName,releases+'/latest')); }
  finally {clearTimeout(timer);}
 }
 serviceBox.append(head,badges,address,metrics,banner,more);
 function display(next) {
  data=next;
  try { d=JSON.parse(data.detail||'{}'); } catch { d={}; }
  const up=!!data.pid, mode=d.mode||'merge';
  const synced=d.runningDigest && d.runningDigest===data.revision;
  const state=operation ? t('正在切换','Updating') : up?t('运行中','Running'):data.enabled?t('等待启动','Waiting for startup'):t('已停止','Stopped');
  run.textContent=state;
  build.textContent=d.build && d.build!=='development'?d.build:data.package;
  run.classList.toggle('fa-on',up);
  toggle.checked=pending && operation && ['start','stop'].includes(operation.action)?operation.action==='start':!!data.enabled;
  toggle.disabled=locked||!!operation;
  restart.disabled=!data.enabled||!up||locked||!!operation;
  badges.replaceChildren(); address.replaceChildren();
  if (client) {
   const management=mode==='local'?t('本地模式','Local'):mode==='full'?t('全托管','Full management'):t('合并模式','Merge');
   badges.append(badge(d.online?labels.connected:t('未连接','Disconnected'),d.online),
    badge(d.registered?labels.registered:t('未注册','Unregistered'),d.registered),
    badge(d.mode!=null?management:'—',d.registered));
   address.append(el('strong','',d.label||d.clientID||'—'),el('span','fa-muted',d.server||'—'));
   metrics.replaceChildren(row(t('映射','Proxies'),d.proxies),row(t('异常','Errors'),d.failed),
    row(t('内存','Memory'),data.rss?(data.rss/1024).toFixed(1)+' MiB':null),row(t('运行时间','Uptime'),duration(d.uptime)));
  } else {
   const l=d.listener||{};
   address.append(el('span','',t('控制端口 ','Control port ')+(l.bindPort||'—')),el('span','',t('面板端口 ','Dashboard port ')+(l.webPort||'—')+(l.shared?t('（复用）',' (shared)'):'')));
   const url=dashboard(l);
   if (url) address.append(url);
   metrics.replaceChildren(row(t('在线客户端','Online clients'),l.clients),row(t('在线托管','Managed online'),l.managed),
    row(t('活跃映射','Live proxies'),l.metrics===false?null:d.proxies),row(t('当前连接','Connections'),l.metrics?l.connections:null));
  }
  meta.replaceChildren(row(t('系统','System'),platform.firmware),row(t('架构','Architecture'),platform.arch),
   row(t('安装包','Package'),platform.manager+' · '+data.package),row('LuCI',platform.luci),
   row(t('上游版本','Upstream'),data.version),row(t('运行版本','Running build'),d.build),row('PID',data.pid),
   ...(client?[row('Client ID',d.clientID),row(t('已应用修订','Applied revision'),d.applied)]:
   [row(t('内存','Memory'),data.rss?(data.rss/1024).toFixed(1)+' MiB':null),row(t('运行时间','Uptime'),duration(d.uptime))]));
  banner.classList.toggle('fa-error',!!d.error);
  banner.textContent=d.error?(labels[d.error]||d.error):client && mode==='full' && d.registered?
   (synced?t('运行配置与文件一致','Running configuration matches the file'):
    d.runningDigest?t('文件与运行配置不同','Running configuration differs from file'):t('等待配置摘要','Awaiting configuration digest')):'';
  const events=(d.events||[]).slice().reverse();
  log.replaceChildren(...events.map(item=>{
   const [stamp,...rest]=item.split(' '), msg=rest.join(' ');
   return box('fa-event',el('time','fa-muted',stamp),labels[msg]||msg);
  }));
  if (!events.length) log.append(t('暂无运行事件','No runtime events'));
  if (operation && !pending) {
   const stop=operation.action==='stop';
   const fresh=operation.action==='start'||data.pid!==operation.pid;
   if (stop?!up:up&&fresh&&d.online&&(!operation.managed||d.registered)) {
    message(stop?t('服务已停止','Service stopped'):d.registered?t('服务运行中，已注册','Running and registered'):t('服务运行中','Service running'));
    operation=null;
   } else if (Date.now()-operation.start>30000) {
    operation=null;
    message(t('尚未确认服务恢复，请检查状态和日志','Recovery not confirmed. Check status and logs.'),true);
   }
   if (!operation) {run.textContent=up?t('运行中','Running'):t('已停止','Stopped');toggle.disabled=locked; restart.disabled=!up||!data.enabled||locked;}
  }
  syncButtons();
 }
 async function control(action) {
  if (locked||operation) return;
  if (dirty() && action!=='stop' && !window.confirm(t('将使用已保存的配置启动，保留当前草稿。继续吗？','Start with saved settings and keep this draft?'))) { toggle.checked=!!data.enabled; return; }
  operation={action,start:Date.now(),managed:d.registered,pid:data.pid};
  pending=true; display(data);
  try { checked(await service(role,action)); }
  catch(e) {operation=null; message(e.message,true);}
  finally {pending=false; await refresh();}
 }
 const enter=button(t('编辑原文','Edit source'),()=>edit(true),'fa-primary');
 const conceal=button(t('隐藏原文','Hide source'),()=>edit(false));
 const wrap=button(t('自动换行','Wrap'),()=>{cm.setOption('lineWrapping',!cm.getOption('lineWrapping'));wrap.setAttribute('aria-pressed',cm.getOption('lineWrapping'));});
 const search=E('input',{type:'search',placeholder:t('查找','Find'),'aria-label':t('查找','Find')});
 const findBar=box('fa-row fa-search',search,button('↑',()=>find(true)),button('↓',()=>find(false)),wrap);
 function find(back) {
  if (!search.value) return search.focus();
  const next=pos=>cm.getSearchCursor(search.value,pos,true);
  let cursor=next(cm.getCursor(back?'from':'to'));
  if (!cursor.find(back)) {
   cursor=next(back?{line:cm.lastLine(),ch:cm.getLine(cm.lastLine()).length}:{line:0,ch:0});
   if (!cursor.find(back)) return message(t('没有匹配项','No match'));
  }
  cm.setSelection(cursor.from(),cursor.to()); cm.scrollIntoView(cursor.from());
 }
 search.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();find(e.shiftKey);}};
 const historyBtn=button(t('刷新历史','Refresh history'),()=>showHistory());
 const diffBtn=button(t('对比','Compare'),async()=>showDiff(base,draft));
 const full=button(t('全屏','Full screen'),()=>fullscreen(!stage.classList.contains('fa-full')));
 const apply=button(t('保存并应用','Save and apply'),()=>save('apply'),'fa-primary');
 const saveOnly=button(t('保存','Save'),()=>save('save'));
 const verify=button(t('校验','Validate'),()=>save('verify'));
 const footer=box('fa-footer',mark,el('span','fa-spacer'),verify,saveOnly,apply);
 const files=E('input',{type:'file',accept:'.toml',hidden:'hidden'});
 files.onchange=async()=>{
  const file=files.files[0]; files.value='';
  if (!file || locked) return;
  if (!file.size || file.size>98304) return message(labels.large,true);
  try {const content=await file.text(); if (!locked && ask()) replace(content);}
  catch {message(labels.missing,true);}
 };
 const fileMenu=menu(t('文件','File'),
  button(t('重新载入','Reload'),()=>loadCurrent(true)),
  button(t('导入 TOML','Import TOML'),()=>files.click()),
  button(t('从原版导入','Import original'),()=>source('original')),
  button(t('导出原文','Export source'),()=>{
   if (window.confirm(t('导出文件包含凭据，请妥善保管。继续吗？','Export includes credentials. Continue?'))) download(role+'.toml',draft);
  }));
 const templates=menu(t('模板','Templates'),
  button(t('默认配置','Defaults'),()=>source('default')),
  button(client?t('追加 TCP 示例','Append TCP example'):t('追加虚拟主机示例','Append vhost example'),()=>{
   if (locked) return;
   const sample=client?'\n# [[proxies]]\n# name = "web"\n# type = "tcp"\n# localPort = 8080\n# remotePort = 18080':'\n# vhostHTTPPort = 10080\n# vhostHTTPSPort = 10443';
   replace(client?draft+sample:sample.trim()+'\n'+draft);
   return edit(true);
  }));
 const bar=box('fa-row fa-tools',enter,conceal,el('span','fa-spacer'),diffBtn,templates,fileMenu,full,files);
 const tabs=[t('完整配置','Configuration'),t('运行日志','Events'),t('配置历史','History')].map((s,i)=>button(s,()=>select(i)));
 tabbar.append(...tabs);
 function select(i) {
  if(i && !raw.hidden) edit(false);
  views.forEach((v,j)=>{v.hidden=i!==j;tabs[j].setAttribute('aria-pressed',i===j);});
  if (i===2) showHistory();
  if (i===0) cm?.refresh();
 }
 function fullscreen(on) {
  stage.classList.toggle('fa-full',on);
  full.textContent=on?t('退出全屏','Exit full screen'):t('全屏','Full screen');
  document.body.classList.toggle('frp-zoom',on);
  align(); cm?.refresh(); full.focus();
 }
 function align() {
  if (!stage.classList.contains('fa-full')) return;
  const v=window.visualViewport;
  stage.style.setProperty('--fa-vh',(v?.height||innerHeight)+'px');
  stage.style.setProperty('--fa-y',(v?.offsetTop||0)+'px');
 }
 window.visualViewport?.addEventListener('resize',align);
 window.visualViewport?.addEventListener('scroll',align);
 stage.addEventListener('keydown',e=>{
  if(e.key==='Escape' && stage.classList.contains('fa-full')) {e.preventDefault();fullscreen(false);}
  if((e.ctrlKey||e.metaKey) && e.key.toLowerCase()==='s'){e.preventDefault();saveOnly.click();}
  if((e.ctrlKey||e.metaKey) && e.key.toLowerCase()==='f' && !raw.hidden){e.preventDefault();search.focus();}
 },true);
 function syncButtons() {
  const block=locked||!loaded||!!operation;
  enter.disabled=block; verify.disabled=block; saveOnly.disabled=block||!!remote;
  apply.disabled=block||!!remote||!data.enabled||!!operation;
  diffBtn.disabled=block||!dirty();
  for (const b of bar.querySelectorAll('details button')) b.disabled=block;
  mark.textContent=!loaded?t('读取中','Loading'):dirty()?t('未保存','Unsaved'):t('已保存','Saved');
  mark.classList.toggle('fa-changed',dirty());
 }
 function changed() {
  if(raw.hidden) maskedBox.replaceChildren(preview(draft));
  compare.replaceChildren(); syncButtons();
 }
 function replace(value) {
  draft=value;
  if (cm) {cm.setValue(value);cm.clearHistory();}
  changed();message('');
 }
 async function edit(on) {
  if (!loaded || (locked && on)) return;
  if (on && !cm) {
   const editor=await tools();
   if (locked || !visible) return;
   raw.hidden=false;
   cm=editor.cm(raw,{value:draft,mode:'toml',lineNumbers:true,tabSize:2,indentUnit:2,
    lineWrapping:matchMedia('(max-width: 640px)').matches, inputStyle:'textarea',
    screenReaderLabel:role+' TOML',extraKeys:{
     Tab:instance=>instance.somethingSelected()?instance.indentSelection('add'):instance.replaceSelection('  '),
     'Shift-Tab':instance=>instance.indentSelection('subtract')
    }});
   cm.on('change',()=>{draft=cm.getValue();changed();message('');});
   wrap.setAttribute('aria-pressed',cm.getOption('lineWrapping'));
  }
  raw.hidden=findBar.hidden=conceal.hidden=!on;
  maskedBox.hidden=enter.hidden=on;
  if (on) {cm.refresh(); cm.focus();requestAnimationFrame(()=>cm.refresh());}
  else {search.value='';maskedBox.replaceChildren(preview(draft));}
 }
 async function showDiff(a,b) {
  const content=await differences(a,b);
  compare.replaceChildren(button(t('收起差异','Close comparison'),()=>compare.replaceChildren()),content);
  compare.scrollIntoView({block:'nearest'});
 }
 async function source(which) {
  const before=revision;
  const value=checked(await read(role,which)).text;
  if (revision!==before) return message(labels.conflict,true);
  if (locked || !ask()) return;
  const id=base.split(/^\s*\[/m)[0].match(/^\s*clientID\s*=\s*("(?:[^"\\\n]|\\.)*"|'[^'\n]*')\s*(?:#.*)?$/m);
  if (which==='default' && client && !id && /\bclientID\s*=/.test(base)) return message(t('无法安全保留身份，请手动编辑','Cannot preserve ID safely. Edit manually.'),true);
  replace(which==='default'?value.replace('"@ID@"',()=>id?.[1]||'"OpenWrt-'+crypto.getRandomValues(new Uint32Array(1))[0].toString(16)+'"'):value);
 }
 function showHistory() {
  history.replaceChildren(historyBtn);
  if(!data.history) history.append(el('p','',t('暂无历史配置','No saved versions')));
  for(let n=1;n<=data.history;n++) {
   const get=async()=>checked(await read(role,'history'+n)).text;
   const block=box('fa-review');
   history.append(box('fa-row',el('strong','',t('前 '+n+' 版','Revision −'+n)),el('span','fa-spacer'),
    button(t('预览','Preview'),async()=>block.replaceChildren(el('pre','',masked(await get()).join('\n')))),
    button(t('对比','Compare'),async()=>block.replaceChildren(await differences(base,await get()))),
    button(t('恢复到草稿','Restore draft'),async()=>{const v=await get();if(!locked && ask()){replace(v); select(0);}})),block);
  }
 }
 function reconcile(value, force=false) {
  if (!force && dirty() && revision!==value.revision) {
   remote=value;
   conflict.replaceChildren(el('strong','',labels.conflict),
    box('fa-row',button(t('查看差异','View changes'),()=>showDiff(remote.text,draft)),
     button(t('重新载入','Reload'),()=>loadCurrent(true)),
     button(t('保留草稿继续编辑','Keep draft'),()=>{
      if (!window.confirm(t('将新文件作为比较基准，保留草稿。保存时会覆盖新文件。','Keep draft against the latest file? Saving will overwrite that file.'))) return;
      if(!remote || locked) return;
      base=remote.text; revision=remote.revision;remote=null;conflict.replaceChildren();changed();
     })));
   syncButtons();
   return;
  }
  const wasLoaded=loaded;
  loaded=true; revision=value.revision; base=value.text; remote=null; conflict.replaceChildren();
  replace(base);
  if(wasLoaded) message(t('已重新载入磁盘配置','Reloaded configuration from disk'));
 }
 async function loadCurrent(force=false) {
  if (locked||fetching||operation) return;
  fetching=true;
  const before=revision;
  try {
   const value=checked(await read(role,'current'));
   if (locked||before!==revision || (force && !ask())) return;
   if (!force && remote && value.revision===revision) {remote=null;conflict.replaceChildren();syncButtons();return;}
   if (!force && loaded && value.revision===revision) return;
   reconcile(value,force);
  } catch(e) {message(e.message,true);}
  finally {fetching=false;}
 }
 async function save(action) {
  if (locked||!loaded || operation || (action!=='verify'&&remote)) return;
  locked=true; cm?.setOption('readOnly',true); display(data);
  try {
   const res=checked(await write(role,draft,revision,action));
   if (action==='verify') message(t('校验通过','Valid configuration'));
   else {
    base=draft;revision=res.revision;changed();
    if (action==='apply') {
     operation={action,start:Date.now(),managed:d.registered,pid:data.pid};
     message(t('已保存，等待服务恢复','Saved. Waiting for service'));
    } else message(t('已写入文件，尚未重启服务','Saved to disk. Service not restarted.'));
   }
  } catch(e) {
   message(e.message+(e.line?t('，第 '+e.line+' 行',' · Line '+e.line):''),true);
   if (e.line && cm && !raw.hidden) {cm.setCursor(Number(e.line)-1,0);cm.focus();}
  } finally {
   locked=false; cm?.setOption('readOnly',false); display(data);
   await refresh();
  }
 }
 function update(next) {
  if (!next?.installed) return;
  display(next);
  if (visible && !locked && (!loaded || (next.revision && next.revision!==(remote?.revision||revision)))) loadCurrent();
 }
 function activate(active) {
  visible=active;root.hidden=!active;
  if (active) {update(data);cm?.refresh();}
  else if (!raw.hidden) edit(false);
 }
 raw.hidden=findBar.hidden=conceal.hidden=true;
 maskedBox.setAttribute('aria-label',t('脱敏预览','Masked preview'));
 screen.append(maskedBox,raw);
 main.append(bar,findBar,conflict,screen,compare,info,footer);
 stage.append(tabbar,...views);
 root.append(serviceBox,stage);
 root.addEventListener('frp-sync',()=>{syncButtons();restart.disabled=!data.enabled||!data.pid||locked||!!operation;});
 display(data);select(0);
 return {root,activate,update,dirty};
}
return view.extend({
 load:()=>status(),
 render(platform) {
  css('app.css');
  const app=box('frp-app'), roles=['frpc','frps'].filter(x=>platform[x]?.installed);
  const title=box('fa-title',el('h2','','FRP Admin'),el('span','fa-version','LuCI '+platform.luci));
  const alert=box('fa-error'), nav=box('fa-tabs fa-roles');
  app.append(title,alert);
  if(!roles.length) {
   app.append(el('p','',t('请安装 frpc-admin 或 frps-admin','Install frpc-admin or frps-admin')),link(t('下载发行包','Download packages'),releases));
   return app;
  }
  let flight;
  async function refresh() {
   // Serialize explicit reads after an existing poll so an old response cannot confirm a restart.
   while (flight) await flight;
   flight=status().then(s=>{
    alert.textContent='';
    roles.forEach((role,i)=>panels[i].update(s[role]));
   }).catch(()=>{alert.textContent=t('状态读取失败，正在重试','Status unavailable. Retrying.');}).finally(()=>{flight=null;});
   return flight;
  }
  const panels=roles.map(role=>panel(role,platform,refresh));
  function activate(i) {
   panels.forEach((p,n)=>{ p.activate(i===n); selectors[n].setAttribute('aria-pressed',i===n); });
  }
  const selectors=roles.map((role,i)=>button(role==='frpc'?t('客户端 frpc','Client frpc'):t('服务端 frps','Server frps'),()=>activate(i)));
  if(roles.length>1) {nav.append(...selectors);app.append(nav);}
  app.append(...panels.map(p=>p.root)); activate(0);
  window.addEventListener('beforeunload',event=>{
   if(app.isConnected && panels.some(p=>p.dirty())) {event.preventDefault();event.returnValue='';}
  });
  poll.add(()=>document.hidden||flight?Promise.resolve():refresh(),5);
  return app;
 },
 handleSave:null,handleSaveApply:null,handleReset:null
});
