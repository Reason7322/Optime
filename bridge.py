from functools import partial
import analysis_run
import documents
import attachments
import contextfiles
import memory
import metrics
import models
import inference
from runtime import Runtime
import threading
import toolflow
import webtools
import secrets
import time
from PySide6.QtCore import QObject, Signal, Slot, QUrl, Qt, QEvent
from PySide6.QtGui import QGuiApplication
from urllib.parse import urlsplit
import appearance
import archive
import client

CONVERSATION_TOOL=dict(type='function',function=dict(
    name='search_conversations',
    description=("Search the user's Optime conversation history for a subject. Returns ranked "
                 "conversations with title, date, project and snippet. Use it for questions like "
                 "'remember when we discussed X'. When the user corrects or clarifies the subject, "
                 "search again with the clarified terms instead of reusing unrelated results."),
    parameters=dict(type='object',properties=dict(
        query=dict(type='string',description='Subject terms of the discussion')),
        required=['query'],additionalProperties=False)))

# Human-readable activity labels for workspace tools; unknown names fall back
# to the raw identifier.
TOOL_LABELS=dict(web_search='Searching the web',web_fetch='Reading a webpage',
                 read_file='Reading files',write_file='Writing files',
                 edit_file='Editing files',search_files='Searching files',
                 list_directory='Listing folders',search_conversations='Searching conversations',
                 search_memories='Searching memories',list_memories='Browsing memories',
                 read_memory='Reading memory',save_memory='Saving memory',
                 update_memory='Updating memory',rename_memory='Renaming memory topic',
                 merge_memories='Merging memories',
                 propose_memory_deletion='Proposing memory deletion')


EFFORTS = ('low','high','xhigh')


