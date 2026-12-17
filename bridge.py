import threading
import time
from PySide6.QtCore import QObject, Signal, Slot, QUrl
from PySide6.QtGui import QGuiApplication
import appearance
import archive
import client


class Bridge(QObject):
    changed = Signal(bool)
    notice = Signal(str)
    progress = Signal(str,str)
    discovered = Signal(str,list)
    received = Signal(str,str,str)
    imported = Signal(str)

    def __init__(self, library, theme_dir):
        super().__init__()
        self.lib = library
        self.theme_dir = theme_dir
        self.palettes,self.errors = appearance.themes(theme_dir)
        self.cid = self.pid = self.mid = 0
        self.limit = 60
        self.counts = {}
        self.query = self.body = self.reason = ''
        self.cancel = threading.Event()
        self.pending = None
        self.received.connect(self.receive)
        self.saved = time.monotonic()
        self.importing = False
        self.imported.connect(self.after_import)

    @Slot(result='QVariantMap')
    def state(self):
        l = self.lib
        cfg = l.settings()
        if cfg['theme'] not in self.palettes:
            cfg['theme'] = 'Dark'
        projects = l.projects()
        project = next((p for p in projects if p['id']==self.pid),{})
        chat = dict(l.one("select * from chats where id=?",self.cid)) if self.cid else {}
        nav = []
        def section(pid):
            n = self.counts.get(pid,10 if pid else 30)
            rows = l.chats(pid,n+1)
            nav.extend(dict(kind='chat',**r) for r in rows[:n])
            if len(rows)>n:
                nav.append(dict(kind='more',id=pid))
            if n>(10 if pid else 30):
                nav.append(dict(kind='less',id=pid))
        if self.query:
            nav = [dict(kind='chat',**r) for r in l.chats(query=self.query)]
        else:
            for p in projects:
                nav.append(dict(kind='project',**p))
                if p['expanded']:
                    section(p['id'])
            nav.append(dict(kind='label',id=-1))
            section(0)
        count = l.one("select count(*) from messages where chat=?",self.cid)[0] if self.cid else 0
        overview = l.overview(self.pid,self.counts.get(self.pid,10)+1) if self.pid and not self.cid else []
        return dict(cfg=cfg, palette=self.palettes[cfg['theme']], themes=list(self.palettes),
                    directory=str(self.theme_dir), library=str(l.path.parent), themeErrors='\n'.join(self.errors),
                    nav=nav, projects=projects, project=project, cid=self.cid,pid=self.pid,
                    chat=chat, overview=overview[:self.counts.get(self.pid,10)],
                    more=len(overview)>self.counts.get(self.pid,10),
                    prompt=l.prompt(self.pid), busy=bool(self.mid), importing=self.importing,
                    retry=bool(self.pending), older=count>self.limit)

    @Slot(result='QVariantList')
    def history(self):
        return self.lib.history(self.cid,self.limit) if self.cid else []

    @Slot(QUrl,result=str)
    def localPath(self,url):
        return url.toLocalFile() if url.isLocalFile() and not url.host() else ""

    @Slot(str,'QVariantMap',result='QVariantList')
    def render(self,body,palette):
        return appearance.blocks(body,palette)

    @Slot(str,'QVariantMap',result=bool)
    def act(self,op,a):
        try:
            l = self.lib
            item = int(a.get('id',0))
            value = a.get('value','')
            if op=='copy':
                QGuiApplication.clipboard().setText(value)
                self.notice.emit("Copied")
                return True
            if op=='close':
                self.cancel.set()
                self.persist('stopped','')
                return not self.pending
            if op=='stop':
                self.cancel.set()
                return True
            if op=='retry':
                self.persist(*self.pending)
                return True
            if op=='discover':
                client.validate(value)
                threading.Thread(target=self.discover,args=(value,),daemon=True).start()
                return True
            if op=='theme':
                self.palettes,self.errors = appearance.themes(self.theme_dir)
                l.save(theme=value if value in self.palettes else 'Dark')
            elif op=='settings':
                client.validate(a['endpoint'])
                if not a['model'].strip():
                    raise ValueError("Enter a model name")
                if a['temperature'] and not 0<=float(a['temperature'])<=2:
                    raise ValueError("Temperature must be 0–2")
                if a['max_tokens'] and not 1<=int(a['max_tokens'])<=10000000:
                    raise ValueError("Enter a positive token limit")
                l.save(**a)
            elif op=='search':
                self.query=value
            elif op in ('more','less'):
                self.counts[item] = self.counts.get(item,10 if item else 30)+10 if op=='more' else (10 if item else 30)
            elif op=='older':
                self.limit += 60
            elif op=='expand':
                l.change(op,item,value)
            elif self.mid:
                raise ValueError("Stop the current response first")
            elif op=='open':
                self.pid = (l.one("select project from chats where id=?",item)[0] or 0) if item else int(a.get('pid',0))
                self.cid = item
                self.limit = 60
            elif op=='project':
                pid = l.project(item,a['name'],value)
                if not item:
                    self.pid,self.cid = pid,0
            elif op in ('delete','move','rename'):
                l.change(op,item,value)
                if op=='delete' and self.pid==item:
                    self.pid=0
                if op=='move' and self.cid==item:
                    self.pid=value
            elif op=='send':
                cfg = l.settings()
                client.validate(cfg['endpoint'])
                self.cid,self.mid,payload = l.start(self.cid,self.pid,value,item)
                self.body=self.reason=''
                self.progress.emit('','')
                self.cancel=threading.Event()
                threading.Thread(target=self.generate,args=(cfg['endpoint'],payload,self.cancel),daemon=True).start()
            elif op=='export':
                l.export(self.cid,value)
                self.notice.emit("Conversation exported")
            elif op=='backup':
                l.backup(value)
                self.notice.emit("Backup saved")
            elif op=='restore':
                if self.importing:
                    raise ValueError("Wait for import to finish")
                l.restore(value)
                self.notice.emit("Library restored")
            elif op=='import':
                if self.importing:
                    raise ValueError("Import already running")
                self.importing=True
                threading.Thread(target=self.ingest,args=(value,)).start()
            else:
                raise ValueError("Unknown action")
            self.changed.emit(op in ("send","open","older","restore"))
            return True
        except Exception as exc:
            self.notice.emit(f"{op.capitalize()} failed · {exc}")
            return False

    def ingest(self,path):
        try:
            with self.lib.import_writer() as writer:
                result = archive.ingest(writer,path)
        except Exception as exc:
            result = f"Import failed · {exc}"
        self.imported.emit(result)

    @Slot(str)
    def after_import(self,result):
        self.importing=False
        self.changed.emit(False)
        self.notice.emit(result)

    def discover(self,url):
        try:
            found=client.models(url)
            if not found:
                raise ValueError("No models advertised")
            self.discovered.emit(url,found)
        except Exception as exc:
            self.notice.emit(str(exc))

    def generate(self,url,payload,cancel):
        answer=reason=error=''
        last=0
        try:
            for text,thought in client.stream(url,payload,cancel):
                answer+=text
                reason+=thought
                now=time.monotonic()
                if now-last>=0.045:
                    self.received.emit(answer,reason,'')
                    answer=reason=''
                    last=now
        except Exception as exc:
            error=str(exc) or 'Connection failed'
        self.received.emit(answer,reason,error or 'DONE')

    @Slot(str,str,str)
    def receive(self,answer,reason,end):
        if not self.mid:
            return
        self.body+=answer
        self.reason+=reason
        self.progress.emit(self.body,self.reason)
        if end:
            status='stopped' if self.cancel.is_set() else 'complete' if end=='DONE' else 'failed'
            self.persist(status,end if status=='failed' else '')
        elif time.monotonic()-self.saved>1 and not self.pending:
            self.persist('streaming','')

    def persist(self,status,error):
        try:
            self.lib.finish(self.mid,self.body,self.reason,status,error)
            self.saved=time.monotonic()
            self.pending=None
            if status!='streaming':
                self.mid=0
                self.changed.emit(True)
        except Exception as exc:
            self.pending=(status,error)
            self.cancel.set()
            self.changed.emit(True)
            self.notice.emit(f"Response not saved · {exc}. Retry before closing.")
