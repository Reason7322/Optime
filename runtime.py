"""Qt coordination for optional local model ownership and idle memory maintenance."""
import json
import threading
from PySide6.QtCore import QObject, Signal, Slot, QTimer

import client
import models


class Runtime(QObject):
    maintenance = Signal(object,object,str)
    modelResult = Signal(str,str,str)
    changed = Signal()

    def __init__(self,bridge):
        super().__init__(bridge)
        self.bridge=bridge
        self.lib=bridge.lib
        self.manager=models.Manager(self.lib.path.parent)
        self.status='Stopped · no owned server'
        self.working=False
        self.external=False
        self.maintenance.connect(self.accept)
        self.modelResult.connect(self.connected)
        self.idle=QTimer(self,singleShot=True)
        self.idle.timeout.connect(self.maintain)
        self.monitor=QTimer(self,interval=2000)
        self.monitor.timeout.connect(self.watch)
        self.memoryCancel=threading.Event()
        self.memoryBusy=False
        self.memoryStatus='Idle'
        self.enabled=False
        self.worker=None
        self.served=''

    def profiles(self):
        found={str(p):models.profile(p) for p in (models.SWIFT,models.ORIGINAL) if p.is_file()}
        for path,cfg in self.lib.run('select path,config from profiles'):
            found[path]=json.loads(cfg)
        return list(found.values())

    @Slot(result='QVariantMap')
    def info(self):
        return dict(profiles=self.profiles(),status=self.status,working=self.working,
                    owned=self.manager.owned(),memoryStatus=self.memoryStatus,
                    waiting=self.lib.one('select count(*) from pending where attempts<3')[0],
                    failed=self.lib.one('select count(*) from pending where attempts>=3')[0])

    @Slot(int,result='QVariantList')
    def facts(self,scope):
        return [r for r in self.lib.memory.rows(scope) if r['status']!='deleted']

    @Slot(int,str,result='QVariantList')
    def revisions(self,scope,topic):
        return [json.loads(row[0]) for row in self.lib.run(
            'select record from revisions where scope=? and topic=? order by id desc',(scope,topic))]

    def pause(self):
        self.idle.stop()
        self.memoryCancel.set()

    def schedule(self,delay=4500):
        if self.enabled and not self.bridge.mid and self.lib.settings()['memory']=='on':
            self.idle.start(delay)

    @Slot()
    def maintain(self):
        if self.memoryBusy or self.working:
            self.schedule()
            return
        cfg=self.lib.settings()
        if self.bridge.mid or not self.enabled or cfg['memory']!='on':
            return
        job=self.lib.memory.job()
        if not job:
            return
        cancel=self.memoryCancel=threading.Event()
        self.memoryBusy=True
        self.memoryStatus='Maintaining memory'
        self.changed.emit()

        def run():
            try:
                reply=client.complete(cfg['endpoint'],cfg['model'],job['messages'],cancel)
                self.maintenance.emit(job,reply,'')
            except Exception as exc:
                self.maintenance.emit(job,None,str(exc) or 'Model unavailable')
        threading.Thread(target=run,daemon=True).start()

    @Slot(object,object,str)
    def accept(self,job,reply,error):
        self.memoryBusy=False
        self.memoryStatus='Idle'
        delay=4500
        if not self.memoryCancel.is_set():
            try:
                if error:
                    raise ValueError(error)
                self.lib.memory.apply(job,reply)
                self.memoryStatus="Idle"
            except Exception as exc:
                self.memoryStatus='Deferred · '+str(exc)[:140]
                if error:
                    # No valid reply. Retry only after another chat or explicit connection.
                    self.enabled=False
                else:
                    with self.lib.db:
                        self.lib.run('update pending set attempts=attempts+1 where mid=?',(job['mid'],))
                delay=60000
                if not error and job['attempts']>=2:
                    # A malformed response must not starve newer turns. Keep the failed
                    # job for inspection; never replay older facts over newer decisions.
                    self.memoryStatus="Deferred · "+str(exc)[:100]
                    delay=4500
        self.changed.emit()
        self.schedule(delay)

    def save_profile(self,cfg,replace=True):
        models.validate(cfg)
        with self.lib.db:
            verb='replace' if replace else 'ignore'
            self.lib.run(f'insert or {verb} into profiles values(?,?)',(cfg['path'],json.dumps(cfg)))

    @Slot(str,'QVariantMap',result=bool)
    def action(self,op,a):
        try:
            if op=='memory':
                self.lib.memory.manual(a['scope'],a['topic'],a['fact'],a['action'])
            elif op=='toggle':
                self.pause()
                self.lib.save(memory='on' if a['on'] else 'off')
                self.schedule()
                self.bridge.changed.emit(False)
            elif op=='add':
                for cfg in models.discover(a['path']):
                    self.save_profile(cfg,False)
            elif op=='save':
                self.save_profile(a)
            elif op in ('connect','load','unload'):
                if self.bridge.mid or self.working:
                    raise ValueError("Wait for the current operation or stop generation")
                if op=='load':
                    self.save_profile(a)
                    self.manager.stop.clear()
                if op=='connect':
                    client.validate(a['endpoint'])
                    if self.manager.owned():
                        raise ValueError("Unload your owned model before switching servers")
                self.pause()
                self.enabled=False
                self.working=True
                self.status={'connect':'Connecting…','load':'Loading weights · waiting for health check…',
                             'unload':'Unloading…'}[op]
                self.worker=threading.Thread(target=self.manage,args=(op,a),daemon=True)
                self.worker.start()
            elif op=='cancel':
                self.manager.stop.set()
            else:
                raise ValueError("Unknown operation")
            self.changed.emit()
            return True
        except Exception as exc:
            self.bridge.notice.emit(str(exc))
            return False

    def manage(self,op,a):
        try:
            if op=='load':
                self.manager.start(a)
                try:
                    url,name=self.manager.ready()
                except Exception:
                    self.manager.unload()
                    raise
            elif op=='unload':
                self.manager.unload()
                url=name=''
            else:
                url=a['endpoint']
                names=client.models(url)
                if not names:
                    raise ValueError("No model advertised")
                name=names[0]
            self.modelResult.emit(url,name,'')
        except Exception as exc:
            self.modelResult.emit('','',str(exc))

    @Slot(str,str,str)
    def connected(self,url,name,error):
        self.working=False
        if error:
            self.status="Unavailable · "+error
            self.served=''
        elif url:
            self.external=not self.manager.owned()
            self.status=('External · ' if self.external else 'Loaded · ')+name
            self.served=name
            try:
                self.lib.save(endpoint=url,model=name,capacity='')
            except Exception as exc:
                self.status=f"Server ready but connection preferences could not be saved · {exc}"
                self.changed.emit()
                return
            self.bridge.changed.emit(False)
            self.enabled=True
            self.schedule()
            if not self.external:
                self.monitor.start()
        else:
            self.status='Stopped'
            self.served=''
            self.monitor.stop()
        self.changed.emit()

    def watch(self):
        if not self.working and not self.manager.owned():
            self.monitor.stop()
            self.status='Server exited · check llama.log'
            self.manager.unload()
            self.changed.emit()

    def shutdown(self):
        self.pause()
        self.manager.stop.set()
        if self.worker:
            self.worker.join(6)
        self.manager.unload()
