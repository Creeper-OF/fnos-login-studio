"""Run the native page controller as root and the HTTP interface as a package user."""
import grp
import os
import pwd
import signal
import socket
import subprocess
import sys
import threading
from pathlib import Path
from privileged_channel import serve
from theme_runtime import ThemeRuntime


def prepare_public(public, uid, gid):
    public.mkdir(parents=True, exist_ok=True, mode=0o755)
    (public/'media').mkdir(exist_ok=True,mode=0o755)
    for root, dirs, files in os.walk(public,followlinks=False):
        os.chown(root,uid,gid)
        for name in dirs+files:
            p=Path(root)/name
            if not p.is_symlink():os.chown(p,uid,gid)


def main():
    if os.geteuid()!=0:raise RuntimeError('启动飞牛网页控制服务需要管理员权限')
    base=Path(os.environ['FNOS_STUDIO_BASE']);public=Path(os.environ['FNOS_STUDIO_PUBLIC'])
    path=os.environ['FNOS_STUDIO_SOCKET'];account=pwd.getpwnam(os.environ.get('FNOS_STUDIO_USER','loginappearance'))
    web_group=grp.getgrnam('www-data').gr_gid
    prepare_public(public,account.pw_uid,account.pw_gid)
    try:os.unlink(path)
    except FileNotFoundError:pass
    listener=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
    listener.bind(path);os.chown(path,0,web_group);os.chmod(path,0o660);listener.listen(128)
    parent,child=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
    os.set_inheritable(listener.fileno(),True);os.set_inheritable(child.fileno(),True)
    env=os.environ.copy();env['FNOS_STUDIO_PRIV_FD']=str(child.fileno());env['FNOS_STUDIO_LISTEN_FD']=str(listener.fileno())
    env.pop('FNOS_STUDIO_NATIVE',None)
    def drop_privileges():
        os.initgroups(account.pw_name,account.pw_gid)
        groups=os.getgroups()
        if web_group not in groups:os.setgroups(groups+[web_group])
        os.setgid(account.pw_gid);os.setuid(account.pw_uid)
    process=subprocess.Popen([sys.executable,str(base/'server.py')],env=env,
                             pass_fds=(child.fileno(),listener.fileno()),preexec_fn=drop_privileges)
    child.close();listener.close()
    runtime=ThemeRuntime('/usr/trim/www',public,base/'static')
    worker=threading.Thread(target=runtime.run,daemon=True);worker.start()
    channel=threading.Thread(target=serve,args=(parent,runtime),daemon=True);channel.start()
    stopping=False
    def shutdown(signum,frame):
        nonlocal stopping
        stopping=True
        if process.poll() is None:process.terminate()
    signal.signal(signal.SIGTERM,shutdown);signal.signal(signal.SIGINT,shutdown)
    try:
        code=process.wait()
        return 0 if stopping else code
    finally:
        runtime.stop_event.set();worker.join(timeout=70)
        try:parent.shutdown(socket.SHUT_RDWR)
        except OSError:pass
        channel.join(timeout=5)
        try:os.unlink(path)
        except FileNotFoundError:pass

if __name__=='__main__':sys.exit(main())
