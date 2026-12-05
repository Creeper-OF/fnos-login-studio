#!/usr/bin/env python3
"""Local-only management service for the fnOS login theme."""
import asyncio,cgi,grp,hashlib,hmac,http.cookies,http.server,io,json,logging,mimetypes,os,re,secrets,signal,socket,sys,tempfile,threading,time,urllib.parse
from pathlib import Path
from socketserver import ThreadingMixIn
BASE=Path(os.environ.get('FNOS_STUDIO_BASE','/opt/fnos-login-studio'))
PUBLIC=Path(os.environ.get('FNOS_STUDIO_PUBLIC','/usr/trim/www/fnos-login-theme'))
STATIC=BASE/'static'; CONFIG=PUBLIC/'config.json'; MEDIA=PUBLIC/'media'; VENDOR=BASE/'vendor'
sys.path.insert(0,str(VENDOR));logging.disable(logging.CRITICAL)
MAX=210*1024*1024
DEFAULT={'enabled':False,'color':'#344d72','fit':'cover','x':50,'y':50,'portraitX':50,'portraitY':50,'opacity':10,'blur':20,'logoMode':'original','background':None,'logo':None}
sessions={}; lock=threading.Lock(); save_lock=threading.Lock()
runtime=None

def config():
 try:return {**DEFAULT,**json.loads(CONFIG.read_text('utf8'))}
 except FileNotFoundError:return DEFAULT.copy()

