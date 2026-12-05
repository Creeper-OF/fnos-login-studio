#!/usr/bin/python3
"""Separate HTTPS gateway; leaves fnOS web files and service unmodified."""
import asyncio,ipaddress,json,logging,os,re,ssl,sys
from pathlib import Path
sys.path.insert(0,'/opt/fnos-login-studio/vendor')
from aiohttp import ClientSession,ClientTimeout,ClientWebSocketResponse,ClientError,DummyCookieJar,WSMsgType,web
from multidict import CIMultiDict
logging.basicConfig(level=logging.WARNING)
PUBLIC=Path('/var/lib/fnos-login-studio/public')
CERT_CONFIG=Path('/usr/trim/etc/network_cert_all.conf')
HOP={'connection','keep-alive','proxy-authenticate','proxy-authorization','te','trailer','transfer-encoding','upgrade'}
HOOK=b'<script defer src="/fnos-login-theme/inject.js"></script>'

def cert_paths():
 domain=os.environ.get('FNOS_STUDIO_CERT_DOMAIN')
 if not domain:raise RuntimeError('请设置 FNOS_STUDIO_CERT_DOMAIN')
 records=json.loads(CERT_CONFIG.read_text())
 for c in records:
  if c.get('used') and domain in c.get('san',[]):return c['fullchain'],c['privateKey']
 raise RuntimeError('没有找到正在使用的域名证书')
def cert_stamp():
 cert,key=cert_paths();return cert,key,os.stat(cert).st_mtime_ns,os.stat(key).st_mtime_ns

def allowed(req):
 try:
  ip=ipaddress.ip_address(req.remote)
  return ip.is_private or ip.is_loopback
 except ValueError:return False

def headers_in(req):
 out=CIMultiDict((k,v) for k,v in req.headers.items() if k.lower() not in HOP and not k.lower().startswith('sec-websocket-'))
 out['X-Studio-Origin']=f'{req.scheme}://{req.host}'
 return out

def headers_out(h):return CIMultiDict((k,v) for k,v in h.items() if k.lower() not in HOP)

async def socket_proxy(req):
 target='wss://127.0.0.1:5667'+req.raw_path
 hdr=headers_in(req);hdr.popall('Host',None);hdr.popall('X-Studio-Origin',None)
 protocols=[x.strip() for x in req.headers.get('Sec-WebSocket-Protocol','').split(',') if x.strip()]
 async with req.app['session'].ws_connect(target,ssl=False,headers=hdr,protocols=protocols,max_msg_size=0,autoping=True) as upstream:
  downstream=web.WebSocketResponse(protocols=([upstream.protocol] if upstream.protocol else ()),max_msg_size=0,autoping=True)
  await downstream.prepare(req)
  async def copy(src,dst):
   async for msg in src:
    if msg.type==WSMsgType.TEXT:await dst.send_str(msg.data)
    elif msg.type==WSMsgType.BINARY:await dst.send_bytes(msg.data)
    elif msg.type in (WSMsgType.CLOSE,WSMsgType.CLOSED,WSMsgType.ERROR):break
   await dst.close()
  one=asyncio.create_task(copy(downstream,upstream));two=asyncio.create_task(copy(upstream,downstream))
  done,pending=await asyncio.wait((one,two),return_when=asyncio.FIRST_COMPLETED)
  for t in pending:t.cancel()
  await asyncio.gather(*pending,return_exceptions=True)
  return downstream

async def handler(req):
 if not allowed(req):return web.Response(status=403,text='仅限局域网访问')
 path=req.path
 if path=='/fnos-login-studio':raise web.HTTPPermanentRedirect('/fnos-login-studio/')
 if path.startswith('/fnos-login-theme/'):
  sub=path[len('/fnos-login-theme/'):]
  if sub in ('inject.js','config.json'):p=PUBLIC/sub
  elif re.fullmatch(r'media/[a-f0-9]{64}\.(png|jpg|webp|gif|mp4|webm)',sub):p=PUBLIC/sub
  else:raise web.HTTPNotFound()
  if not p.is_file():raise web.HTTPNotFound()
  r=web.FileResponse(p,headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'});return r
 if req.headers.get('Upgrade','').lower()=='websocket':
  try:return await socket_proxy(req)
  except (ClientError,OSError):return web.Response(status=502,text='飞牛服务暂不可用')
 is_admin=path.startswith('/fnos-login-studio/')
 if is_admin:
  dest='http://127.0.0.1:8788'+req.raw_path[len('/fnos-login-studio'):]
 else:dest='https://127.0.0.1:5667'+req.raw_path
 hdr=headers_in(req)
 if not is_admin:hdr.popall('X-Studio-Origin',None)
 if not is_admin and req.method=='GET':hdr['Accept-Encoding']='identity'
 try:
  async with req.app['session'].request(req.method,dest,headers=hdr,data=req.content if req.can_read_body else None,ssl=False,allow_redirects=False) as resp:
   h=headers_out(resp.headers)
   if not is_admin and req.method=='GET' and 'text/html' in resp.headers.get('Content-Type','').lower() and resp.headers.get('Content-Encoding','identity') in ('identity',''):
    body=await resp.read()
    if b'id="root"' in body and b'</head>' in body and HOOK not in body:
     body=body.replace(b'</head>',HOOK+b'</head>',1)
     h.popall('Content-Length',None);h.popall('ETag',None);h.popall('Content-Encoding',None);h['Cache-Control']='no-store'
     return web.Response(status=resp.status,headers=h,body=body)
    return web.Response(status=resp.status,headers=h,body=body)
   out=web.StreamResponse(status=resp.status,headers=h);await out.prepare(req)
   async for chunk in resp.content.iter_chunked(1024*1024):await out.write(chunk)
   await out.write_eof();return out
 except (ClientError,OSError,asyncio.TimeoutError):return web.Response(status=502,text='服务暂不可用')

async def run():
 app=web.Application(client_max_size=210*1024*1024);app.router.add_route('*','/{path:.*}',handler)
 app['session']=ClientSession(timeout=ClientTimeout(total=None,sock_connect=15),auto_decompress=False,cookie_jar=DummyCookieJar())
 ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_2
 stamp=cert_stamp();ctx.load_cert_chain(stamp[0],stamp[1]);runner=web.AppRunner(app,access_log=None);await runner.setup()
 await web.TCPSite(runner,'0.0.0.0',8789,ssl_context=ctx).start()
 print('Theme gateway listening on port 8789',flush=True)
 try:
  while True:
   await asyncio.sleep(300)
   try:
    now=cert_stamp()
    if now!=stamp:ctx.load_cert_chain(now[0],now[1]);stamp=now;print('HTTPS certificate refreshed',flush=True)
   except Exception as e:print('Certificate refresh failed: '+type(e).__name__,flush=True)
 finally:await app['session'].close();await runner.cleanup()
if __name__=='__main__':asyncio.run(run())
