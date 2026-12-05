"""Coordinate the native watcher with the appearance manager."""
import json
import os
import signal
import subprocess
import threading
import time
from pathlib import Path
from theme_controller import ThemeController
from web_watch import WebWatch

class ThemeRuntime:
 def __init__(self,web,public,static):
  self.web,self.public=Path(web),Path(public)
  self.lock=threading.RLock();self.stop_event=threading.Event()
  self.controller=ThemeController(web,public,static,self.pid,self.watch_signal)
  self.error=None
 def pid(self):
  pid=int(Path('/run/nginx.pid').read_text().strip())
  if os.readlink(f'/proc/{pid}/exe')!='/usr/trim/nginx/sbin/nginx':raise RuntimeError('飞牛网页进程不可用')
  caught=next(line.split()[1] for line in Path(f'/proc/{pid}/status').read_text().splitlines() if line.startswith('SigCgt:'))
  mask=int(caught,16)
  if not all(mask & (1<<(n-1)) for n in (signal.SIGRTMAX-1,signal.SIGRTMAX)):
   raise RuntimeError('飞牛网页保护接口不兼容当前版本')
  return pid
 def watch_signal(self,action):
  os.kill(self.pid(),signal.SIGRTMAX-1 if action=='pause' else signal.SIGRTMAX)
 def enabled(self):
  try:return bool(json.loads((self.public/'config.json').read_text()).get('enabled',False))
  except FileNotFoundError:return False
 def restore_original(self):
  with self.lock:
   config=self.public/'config.json';data=json.loads(config.read_text()) if config.exists() else {}
   data['enabled']=False
   ThemeController._write(config,json.dumps(data,ensure_ascii=False).encode())
   subprocess.run(['systemctl','restart','trim_nginx'],check=True,timeout=60)
   self.controller.applied_pid=None
 def restore_before_theme(self):
  with self.lock:
   # Check backup integrity and frontend version before changing anything.
   self.controller.read_backup()
   config=self.public/'config.json';data=json.loads(config.read_text()) if config.exists() else {}
   self.watch_signal('pause')
   try:
    self.controller.restore_backup()
    link=self.web/'fnos-login-theme'
    if link.is_symlink() and link.resolve()==self.public.resolve():link.unlink()
    data['enabled']=False
    ThemeController._write(config,json.dumps(data,ensure_ascii=False).encode())
    # The inotify thread must drain events before native monitoring resumes.
    time.sleep(2)
   finally:
    self.watch_signal('resume')
    self.controller.applied_pid=None
 def run(self):
  watch=None
  try:
   while not self.stop_event.is_set():
    try:
     with self.lock:
      enabled=self.enabled()
      if enabled and self.controller.applied_pid!=self.pid():
       if watch:watch.__exit__(None,None,None);watch=None
       self.controller.apply()
       try:watch=WebWatch(self.web)
       except Exception:
        self.controller.restore()
        raise
       self.error=None
      elif not enabled and self.controller.applied_pid is not None:
       if watch:watch.__exit__(None,None,None);watch=None
       subprocess.run(['systemctl','restart','trim_nginx'],check=True,timeout=60)
       self.controller.applied_pid=None;self.error=None
     if watch and watch.changed(1):
      with self.lock:
       watch.__exit__(None,None,None);watch=None
       if self.enabled() and self.controller.applied_pid==self.pid():
        # Let the original fnOS recovery restore the web tree, then reapply.
        subprocess.run(['systemctl','restart','trim_nginx'],check=True,timeout=60)
        self.controller.applied_pid=None
     else:self.stop_event.wait(.3)
    except Exception as e:
     self.error=str(e)
     if watch:watch.__exit__(None,None,None);watch=None
     self.stop_event.wait(5)
  finally:
   if watch:watch.__exit__(None,None,None)
   if self.controller.applied_pid is not None:
    with self.lock:
     try:
      subprocess.run(['systemctl','restart','trim_nginx'],check=True,timeout=60)
      self.controller.applied_pid=None
     except Exception:
      try:self.controller.restore()
      except Exception:pass
