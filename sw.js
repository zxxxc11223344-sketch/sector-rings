const NAME='sector-rings-v1';
const ROOT=self.registration.scope;
async function persist(r){
  if(!r.ok||r.redirected||!r.headers.get('content-type')?.includes('text/html'))throw new Error('Unexpected response');
  const text=await r.clone().text();
  if(!text.includes('板块年轮')||!text.includes('const data=')||!text.includes('</html>'))throw new Error('Incomplete page');
  const c=await caches.open(NAME);
  await c.put(ROOT,r.clone());
  return r;
}
self.addEventListener('install',e=>e.waitUntil(fetch(ROOT,{cache:'no-store'}).then(persist).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));
self.addEventListener('fetch',e=>{
  const u=new URL(e.request.url);
  if(e.request.method!=='GET'||e.request.mode!=='navigate'||![ROOT,ROOT+'index.html'].includes(u.origin+u.pathname))return;
  const fresh=fetch(ROOT,{cache:'no-store'}).then(persist);
  e.waitUntil(fresh.catch(()=>{}));
  e.respondWith((async()=>{
    const old=await caches.match(ROOT,{cacheName:NAME});
    if(!old)return fresh;
    const result=await Promise.race([fresh.catch(()=>null),new Promise(resolve=>setTimeout(()=>resolve(null),8000))]);
    if(result)return result;
    const html=(await old.text()).replace('<main class="wrap">','<main class="wrap"><p style="margin-top:12px;color:#784d19">网络较慢，正在显示上次保存的内容。<button onclick="location.reload()">重新加载</button></p>');
    return new Response(html,{headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store'}});
  })());
});