def validate(c):
 if not isinstance(c,dict):raise ValueError('设置格式错误')
 result={**DEFAULT}
 result['enabled']=bool(c.get('enabled',False))
 color=c.get('color')
 if not isinstance(color,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',color):raise ValueError('背景颜色不正确')
 result['color']=color.lower()
 for key,allowed in {'fit':('cover','contain','fill','repeat'),'logoMode':('original','custom','hidden')}.items():
  if c.get(key) not in allowed:raise ValueError('选项不正确')
  result[key]=c[key]
 for key,high in [('x',100),('y',100),('portraitX',100),('portraitY',100),('opacity',60),('blur',40)]:
  try:value=float(c.get(key,DEFAULT[key]))
  except (ValueError,TypeError,KeyError):raise ValueError('设置数值不正确')
  if not 0<=value<=high:raise ValueError('设置数值超出范围')
  result[key]=round(value,2)
 for key in ('background','logo'):
  value=c.get(key)
  if value is not None and (not isinstance(value,str) or not re.fullmatch(r'[a-f0-9]{64}\.(png|jpg|webp|gif|mp4|webm)',value) or not (MEDIA/value).is_file()):raise ValueError('找不到已选择的素材')
  result[key]=value
 return result

async def login(username,password):
 test=os.environ.get('FNOS_STUDIO_TEST_PASSWORD')
 if test is not None:return hmac.compare_digest(password,test) and username=='admin'
 from fnos import FnosClient
 client=FnosClient()
 try:
  await client.connect('127.0.0.1:5667',use_ssl=True,skip_ssl_verify=True,timeout=8)
  r=await client.login(username,password,timeout=10)
  if r.get('isBindTwofaSecret') and not r.get('isTrustedDevice'):raise ValueError('该账号启用了双重验证，暂不支持在此登录')
  return r.get('result')=='succ' and r.get('admin') is True and bool(r.get('token'))
 finally:await client.close()

def store_upload(field,kind):
 name=Path(field.filename or '').name
 ext=Path(name).suffix.lower()
 if ext=='.jpeg':ext='.jpg'
 allowed={'background':('.png','.jpg','.webp','.gif','.mp4','.webm'),'logo':('.png','.jpg','.webp','.gif')}[kind]
 if ext not in allowed:raise ValueError('不支持的素材格式')
 tmp=tempfile.NamedTemporaryFile(dir=MEDIA,delete=False); h=hashlib.sha256();head=b'';size=0
 try:
  with tmp:
   while True:
    chunk=field.file.read(1024*1024)
    if not chunk:break
    if not head:head=chunk[:32]
    size+=len(chunk)
    if size>200*1024*1024:raise ValueError('单个素材不能超过 200 MB')
    h.update(chunk);tmp.write(chunk)
   tmp.flush();os.fsync(tmp.fileno())
  valid={'.png':head.startswith(b'\x89PNG\r\n\x1a\n'),'.jpg':head.startswith(b'\xff\xd8\xff'),'.gif':head.startswith((b'GIF87a',b'GIF89a')),'.webp':head.startswith(b'RIFF') and head[8:12]==b'WEBP','.mp4':len(head)>12 and head[4:8]==b'ftyp','.webm':head.startswith(b'\x1aE\xdf\xa3')}
  if not valid.get(ext):raise ValueError('素材内容与格式不匹配')
  target=MEDIA/(h.hexdigest()+ext);os.chmod(tmp.name,0o644);os.replace(tmp.name,target)
  return target.name
 finally:
  try:os.unlink(tmp.name)
  except FileNotFoundError:pass

class Server(ThreadingMixIn,http.server.HTTPServer):daemon_threads=True;allow_reuse_address=True
class UnixServer(Server):
 address_family=socket.AF_UNIX

def route_path(path):
 for prefix in ('/app/loginappearance','/app/fnos-login-studio','/fnos-login-studio'):
  if path==prefix:return '/'
  if path.startswith(prefix+'/'):return path[len(prefix):]
 return path
class Handler(http.server.BaseHTTPRequestHandler):
 def log_message(self,fmt,*args):pass
 def reply(self,obj,status=200,cookie=None):
  b=json.dumps(obj,ensure_ascii=False).encode();self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(b)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
  if cookie:self.send_header('Set-Cookie',cookie)
  self.end_headers();self.wfile.write(b)
 def authed(self):
  if os.environ.get('FNOS_STUDIO_SOCKET'):
   return bool(re.fullmatch(r'\d+',self.headers.get('X-Trim-Userid',''))) and self.headers.get('X-Trim-Isadmin','').lower()=='true'
  c=http.cookies.SimpleCookie()
  try:c.load(self.headers.get('Cookie',''))
  except http.cookies.CookieError:return False
  token=c.get('studio_session');now=time.time()
  with lock:
   if not token:return False
   expiry=sessions.get(token.value,0)
   if expiry<now:sessions.pop(token.value,None);return False
   sessions[token.value]=now+3600
   return True
 def same_origin(self):
  origin=self.headers.get('Origin')
  forwarded=self.headers.get('X-Studio-Origin')
  if forwarded:return bool(origin) and origin==forwarded
  if os.environ.get('FNOS_STUDIO_SOCKET'):
   try:
    parsed=urllib.parse.urlsplit(origin or '')
    host=urllib.parse.urlsplit('//'+self.headers.get('Host','')).hostname
    return (parsed.scheme in ('http','https') and parsed.hostname==host and bool(host)
            and self.headers.get('Sec-Fetch-Site')=='same-origin')
   except ValueError:return False
  return bool(origin) and origin=='http://'+self.headers.get('Host','') and self.headers.get('Host','').split(':')[0] in ('127.0.0.1','localhost','[::1]')
 def do_GET(self):
  path=route_path(urllib.parse.urlsplit(self.path).path)
  if path=='/api/config':
   if not self.authed():return self.reply({'ok':False,'error':'请先登录'},401)
   return self.reply({'ok':True,'config':config(),'runtime_error':runtime.error if runtime else None})
  if path.startswith('/media/'):
   if not self.authed():return self.reply({'ok':False},401)
   name=urllib.parse.unquote(path[len('/media/'):])
   if not re.fullmatch(r'[a-f0-9]{64}\.(png|jpg|webp|gif|mp4|webm)',name):return self.send_error(404)
   return self.serve(MEDIA/name)
  if path in ('/','/studio.css','/studio.js'):
   return self.serve(STATIC/('index.html' if path=='/' else path[1:]))
  return self.send_error(404)
 def serve(self,p):
  try:
   if not p.is_file():return self.send_error(404)
   size=p.stat().st_size;start=0;end=size-1;status=200
   span=self.headers.get('Range')
   if span:
    m=re.fullmatch(r'bytes=(\d*)-(\d*)',span)
    if not m or (not m.group(1) and not m.group(2)):return self.send_error(416)
    if m.group(1):start=int(m.group(1));end=int(m.group(2)) if m.group(2) else end
    else:start=max(0,size-int(m.group(2)))
    end=min(size-1,end)
    if start>=size or end<start:return self.send_error(416)
    status=206
   self.send_response(status);self.send_header('Content-Type',mimetypes.guess_type(str(p))[0] or 'application/octet-stream');self.send_header('Content-Length',str(max(0,end-start+1)));self.send_header('Accept-Ranges','bytes');self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
   if status==206:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
   self.end_headers()
   with p.open('rb') as f:
    f.seek(start);remaining=max(0,end-start+1)
    while remaining:
     chunk=f.read(min(1024*1024,remaining))
     if not chunk:break
     self.wfile.write(chunk);remaining-=len(chunk)
  except (BrokenPipeError,ConnectionResetError):pass
  except OSError:self.send_error(404)
 def do_POST(self):
  if not self.same_origin():return self.reply({'ok':False,'error':'请求来源不正确'},403)
  path=route_path(urllib.parse.urlsplit(self.path).path)
  try:
   size=int(self.headers.get('Content-Length','0'))
   if not 0<size<=MAX:return self.reply({'ok':False,'error':'请求内容过大'},413)
   if path=='/api/login':
    if size>4096:return self.reply({'ok':False},413)
    r=json.loads(self.rfile.read(size));user=r.get('username','');password=r.get('password','')
    if not isinstance(user,str) or not isinstance(password,str) or len(user)>128 or len(password)>512:return self.reply({'ok':False,'error':'登录信息不正确'},400)
    if not asyncio.run(login(user,password)):return self.reply({'ok':False,'error':'管理员账号或密码不正确'},401)
    token=secrets.token_urlsafe(32)
    with lock:sessions[token]=time.time()+3600
    secure='; Secure' if (self.headers.get('X-Studio-Origin') or self.headers.get('Origin','')).startswith('https://') else ''
    return self.reply({'ok':True},cookie=f'studio_session={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=3600{secure}')
   if path=='/api/restore':
    if not self.authed():return self.reply({'ok':False,'error':'请先登录'},401)
    if runtime is None:return self.reply({'ok':False,'error':'原版恢复功能尚未启用'},503)
    def restore_later():
     time.sleep(.5)
     try:runtime.restore_original()
     except Exception as e:runtime.error=str(e)
    threading.Thread(target=restore_later,daemon=True).start()
    return self.reply({'ok':True})
   if path=='/api/restore-backup':
    if not self.authed():return self.reply({'ok':False,'error':'请先登录'},401)
    if runtime is None:return self.reply({'ok':False,'error':'网页恢复功能尚未启用'},503)
    runtime.restore_before_theme()
    return self.reply({'ok':True,'config':config()})
   if path!='/api/save':return self.send_error(404)
   if not self.authed():return self.reply({'ok':False,'error':'请先登录'},401)
   if not self.headers.get('Content-Type','').startswith('multipart/form-data;'):raise ValueError('上传格式错误')
   form=cgi.FieldStorage(fp=self.rfile,headers=self.headers,environ={'REQUEST_METHOD':'POST','CONTENT_TYPE':self.headers['Content-Type'],'CONTENT_LENGTH':str(size)},keep_blank_values=True)
   raw=form.getfirst('config','')
   if len(raw)>8192:raise ValueError('设置内容过大')
   c=json.loads(raw)
   with save_lock:
    for k in ('background','logo'):
     if k in form and form[k].filename:c[k]=store_upload(form[k],k)
    c=validate(c)
    if c['logoMode']=='custom' and not c['logo']:raise ValueError('请先选择 Logo 图片')
    if not c['enabled']:c=DEFAULT.copy()
    CONFIG.parent.mkdir(parents=True,exist_ok=True)
    from theme_files import early_css
    from theme_controller import ThemeController
    ThemeController._write(PUBLIC/'early.css',early_css(c).encode('utf-8'))
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',dir=CONFIG.parent,delete=False) as f:
     json.dump(c,f,ensure_ascii=False);f.flush();os.fsync(f.fileno());os.chmod(f.name,0o644);os.replace(f.name,CONFIG)
   self.reply({'ok':True,'config':c})
  except (ValueError,KeyError,json.JSONDecodeError) as e:self.reply({'ok':False,'error':str(e)},400)
  except Exception:self.reply({'ok':False,'error':'操作未完成，请检查飞牛连接后重试'},500)

def main():
 global runtime
 os.umask(0o077);PUBLIC.mkdir(parents=True,exist_ok=True);MEDIA.mkdir(parents=True,exist_ok=True);os.chmod(PUBLIC,0o755);os.chmod(MEDIA,0o755)
 socket_path=os.environ.get('FNOS_STUDIO_SOCKET')
 if socket_path:
  listener_fd=os.environ.get('FNOS_STUDIO_LISTEN_FD')
  if listener_fd:
   server=UnixServer(socket_path,Handler,bind_and_activate=False)
   server.socket.close()
   server.socket=socket.socket(fileno=int(listener_fd))
   server.server_name='localhost';server.server_port=0
  else:
   try:os.unlink(socket_path)
   except FileNotFoundError:pass
   server=UnixServer(socket_path,Handler)
   if os.geteuid()==0:os.chown(socket_path,0,grp.getgrnam('www-data').gr_gid)
   os.chmod(socket_path,0o660)
  print('Login appearance manager listening on local socket',flush=True)
 else:
  port=int(os.environ.get('FNOS_STUDIO_PORT','8788'));print('Login appearance manager listening on 127.0.0.1:'+str(port),flush=True)
  server=Server(('127.0.0.1',port),Handler)
 thread=None
 privileged_fd=os.environ.get('FNOS_STUDIO_PRIV_FD')
 if privileged_fd:
  from privileged_channel import Client
  runtime=Client(socket.socket(fileno=int(privileged_fd)))
 elif os.environ.get('FNOS_STUDIO_NATIVE')=='1':
  from theme_runtime import ThemeRuntime
  runtime=ThemeRuntime('/usr/trim/www',PUBLIC,STATIC)
  thread=threading.Thread(target=runtime.run,daemon=True);thread.start()
  def shutdown(signum,frame):
   runtime.stop_event.set()
   threading.Thread(target=server.shutdown,daemon=True).start()
  signal.signal(signal.SIGTERM,shutdown)
 try:server.serve_forever()
 finally:
  if thread:
   runtime.stop_event.set();thread.join(timeout=65)
  server.server_close()
if __name__=='__main__':main()
