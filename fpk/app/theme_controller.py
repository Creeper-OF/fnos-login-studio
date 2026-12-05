"""Apply or remove the login theme with fnOS's own watch toggle.

The caller supplies signal control; no network endpoint is exposed here.
"""
import json
import hashlib
import os
import re
import tempfile
from pathlib import Path
from theme_files import apply_to_index, remove_from_index, early_css

class ThemeController:
    def __init__(self, web, public, static, nginx_pid, signal_watch):
        self.web, self.public, self.static = map(Path, (web, public, static))
        self.nginx_pid, self.signal_watch = nginx_pid, signal_watch
        self.applied_pid = None
        self.backups = self.public.parent/'backups'

    def create_backup(self, source):
        clean=remove_from_index(source).encode('utf-8')
        # Verify this is still an fnOS-compatible page before storing it.
        apply_to_index(clean.decode('utf-8'))
        self.backups.mkdir(mode=0o700, parents=True, exist_ok=True)
        path=self.backups/'before-theme.html'; digest=self.backups/'before-theme.sha256'
        if path.exists() or digest.exists():
            if not path.exists() or not digest.exists():raise ValueError('原网页备份不完整')
            self.read_backup()
            return
        self._write(path,clean)
        self._write(digest,(hashlib.sha256(clean).hexdigest()+'\n').encode())
        os.chmod(path,0o600);os.chmod(digest,0o600)

    def read_backup(self):
        try:
            data=(self.backups/'before-theme.html').read_bytes()
            digest=(self.backups/'before-theme.sha256').read_text().strip()
        except OSError as e:raise ValueError('找不到完整的原网页备份') from e
        if hashlib.sha256(data).hexdigest()!=digest:raise ValueError('原网页备份校验失败')
        source=data.decode('utf-8');apply_to_index(source)
        return source

    def restore_backup(self):
        source=self.read_backup()
        current=remove_from_index((self.web/'index.html').read_text(encoding='utf-8'))
        asset=lambda text:set(re.findall(r'/assets/index-[A-Za-z0-9_-]+\.js',text))
        if asset(source)!=asset(current):
            raise ValueError('飞牛网页版本已变化，不能直接还原旧入口备份')
        self._write(self.web/'index.html',source.encode('utf-8'))

    @staticmethod
    def _write(path, data):
        old = path.stat() if path.exists() else None
        fd, name = tempfile.mkstemp(dir=path.parent, prefix='.loginappearance-')
        try:
            with os.fdopen(fd, 'wb') as f:
                f.write(data);f.flush();os.fsync(f.fileno())
            os.chmod(name, (old.st_mode & 0o777) if old else 0o644)
            if old and os.geteuid()==0:os.chown(name,old.st_uid,old.st_gid)
            os.replace(name,path)
        finally:
            if os.path.exists(name):os.unlink(name)

    def apply(self):
        pid=self.nginx_pid()
        self.signal_watch('pause')
        created_link=False
        try:
            index=self.web/'index.html'; source=index.read_text(encoding='utf-8')
            result=apply_to_index(source)
            self.create_backup(source)
            css=early_css(json.loads((self.public/'config.json').read_text(encoding='utf-8')))
            link=self.web/'fnos-login-theme'
            if link.is_symlink():
                if link.resolve() != self.public.resolve():raise ValueError('主题路径已被占用')
            elif link.exists():raise ValueError('主题路径已被占用')
            else:
                link.symlink_to(self.public, target_is_directory=True)
                created_link=True
            self._write(self.public/'inject.js',(self.static/'inject.js').read_bytes())
            self._write(self.public/'early.css',css.encode('utf-8'))
            self._write(index,result.encode('utf-8'))
            self.applied_pid=pid
        except Exception:
            if created_link:
                link.unlink(missing_ok=True)
            self.signal_watch('resume')
            raise

    def restore(self):
        if self.applied_pid is None:
            self.signal_watch('pause')
        try:
            index=self.web/'index.html'; source=index.read_text(encoding='utf-8')
            self._write(index,remove_from_index(source).encode('utf-8'))
            link=self.web/'fnos-login-theme'
            if link.is_symlink() and link.resolve()==self.public.resolve():link.unlink()
        finally:
            self.signal_watch('resume')
            self.applied_pid=None
