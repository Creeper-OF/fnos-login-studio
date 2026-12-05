import socket,threading,unittest
from privileged_channel import serve,Client

class Stub:
 error=None
 def __init__(self):self.calls=[]
 def restore_original(self):self.calls.append('official')
 def restore_before_theme(self):self.calls.append('before')

class PrivilegedChannelTest(unittest.TestCase):
 def test_only_fixed_operations_are_allowed(self):
  left,right=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET);runtime=Stub()
  thread=threading.Thread(target=serve,args=(left,runtime),daemon=True);thread.start()
  client=Client(right)
  try:
   client.request('restore-before');self.assertEqual(runtime.calls,['before'])
   with self.assertRaises(ValueError):client.request('shell')
   self.assertEqual(runtime.calls,['before'])
  finally:right.close();thread.join(timeout=2)
