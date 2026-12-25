"""Qt coordination for optional local model ownership and idle memory maintenance."""
import json
import os
import shlex
import inference
from pathlib import Path
import threading
import re
from PySide6.QtCore import QObject, Signal, Slot, QTimer

import client
import models
import memory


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
        self.preferTitle=False
        self.enabled=False
        self.worker=None
        self.served=''
        self.loaded_path=''
        self.pending_path=''
        self.pending_generation={}
        self.backend_options={}

    def is_loaded(self,path):
        return path == (self.loaded_path or self.served)

    def can_load(self,profile):
        return not (self.working or self.bridge.mid or self.manager.owned()
                    or self.is_loaded(profile['path'])) and Path(profile['path']).is_file()

    def profile_label(self,profile):
        path=profile['path']
        label=models.display(path)
        if label=='Local model':
            label=Path(path).stem
        if not Path(path).is_file():
            label+=' · missing file'
        return label

    def choose(self,path):
        profile=next((p for p in self.profiles() if p['path']==path),None)
        if not profile or not self.can_load(profile):
            self.bridge.notice.emit('Model unavailable · check the file or unload the current model first')
            self.changed.emit()
            return False
        return self.action('load',profile)

    def profiles(self):
        found={str(p):models.profile(p) for p in (models.SWIFT,models.ORIGINAL) if p.is_file()}
        for path,cfg in self.lib.run('select path,config from profiles'):
            found[path]=json.loads(cfg)
        return [inference.expanded(p) for p in found.values()]

    @Slot(str,result='QVariantMap')
    def defaults(self,path):
        return inference.expanded(models.profile(Path(path)))

    @Slot(bool,result='QVariantMap')
    def tuning(self,on):
        return inference.defaults(on)

    backendReady = Signal(str, 'QVariantMap', str)

    @Slot(str)
    def inspectBackend(self, executable):
        # Probe only the built-in server or a file explicitly chosen for inspection.
        def inspect():
            try:
                options=inference.options_for(executable or models.SERVER)
                if '-m' not in options or '--port' not in options:
                    raise ValueError('This executable does not advertise llama-server options')
                self.backend_options={executable:options}
                self.backendReady.emit(executable,inference.selectable(options),'')
            except (OSError,ValueError) as exc:
                self.backendReady.emit(executable,{},str(exc))
        threading.Thread(target=inspect,daemon=True).start()

    @Slot('QVariantMap','QVariantMap',bool,result='QVariantMap')
    def formErrors(self,cfg,settings,checked):
        errors={}
        def check(key,func,*args):
            try:
                return func(*args)
            except (ValueError,OSError) as exc:
                errors[key]=str(exc)
        check('endpoint',client.validate,settings['endpoint'])
        if not settings['model']:
            errors['model']='Enter a backend model ID'
        check('contextManagement',inference.context_preferences,settings)
        for group,values in (('',settings),('server_',cfg['sampling'])):
            for k in inference.SAMPLING:
                check(group+k,inference.generation,{k:values.get(k,'')})
        if not cfg.get('path'):
            return errors
        errors.update(inference.launch_errors(cfg))
        if checked and not errors:
            args=check('localModels',models.command,cfg)
            if args:
                # Editing a field must never execute a binary or block on --help.
                # Save and load recheck the actual executable independently.
                options=self.backend_options.get(cfg.get('executable',''),{})
                check('backend',inference.check,args,options)
        return errors

    @Slot('QVariantMap',result=str)
    def preview(self,cfg):
        try:
            return shlex.join(models.command(cfg))
        except Exception as exc:
            return str(exc)

    @Slot('QVariantMap',result=str)
    def diagnostics(self,cfg):
        result=[]
        try:
            args=models.command(cfg)
            inference.check(args)
            result.append('Launch options advertised by this executable.')
            ram,gpu=models.free_memory(cfg)
            result.append(f'Available RAM {ram/2**30:.1f} GiB · VRAM counted by the loader {gpu/2**30:.1f} GiB')
            size=Path(cfg['path']).stat().st_size/2**30
            result.append(f'Weights on disk {size:.1f} GiB · rough combined RAM + VRAM budget {size+2:.1f} GiB including 2 GiB headroom. KV and scratch space may need more. Device split unknown.')
        except Exception as exc:
            result.append(str(exc))
        if self.manager.last_args:
            result.append('Last owned launch\n'+shlex.join(self.manager.last_args))
        try:
            with (self.manager.folder/'llama.log').open('rb') as stream:
                stream.seek(max(0,os.fstat(stream.fileno()).st_size-65536))
                lines=stream.read().decode(errors='replace').splitlines()
            allocations=[line for line in lines if re.search(r'buffer size|memory breakdown|MiB|GiB',line,re.I)]
            result.append('Reported in local log (may be from an earlier run)\n'+
                          ('\n'.join(allocations[-20:]) or 'No allocation lines found'))
            result.append('Local log · last 40 lines\n'+'\n'.join(lines[-40:])[-8000:])
        except OSError:
            result.append('No readable local server log.')
        return '\n\n'.join(result)

    def preset(self,op,cfg,name=''):
        cfg={k:v for k,v in cfg.items() if k not in ('active','presets')}
        path=cfg['path']
        stored=next((p for p in self.profiles() if p['path']==path),self.defaults(path))
        current=stored.pop('active','Default')
        presets=stored.pop('presets',None) or {current:stored}
        name=name.strip()
        if op in ('save','create'):
            inference.check(models.command(cfg))
        elif op=='duplicate':
            inference.check(models.command(presets[current]))
        if op in ('create','duplicate','rename'):
            if not name or len(name)>64 or name in presets:
                raise ValueError('Enter a unique profile name (1–64 characters)')
            if op=='create':
                presets[name]=models.validate(cfg)
            elif op=='duplicate':
                presets[name]=presets[current]
            else:
                presets[name]=presets.pop(current)
            current=name
        elif op=='delete':
            if len(presets)==1:
                raise ValueError('Keep one profile or restore defaults')
            del presets[current]
            current=next(iter(presets))
        elif op=='select':
            if name not in presets:
                raise ValueError('Profile no longer exists')
            current=name
        elif op=='save':
            presets[current]=models.validate(cfg)
        else:
            raise ValueError('Unknown profile action')
        record=dict(presets[current],path=path,active=current,presets=presets)
        with self.lib.db:
            self.lib.run('insert or replace into profiles values(?,?)',(path,json.dumps(record)))

    @Slot(result='QVariantMap')
    def info(self):
        latest=self.lib.run('select mid,reason from memory_issues order by updated desc limit 1').fetchone()
        return dict(profiles=self.profiles(),server=str(models.SERVER),loaded=self.loaded_path,status=self.status,working=self.working,
                    owned=self.manager.owned(),memoryStatus=self.memoryStatus,
                    waiting=self.lib.one('select count(*) from pending where attempts<3')[0],
                    legacy=self.lib.one('select count(*) from pending where attempts>=3 and mid not in (select mid from memory_issues)')[0],
                    deletions=self.lib.one('select count(*) from memory_deletions where status=?','pending')[0],
                    issue=f"Message {latest[0]} · {latest[1]}" if latest else '',
                    failed=self.lib.one('select count(*) from pending where attempts>=3')[0])

    @Slot(int,result='QVariantList')
    def facts(self,scope):
        return self.lib.rows("""select m.*,r.origin,r.detail from memories m
            left join (select mid,max(id) as rid from revisions
                       where scope=? and reason!='rename' group by mid) latest on latest.mid=m.id
            left join revisions r on r.id=latest.rid
            where m.scope=? and m.status!='deleted' order by m.updated desc""",scope,scope)

    @Slot(int,result=str)
    def memory_issue(self,scope):
        row=self.lib.run("""select mid,reason from memory_issues join pending using(mid)
                            where scope=? order by updated desc limit 1""",(scope,)).fetchone()
        return f"Message {row[0]} · {row[1]}" if row else ''

    @Slot(int,result=int)
    def memory_revision(self,scope):
        return self.lib.memory.revision(scope)

    @Slot(int,result='QVariantMap')
    def memory_summary(self,scope):
        """Group saved wording on demand. No model calls, writes or chat history."""
        topics=[
            ('Preferences & communication', r'prefer|communication|tone|response|reply|style|language|dislike'),
            ('Linux & hardware', r'linux|fedora|hyprland|wayland|desktop|hardware|gpu|cpu|monitor|keyboard|laptop'),
            ('Games & interests', r'gam(e|ing)|hobb|sport|music|book|film|elden ring'),
            ('Projects & engineering', r'project|engineering|optime|forge|code|coding|programming|developer|repository'),
        ]
        groups={name:[] for name in ['Overview',*(name for name,_ in topics),"Qwen’s interpretations"]}
        latest=0
        for row in self.facts(scope):
            if row['status']!='active':
                continue
            latest=max(latest,row['updated'] or 0)
            fact=row['fact'].strip()
            group=next((name for value in (row['topic'],fact) for name,pattern in topics
                        if re.search(pattern,value,re.I)), 'Overview')
            if json.loads(row['detail'] or '{}').get('basis')=='inferred':
                group="Qwen’s interpretations"
            # Retain the subject of terse values such as “Fedora 45”.
            if (len(fact.split())<4 and row['topic'].casefold() not in fact.casefold()
                    and not re.match(r"^(I|you|we|Reason)\b",fact,re.I)):
                fact=row['topic'].replace('_',' ')+' — '+fact
            groups[group].append(fact)
        if scope==0:
            try:
                profile=self.bridge.context.startup(profile_only=True)
            except ValueError:
                profile=''
            if profile:
                groups['From your profile']=[re.sub(r'^#{1,6}\s+', '',profile,flags=re.M)]
        return dict(updated=latest,sections=[dict(title=k,body='\n\n'.join(v))
                                            for k,v in groups.items() if v])

    @Slot(int,int,result='QVariantList')
    def revisions(self,scope,mid):
        """History for one stable memory id, including provenance and evidence detail."""
        result=[]
        for record,origin,detail in self.lib.run(
                'select record,origin,detail from revisions where scope=? and mid=? order by id desc',
                (scope,mid)):
            row=json.loads(record)
            row['origin']=origin or 'legacy'
            row['detail']=json.loads(detail) if detail else None
            result.append(row)
        return result

    @Slot(int,result='QVariantList')
    def deletion_proposals(self,scope):
        return self.lib.memory.pending_deletions(scope)

    def pause(self):
        self.idle.stop()
        self.memoryCancel.set()

    def schedule(self,delay=4500):
        if self.enabled and not self.bridge.mid:
            self.idle.start(delay)

    @Slot()
    def maintain(self):
        if self.memoryBusy or self.working:
            self.schedule()
            return
        cfg=self.lib.settings()
        if self.bridge.mid or not self.enabled:
            return
        job=self.lib.title_job() if self.preferTitle else None
        if not job and cfg['memory']=='on':
            job=self.lib.memory.job()
        if not job and not self.preferTitle:
            job=self.lib.title_job()
        if not job:
            return
        title=bool(job.get('title'))
        self.preferTitle=not title
        cancel=self.memoryCancel=threading.Event()
        self.memoryBusy=True
        self.memoryStatus='Naming chat' if title else 'Maintaining memory'
        self.changed.emit()

        def run():
            try:
                reply=client.complete(cfg['endpoint'],cfg['model'],job['messages'],cancel,
                    schema=memory.TITLE_RESPONSE if title else memory.RESPONSE,
                    name='chat_title' if title else 'memory_operations',
                    max_tokens=128 if title else (2400 if job['attempts'] else 1200))
                self.maintenance.emit(job,reply,'')
            except client.InvalidCompletion as exc:
                self.maintenance.emit(job,exc,'')
            except Exception as exc:
                self.maintenance.emit(job,None,str(exc) or 'Model unavailable')
        threading.Thread(target=run,daemon=True).start()

    @Slot(object,object,str)
    def accept(self,job,reply,error):
        self.memoryBusy=False
        self.memoryStatus='Idle'
        title=job.get('title')
        if not self.memoryCancel.is_set():
            try:
                if error:
                    self.memoryStatus='Deferred · '+error[:120]
                    self.enabled=False  # Retry after connection or successful foreground chat.
                elif isinstance(reply,client.InvalidCompletion):
                    raise reply
                elif title:
                    self.lib.apply_title(job,reply)
                    self.bridge.changed.emit(False)
                else:
                    self.lib.memory.apply(job,reply)
            except ValueError as exc:
                reason=str(exc)[:140]
                attempt=job['attempts']+1
                if title:
                    with self.lib.db:
                        self.lib.run("update title_jobs set attempts=attempts+1,reason=? where chat=? and mid=?",
                                     (reason,job['chat'],job['mid']))
                else:
                    self.lib.memory.reject(job,reason)
                kind='Title' if title else 'Memory'
                self.memoryStatus=f"{kind} {attempt}/3 · {reason}"
        self.changed.emit()
        self.schedule(1000)

    def save_profile(self,cfg,replace=True):
        if replace:
            self.preset('save',cfg)
            return
        models.validate(cfg)
        with self.lib.db:
            self.lib.run('insert or ignore into profiles values(?,?)',(cfg['path'],json.dumps(cfg)))

    @Slot(str,'QVariantMap',result=bool)
    def action(self,op,a):
        try:
            if op=='memory':
                self.lib.memory.manual(a['scope'],a['topic'],a['fact'],a['action'])
            elif op=='deletion':
                self.lib.memory.resolve_deletion(a['id'],bool(a['approve']))
            elif op=='toggle':
                self.pause()
                self.lib.save(memory='on' if a['on'] else 'off')
                self.schedule()
                self.bridge.changed.emit(False)
            elif op=='add':
                for cfg in models.discover(a['path']):
                    self.save_profile(cfg,False)
            elif op=='preset':
                self.preset(a['operation'],a['config'],a.get('name',''))
            elif op=='save':
                self.save_profile(a)
            elif op in ('connect','load','unload'):
                if self.bridge.mid or self.working:
                    raise ValueError("Wait for the current operation or stop generation")
                if op=='unload' and not self.manager.owned():
                    raise ValueError("No owned model to unload")
                self.pending_path=''
                if op=='load':
                    if self.manager.owned():
                        raise ValueError("Unload the owned model first")
                    a=models.validate(a)
                    self.save_profile(a)
                    self.pending_generation=a.get('generation',{})
                    self.pending_path=a['path']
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
                self.bridge.advertised[url]=names
                name=names[0]
            self.modelResult.emit(url,name,'')
        except Exception as exc:
            self.modelResult.emit('','',str(exc))

    @Slot(str,str,str)
    def connected(self,url,name,error):
        self.working=False
        if error:
            self.status="Unavailable · "+error
            if not self.manager.owned():
                self.loaded_path=self.served=''
            self.bridge.notice.emit(self.status)
        elif url:
            self.loaded_path=self.pending_path if self.manager.owned() else ''
            self.lib.local_generation=(url,name,self.pending_generation) if self.loaded_path else None
            self.bridge.caps.pop(url,None)
            self.external=not self.manager.owned()
            if not self.external:
                self.bridge.advertised.pop(url,None)
            self.status=('External · ' if self.external else 'Loaded · ')+name
            self.served=name
            try:
                self.lib.save(endpoint=url,model=name,capacity='')
            except Exception as exc:
                self.status=f"Server ready but connection preferences could not be saved · {exc}"
                self.bridge.notice.emit(self.status)
                self.changed.emit()
                return
            self.bridge.changed.emit(False)
            self.enabled=True
            self.schedule()
            if not self.external:
                self.monitor.start()
        else:
            self.lib.local_generation=None
            self.status='Stopped'
            self.bridge.changed.emit(False)
            self.loaded_path=self.served=''
            self.monitor.stop()
        self.changed.emit()

    def watch(self):
        if not self.working and not self.manager.owned():
            self.monitor.stop()
            self.loaded_path=self.served=''
            self.lib.local_generation=None
            self.status='Server exited · check llama.log'
            self.bridge.changed.emit(False)
            self.manager.unload()
            self.changed.emit()

    def shutdown(self):
        self.pause()
        self.manager.stop.set()
        if self.worker:
            self.worker.join(6)
        self.manager.unload()
