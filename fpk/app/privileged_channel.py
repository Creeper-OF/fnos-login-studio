"""A bounded, private socketpair protocol for the privileged page controller."""
import json
import threading

class Client:
    def __init__(self, sock):
        self.sock=sock
        self.lock=threading.Lock()
    def request(self, op):
        with self.lock:
            self.sock.send(json.dumps({'op':op}).encode())
            raw=self.sock.recv(4096)
            if not raw:raise RuntimeError('网页控制服务未运行')
            reply=json.loads(raw)
        if not reply.get('ok'):raise ValueError(reply.get('error','网页操作失败'))
        return reply.get('value')
    @property
    def error(self):return self.request('status')
    def restore_original(self):return self.request('restore-official')
    def restore_before_theme(self):return self.request('restore-before')

def serve(sock,runtime):
    try:
        while True:
            try:raw=sock.recv(4096)
            except OSError:break
            if not raw:break
            try:
                request=json.loads(raw)
                op=request.get('op') if isinstance(request,dict) else None
                if op=='status':value=runtime.error
                elif op=='restore-official':value=runtime.restore_original()
                elif op=='restore-before':value=runtime.restore_before_theme()
                else:raise ValueError('不支持的操作')
                reply={'ok':True,'value':value}
            except Exception as exc:reply={'ok':False,'error':str(exc)}
            try:sock.send(json.dumps(reply,ensure_ascii=False).encode())
            except OSError:break
    finally:sock.close()
