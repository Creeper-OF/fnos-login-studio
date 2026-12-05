"""Monitor fnOS web files while the vendor's own watcher is paused."""
import ctypes
import os
import select
import struct
from pathlib import Path

# Writes, creates, removes and renames, plus watched-directory removal.
CHANGES=0x2|0x8|0x40|0x80|0x100|0x200|0x400|0x800
OVERFLOW=0x4000
libc=ctypes.CDLL(None,use_errno=True)
libc.inotify_init1.argtypes=[ctypes.c_int];libc.inotify_init1.restype=ctypes.c_int
libc.inotify_add_watch.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_uint32];libc.inotify_add_watch.restype=ctypes.c_int

class WebWatch:
 def __init__(self,root):
  self.root=Path(root);self.fd=libc.inotify_init1(os.O_NONBLOCK|os.O_CLOEXEC)
  if self.fd<0:raise OSError(ctypes.get_errno(),'inotify_init1')
  try:
   for directory,_,_ in os.walk(self.root,followlinks=False):
    if libc.inotify_add_watch(self.fd,os.fsencode(directory),CHANGES)<0:raise OSError(ctypes.get_errno(),directory)
  except Exception:
   os.close(self.fd);raise
 def __enter__(self):return self
 def __exit__(self,*args):os.close(self.fd)
 def changed(self,timeout):
  if not select.select([self.fd],[],[],timeout)[0]:return False
  data=os.read(self.fd,65536);offset=0;found=False
  while offset+16<=len(data):
   _,mask,_,length=struct.unpack_from('iIII',data,offset);offset+=16+length
   if mask & (CHANGES|OVERFLOW):found=True
  return found