class Bridge(QObject):
    changed = Signal(bool)
    measurement = Signal(object)
    contextChanged = Signal(dict)
    filesChanged = Signal(list)
    notice = Signal(str)
    progress = Signal(str,str)
    documentProgress = Signal(str)
    activity = Signal(str,str)
    sourceFinished = Signal(str)
    discovered = Signal(str,list)
    received = Signal(str,str,str)
    imported = Signal(str)
    toolActivity = Signal(list)
    zoomRequested = Signal(int)
    reviewRequested = Signal(str,str,str,bool)
    reviewEnded = Signal(str)
    webPermissionChanged = Signal()

    def __init__(self, library, theme_dir, glass=None):
        super().__init__()
        self.lib = library
        self.runtime=Runtime(self)
        self.stats={}
        self.files={}
        self.measurement.connect(self.measure)
        self.theme_dir = theme_dir
        self.glass = glass
        self.palettes,self.errors = appearance.themes(theme_dir,self.glass)
        self.cid = self.pid = self.mid = 0
        self.limits = {}
        self.limit = 60
        self.counts = {}
        self.query = self.body = self.reason = ''
        self.cancel = threading.Event()
        self.pending = None
        self.received.connect(self.receive)
        self.saved = time.monotonic()
        self.sourceCancel=None
        self.analysisWorker=None
        self.sourceFinished.connect(self.finishSources)
        self.importing = False
        self.imported.connect(self.after_import)
        self.context = contextfiles.ContextFiles(self.lib.path.parent)
        self.toollog = []
        self.review = None
        # Session-scoped per-chat web authorization; never persisted.
        self.web_allowed = set()
        self.advertised = {}
        self.caps = {}

    @Slot(result=QUrl)
    def geometryFile(self):
        # Keep window geometry out of conversation backups and isolated per profile.
        return QUrl.fromLocalFile(str(self.lib.path.parent.absolute()/'geometry.ini'))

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
        return dict(cfg=dict(cfg,name=models.display(cfg['model'])), palette=self.palettes[cfg['theme']],
                    themeSamples={k:[v['surface'],v['text'],v['accent']] for k,v in self.palettes.items()},
                    themes=list(self.palettes),glass=bool(self.glass) and cfg['theme']=='LiquidGlass',
                    glassAvailable=bool(self.glass),
                    directory=str(self.theme_dir), library=str(l.path.parent), themeErrors='\n'.join(self.errors),
                    sources=l.sources(self.pid) if self.pid and not self.cid else [],
                    nav=nav, projects=projects, project=project, cid=self.cid,pid=self.pid,
                    chat=chat, overview=overview[:self.counts.get(self.pid,10)],
                    more=len(overview)>self.counts.get(self.pid,10),
                    prompt=l.prompt(self.pid), busy=bool(self.mid), importing=self.importing, adding=self.sourceCancel is not None,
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

    def draft_key(self):
        return ('chat',self.cid) if self.cid else ('project',self.pid)

    def eventFilter(self,obj,event):
        # Ctrl+wheel zooms the whole UI from anywhere, without consuming plain scroll.
        if event.type()==QEvent.Type.Wheel:
            delta=event.angleDelta().y()
            if delta and event.modifiers() & Qt.ControlModifier:
                self.zoomRequested.emit(1 if delta>0 else -1)
                return True
        return False

    @Slot(result='QVariantList')
    def attached(self):
        return [dict(name=f['name'],size=f['size']) for f in self.files.get(self.draft_key(),[])]

    @Slot(result='QVariantList')
    def model_options(self):
        """Merged chooser entries: advertised ids, local profiles and the current model."""
        cfg = self.lib.settings()
        rt = self.runtime
        profiles = {p['path']:p for p in rt.profiles()}
        ids = dict.fromkeys([*self.advertised.get(cfg['endpoint'], []), *profiles])
        current = cfg['model']
        if current == rt.served and rt.loaded_path:
            current = rt.loaded_path
            if rt.served != current:
                ids.pop(rt.served, None)
        if current not in ids:
            ids = {current:None, **ids}
        items = []
        for key in ids:
            profile = profiles.get(key)
            loaded = rt.is_loaded(key) and bool(key)
            advertised = key in self.advertised.get(cfg['endpoint'], [])
            items.append(dict(id=key, name=rt.profile_label(profile) if profile else models.display(key),
                              selected=key==current, loaded=loaded, local=bool(profile), advertised=advertised,
                              available=rt.can_load(profile) if profile else bool(key and not rt.working and not self.mid)))
        return items

    @Slot(str,result=bool)
    def chooseModel(self,key):
        if self.mid or self.runtime.working:
            return False
        if key and self.runtime.is_loaded(key):
            return self.act('selectModel',dict(value=self.runtime.served))
        if any(p['path']==key for p in self.runtime.profiles()):
            return self.runtime.choose(key)
        return self.act('selectModel',dict(value=key))

    @Slot(result='QVariantMap')
    def effort_caps(self):
        caps = self.caps.get(self.lib.settings()['endpoint'], {})
        levels = caps.get('reasoning_effort_levels') or []
        return dict(caps, reasoning_effort_levels=[v for v in EFFORTS if v in levels])

    @Slot()
    def probe_caps(self):
        """Background /props probe so the effort control reflects real backend support."""
        url = self.lib.settings()['endpoint']
        if url in self.caps:
            return
        self.caps[url] = {}
        def run():
            try:
                root = urlsplit(url)
                if root.path.rstrip('/') != '/v1':
                    self.caps[url] = {}
                    return
                props = client.request_json(f'{root.scheme}://{root.netloc}', '/props')
                self.caps[url] = props.get('chat_template_caps') or {}
            except Exception:
                self.caps[url] = {}
            self.changed.emit(False)
        threading.Thread(target=run, daemon=True).start()

    @Slot('QVariantList',result=bool)
    def attach(self,urls):
        try:
            if self.cid and self.lib.one('select source from chats where id=?',self.cid)[0]:
                raise ValueError("Imported chats are read-only")
            key=self.draft_key()
            paths=[self.localPath(QUrl(url)) for url in urls]
            self.files[key]=attachments.read_files(paths,self.files.get(key,[]))
            self.filesChanged.emit(self.attached())
            cap=self.stats.get('capacity') or int(self.lib.settings()['capacity'] or 0)
            if cap:
                file_estimate=sum(f['size']//3+20 for f in self.files[key])
                remaining=cap-self.stats.get('input',0)-self.stats.get('output',0)
                if file_estimate>=remaining:
                    self.notice.emit("Attachments may exceed remaining context · checked again on send")
            return True
        except Exception as exc:
            hint=" Use a project’s Sources tab for large documents." if "per message" in str(exc) else ""
            self.notice.emit(f"Attachment rejected · {exc}{hint}")
            return False

    @Slot(object)
    def measure(self,stats):
        before=metrics.display(self.stats)['warning']
        self.stats=stats
        info=metrics.display(stats)
        self.contextChanged.emit(dict(info,stats=stats))
        if self.mid and not stats.get('documentPass') and info['warning']>before:
            self.notice.emit("Context warning · "+info['label']+" · click context to compact")

    @Slot(int,'QVariantList',result=bool)
    def addSources(self,pid,urls):
        try:
            if not pid or pid!=self.pid or self.cid:
                raise ValueError("Open the project first")
            if self.importing or self.mid:
                raise ValueError("Wait for the current operation")
            paths=[self.localPath(QUrl(url)) for url in urls]
            cancel=self.sourceCancel=threading.Event()
            self.importing=True
            self.changed.emit(False)
            self.documentProgress.emit("Adding sources…")
            threading.Thread(target=self.ingestSources,args=(pid,paths,cancel)).start()
            return True
        except Exception as exc:
            self.notice.emit("Source rejected · "+str(exc))
            return False

    def ingestSources(self,pid,paths,cancel):
        last=0
        def report(i,count,done,size):
            nonlocal last
            if cancel.is_set():
                raise InterruptedError("Import cancelled")
            if time.monotonic()-last>.12:
                last=time.monotonic()
                self.documentProgress.emit(f"Adding file {i} of {count} · {done*100//size}%")
        try:
            with self.lib.import_writer() as writer:
                documents.add(writer.db,pid,paths,report)
            self.sourceFinished.emit("")
        except Exception as exc:
            self.sourceFinished.emit(str(exc))

    @Slot(str)
    def finishSources(self,error):
        self.importing=False
        self.sourceCancel=None
        self.documentProgress.emit("")
        self.changed.emit(False)
        if error:
            self.notice.emit("No sources added · "+error)

    @Slot(int,int,result='QVariantMap')
    def sourcePage(self,sid,page):
        try:
            return dict(self.lib.one("""select p.text,i.pages from sources s join source_pages p on p.sid=s.id
                join source_info i on i.sid=s.id where s.project=? and s.id=? and p.page=?""",self.pid,sid,page))
        except ValueError as exc:
            self.notice.emit(str(exc))
            return {}

    def analyze(self,mid,cfg,cancel):
        result=''
        try:
            with self.lib.import_writer() as writer:
                task=analysis_run.Analysis(writer.db,mid,cfg,cancel,
                    lambda text:self.documentProgress.emit(text),self.measurement.emit,
                    lambda stage,detail:self.activity.emit(stage,detail))
                result=task.run()
            end='DONE'
        except Exception as exc:
            end="Document analysis incomplete · "+(str(exc) or "Missing document data")
        self.documentProgress.emit("")
        self.activity.emit('','')
        self.received.emit(result if not cancel.is_set() else '','',end)

    @Slot(str,'QVariantMap',result=bool)
    def act(self,op,a):
        try:
            l = self.lib
            item = int(a.get('id',0))
            value = a.get('value','')
            if self.sourceCancel is not None:
                if op=='stop':
                    self.sourceCancel.set()
                    return True
                raise ValueError("Finish or cancel the import first")
            if op=='remove':
                self.files[self.draft_key()].pop(item)
                self.filesChanged.emit(self.attached())
                return True
            if op=='copy':
                QGuiApplication.clipboard().setText(value)
                self.notice.emit("Copied")
                return True
            if op=='close':
                self.cancel.set()
                if self.analysisWorker and self.analysisWorker.is_alive():
                    self.notice.emit("Stopping document analysis. Close again when it stops.")
                    return False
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
                self.palettes,self.errors = appearance.themes(self.theme_dir,self.glass)
                l.save(theme=value if value in self.palettes else 'Dark')
            elif op=='settings':
                client.validate(a['endpoint'])
                if not a['model'].strip():
                    raise ValueError("Enter a model name")
                if a.get('reasoning','') not in ('','off',*EFFORTS):
                    raise ValueError("Unsupported reasoning effort")
                inference.generation(a)
                if 'warnings' in a:
                    cuts=[int(x) for x in a['warnings'].split(',')]
                    if len(cuts)!=3 or cuts!=sorted(set(cuts)) or min(cuts)<1 or max(cuts)>100:
                        raise ValueError("Use three increasing warning percentages")
                if a.get('capacity') and not 1<=int(a['capacity'])<=10000000:
                    raise ValueError("Invalid manual capacity")
                if a['endpoint']!=l.settings()['endpoint'] or a['model']!=l.settings()['model']:
                    self.runtime.pause()
                    self.runtime.enabled=False
                # A profile snapshot belongs to the owned connection. Saving
                # instructions must not copy it into unrelated server settings.
                current=l.settings()
                if l.local_generation and all(a.get(k,current[k])==current[k] for k in inference.SAMPLING):
                    a={k:v for k,v in a.items() if k not in inference.SAMPLING}
                else:
                    l.local_generation=None
                l.save(**a)
            elif op=='search':
                self.query=value
            elif op in ('more','less'):
                self.counts[item] = self.counts.get(item,10 if item else 30)+10 if op=='more' else (10 if item else 30)
            elif op=='older':
                self.limit += 60
                self.limits[self.cid]=self.limit
            elif op=='expand':
                l.change(op,item,value)
            elif op=='effort':
                if value not in ('','off',*EFFORTS):
                    raise ValueError("Unsupported reasoning effort")
                l.save(reasoning=value)
            elif op=='zoom':
                try:
                    z=float(value)
                except (TypeError,ValueError):
                    raise ValueError("Invalid zoom")
                if not 0.75<=z<=2.0:
                    raise ValueError("Zoom must stay within 75–200%")
                l.save(zoom=f"{z:.3f}")
            elif op=='selectModel':
                if not isinstance(value,str) or not value.strip():
                    raise ValueError("Choose a model")
                l.save(model=value.strip())
                if self.runtime.served and value.strip()!=self.runtime.served and value.strip() not in self.advertised.get(l.settings()['endpoint'],[]):
                    self.notice.emit("Model selected · it is not running. Load it under Settings → Advanced → Local models.")
            elif self.mid:
                raise ValueError("Stop the current response first")
            elif op=='removeSource':
                l.remove_source(self.pid,item)
            elif op=='deleteChat':
                if self.importing or self.pending:
                    raise ValueError("Finish importing or saving first")
                l.delete_chat(item)
                self.files.pop(('chat',item),None)
                self.limits.pop(item,None)
                if self.cid==item:
                    self.cid=0
                    self.limit=60
                    self.measure({})
                    self.filesChanged.emit(self.attached())
            elif op=='open':
                self.pid = (l.one("select project from chats where id=?",item)[0] or 0) if item else int(a.get('pid',0))
                self.cid = item
                self.limit = self.limits.get(item,60)
                self.activity.emit('','')
                last=l.run("select metrics from extras join messages on messages.id=extras.mid where chat=? and role='assistant' order by mid desc limit 1",(item,)).fetchone()
                import json
                self.measure(json.loads(last[0]) if last else {})
                self.filesChanged.emit(self.attached())
            elif op=='compact':
                l.compact(self.cid,value)
                self.measure({})
                self.notice.emit("Summary saved · original messages retained")
            elif op=='project':
                pid = l.project(item,a['name'],value,a.get('description'))
                if not item:
                    self.pid,self.cid = pid,0
            elif op in ('delete','move','rename'):
                l.change(op,item,value)
                if op=='delete' and self.pid==item:
                    self.pid=0
                if op=='move' and self.cid==item:
                    self.pid=value
            elif op in ('send','resume'):
                cfg = l.settings()
                client.validate(cfg['endpoint'])
                if self.runtime.working:
                    raise ValueError("Wait for model management to finish")
                self.runtime.pause()
                if op=='resume':
                    l.resume(self.cid,self.pid,item)
                    self.mid=item
                else:
                    key=self.draft_key()
                    extra,access,memtools=self.workspace_request(self.pid,value)
                    use_draft=not (item or a.get("source") or a.get("memoryRequest"))
                    self.cid,self.mid,payload=l.start(self.cid,self.pid,value,item,
                        self.files.get(key,[]) if use_draft else [],extra,int(a.get('source',0)))
                    if use_draft:
                        self.files.pop(key,None)
                    self.filesChanged.emit(self.attached())
                self.measure({})
                self.body=self.reason=''
                self.toollog=[]
                self.progress.emit('','')
                self.cancel=threading.Event()
                self.activity.emit('preparing','Preparing request')
                if l.run("select 1 from analyses where mid=?",(self.mid,)).fetchone():
                    self.analysisWorker=threading.Thread(target=self.analyze,args=(self.mid,cfg,self.cancel))
                    self.analysisWorker.start()
                else:
                    session=toolflow.Session(access,self.cancel,
                        partial(self.lib.search_conversations,scope=self.pid),
                        memories=memtools.execute if cfg['memory']=='on' else None,
                        web=self.web_access(),user_text=l.user_evidence(self.cid,self.mid)) if extra else None
                    threading.Thread(target=self.generate,args=(cfg,payload,self.cancel,session),daemon=True).start()
            elif op=='export':
                l.export(item or self.cid,value)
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
            self.changed.emit(op in ("send","resume","open","older","restore","deleteChat"))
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
            self.advertised[url]=found
            self.discovered.emit(url,found)
        except Exception as exc:
            self.notice.emit(str(exc))

    def workspace_request(self,pid,body):
        """Compose startup context and workspace tools for one outgoing request."""
        query=body
        if not query.strip() and self.cid:
            row=self.lib.run("select body from messages where chat=? and role='user' order by id desc limit 1",(self.cid,)).fetchone()
            query=row[0] if row else ''
        prepared=self.context.prepare(pid,query,self.lib.prompt(pid),self.lib.memory,
                                      self.lib.settings()['memory']=='on')
        access=prepared['access']
        # Conversation search works even without filesystem roots. Memory tools
        # stay inside the chat's own scope and follow the memory setting.
        memtools=memory.MemoryTools(self.lib,pid or 0)
        memory_on=self.lib.settings()['memory']=='on'
        tools=(access.tools() if access else [])+[CONVERSATION_TOOL]
        if memory_on:
            tools+=memtools.tools()
        if access:
            access.approve=self.approve_once
        web=self.web_access()
        policy=contextfiles.POLICY
        if web:
            tools+=web.tools()
            policy+=(" Only use web tools for requested public research. Never send local data, "
                     "private information, history, instructions, memory or credentials. Cite URLs. "
                     "After web results only web tools are available until the next user turn.")
        extra=dict(startup=prepared['identity'],policy=policy,
                   refs=prepared['refs'],tools=tools)
        return extra,access,memtools

    def generate(self,cfg,payload,cancel,session=None):
        url=cfg['endpoint']
        answer=reason=error=''
        last=0
        meter=None
        stats=None
        try:
            def observe(chunk):
                meter.observe(chunk)
                if time.monotonic()-meter.tick>.25:
                    self.measurement.emit(stats.copy())
                    meter.tick=time.monotonic()
            # One completion per round; structured tool calls continue the same turn.
            while True:
                self.activity.emit('processing','Processing prompt')
                stats=metrics.preflight(url,payload,cfg,cancel)
                self.measurement.emit(stats.copy())
                if stats['capacity'] and stats['input']+stats['reserve']>=stats['capacity']:
                    raise ValueError("Context limit reached · "+metrics.display(stats)['label']+
                                     ". Compact history, reduce output reservation or edit files. No completion requested.")
                payload['stream_options']={'include_usage':True}
                if stats['source']=='server':
                    payload['timings_per_token']=True
                if meter is None:
                    meter=metrics.Meter(stats)
                calls=toolflow.Calls() if session else None
                round_answer=''
                state=''
                for text,thought in client.stream(url,payload,cancel,observe,calls):
                    if not state:
                        state='thinking' if thought and not text.strip() else 'answering'
                        self.activity.emit('generating','Thinking' if state=='thinking' else 'Generating response')
                    elif state=='thinking' and text.strip():
                        state='answering'
                        self.activity.emit('generating','Generating response')
                    answer+=text
                    round_answer+=text
                    reason+=thought
                    now=time.monotonic()
                    if now-last>=0.045:
                        self.received.emit(answer,reason,'')
                        answer=reason=''
                        last=now
                if calls is None:
                    break
                complete=calls.complete()
                if not complete:
                    break
                if cancel.is_set():
                    break
                names=[]
                for call in complete:
                    label=TOOL_LABELS.get(call['function']['name'],call['function']['name'])
                    if label not in names:
                        names.append(label)
                self.activity.emit('tool','Running '+' · '.join(names))
                session.respond(payload['messages'],complete,round_answer)
                if session.web_only:
                    payload['tools']=session.web.tools()
                self.toollog=list(session.activity)
                self.toolActivity.emit(self.toollog[-30:])
        except Exception as exc:
            error=str(exc) or 'Connection failed'
        if meter:
            self.measurement.emit(meter.finish().copy())
        self.received.emit(answer,reason,error or 'DONE')

    def web_access(self):
        config=self.context.data.get('web',{})
        if config.get('enabled'):
            return webtools.Web(config['provider'],
                                lambda action,detail:self.approve_once(action,detail,web=True))

    def approve_once(self,action,detail,web=False):
        # Called on the generation thread. A response is valid only for this exact review.
        if web and self.cid and self.cid in self.web_allowed:
            return True
        token=secrets.token_hex(16)
        done=threading.Event()
        cancel=self.cancel
        review=dict(token=token,done=done,allowed=False,web=web)
        self.review=review
        self.reviewRequested.emit(token,action,detail,web)
        try:
            while not cancel.is_set():
                if done.wait(.1):
                    return review['allowed'] and not cancel.is_set()
            return False
        finally:
            self.review=None
            self.reviewEnded.emit(token)

    @Slot(str,bool)
    def decide(self,token,allowed):
        review=self.review
        if review and review['token']==token and not review['done'].is_set():
            review['allowed']=allowed
            review['done'].set()

    @Slot(str)
    def decideAll(self,token):
        review=self.review
        if review and review['token']==token and review['web'] and not review['done'].is_set():
            review['allowed']=True
            review['done'].set()
            if self.cid:
                self.web_allowed.add(self.cid)
            self.webPermissionChanged.emit()

    @Slot(result=bool)
    def webAllowed(self):
        return bool(self.cid and self.cid in self.web_allowed)

    @Slot(result=bool)
    def revokeWeb(self):
        if self.cid and self.cid in self.web_allowed:
            self.web_allowed.discard(self.cid)
            self.webPermissionChanged.emit()
            return True
        return False

    @Slot(result='QVariantMap')
    def workspace_state(self):
        ctx=self.context
        return dict(web=ctx.data.get('web',dict(enabled=False,provider='')),
                    roots=ctx.data['roots'],instructions=ctx.data['instructions'],
                    error=ctx.error,policy=contextfiles.POLICY,activity=self.toollog[-30:])

    @Slot('QVariantMap',result=bool)
    def save_workspace(self,data):
        try:
            if self.mid:
                raise ValueError('Finish or stop the response before changing permissions')
            self.context.save(data)
            self.changed.emit(False)
            return True
        except Exception as exc:
            self.notice.emit(f"Workspace rejected · {exc}")
            return False

    @Slot(result=str)
    def startup_text(self):
        try:
            return self.context.startup()
        except Exception as exc:
            return f"Unavailable · {exc}"

    @Slot(str,str,str)
    def receive(self,answer,reason,end):
        if not self.mid:
            return
        self.body+=answer
        self.reason+=reason
        self.progress.emit(self.body,self.reason)
        if end:
            self.activity.emit('','')
            status='stopped' if self.cancel.is_set() else 'complete' if end=='DONE' else 'failed'
            self.persist(status,end if status=='failed' else '')
        elif time.monotonic()-self.saved>1 and not self.pending:
            self.persist('streaming','')

    def persist(self,status,error):
        try:
            self.lib.finish(self.mid,self.body,self.reason,status,error,self.stats)
            self.saved=time.monotonic()
            self.pending=None
            if status!='streaming':
                self.mid=0
                if status=='complete':
                    self.runtime.enabled=True
                self.runtime.schedule()
                self.runtime.changed.emit()
                self.changed.emit(True)
        except Exception as exc:
            self.pending=(status,error)
            self.cancel.set()
            self.changed.emit(True)
            self.notice.emit(f"Response not saved · {exc}. Retry before closing.")
