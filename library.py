"""Private, single-writer library. A turn starts and ends in separate commits."""
from contextlib import contextmanager
import inference
import attachments
import documents
import memory
import fcntl
import json
import os
import re
import sqlite3
import time
from pathlib import Path

SCHEMA = """
BEGIN;
CREATE TABLE projects(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
    prompt TEXT NOT NULL, expanded INTEGER NOT NULL DEFAULT 1);
CREATE TABLE chats(id INTEGER PRIMARY KEY AUTOINCREMENT, project INTEGER REFERENCES projects ON DELETE SET NULL,
    title TEXT NOT NULL, activity INTEGER NOT NULL, source TEXT UNIQUE, metadata TEXT);
CREATE INDEX recent ON chats(project,activity DESC);
CREATE TABLE messages(id INTEGER PRIMARY KEY AUTOINCREMENT, chat INTEGER NOT NULL REFERENCES chats,
    role TEXT NOT NULL, body TEXT NOT NULL, reasoning TEXT NOT NULL, status TEXT NOT NULL,
    stamp TEXT NOT NULL, request TEXT, error TEXT DEFAULT '');
CREATE INDEX timeline ON messages(chat,id);
CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
PRAGMA application_id=1280068949;
PRAGMA user_version=1;
COMMIT;
"""
DEFAULTS = dict(endpoint="http://127.0.0.1:8080/v1", model="local", prompt="",
                **dict.fromkeys(inference.SAMPLING,""), theme="Dark", warnings="75,90,95", capacity="", memory="on",
                reasoning="", zoom="")


def new_file(path):
    if not Path(path).is_absolute():
        raise ValueError("Choose an absolute path for a new file")
    return os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'wb')


class ArchiveWriter:
    def __init__(self,db):
        self.db = db
        self.run = db.execute

    def archive(self, source, metadata, messages, activity):
        with self.db:
            if self.run("select 1 from chats where source=?", (source,)).fetchone():
                return False
            title = next((m[1] for m in messages if m[0] == 'user'), messages[0][1])
            cid = self.run("insert into chats(source,metadata,title,activity) values(?,?,?,?)",
                           (source, json.dumps(metadata), ' '.join(title.split())[:72], activity)).lastrowid
            self.db.executemany("""insert into messages(chat,role,body,stamp,status,reasoning)
                values(?,?,?,?,'imported','')""", [(cid, *m) for m in messages])
            return True


class Library(ArchiveWriter):
    def __init__(self, directory):
        root = Path(directory)
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = root / 'library.sqlite3'
        self.lock = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            super().__init__(sqlite3.connect(self.path, timeout=2))
            self.db.row_factory = sqlite3.Row
            self.run("pragma trusted_schema=off")
            self.run("pragma foreign_keys=on")
            if not self.one("select count(*) from sqlite_master")[0]:
                self.db.executescript(SCHEMA)
            self.validate(self.db)
            if self.one("pragma user_version")[0]==1:
                self.db.executescript("BEGIN;"+memory.SCHEMA+"COMMIT;")
            self.run("""CREATE TABLE IF NOT EXISTS sources(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project INTEGER NOT NULL REFERENCES projects ON DELETE CASCADE,
                name TEXT NOT NULL, size INTEGER NOT NULL, body TEXT NOT NULL)""")
            # Optional metadata keeps the original projects schema restorable.
            self.run("""CREATE TABLE IF NOT EXISTS project_descriptions(
                project INTEGER PRIMARY KEY REFERENCES projects ON DELETE CASCADE,
                description TEXT NOT NULL)""")
            self.db.executescript(documents.SCHEMA)
            if self.one("pragma user_version")[0]<3:
                with self.db:
                    documents.migrate(self.db)
                    self.run("pragma user_version=3")
            self.db.executescript(memory.BACKGROUND_SCHEMA)
            if self.one("pragma user_version")[0]<4:
                with self.db:
                    memory.migrate(self.db)
                    self.run("pragma user_version=4")
            self.memory=memory.Memory(self)
            self.run("pragma journal_mode=WAL")
            self.run("pragma synchronous=FULL")
            with self.db:
                self.run("update messages set status='interrupted' where status='streaming'")
        except Exception:
            self.close()
            raise

    def close(self):
        if hasattr(self, 'db'):
            self.db.close()
        os.close(self.lock)

    @staticmethod
    def validate(db):
        if (db.execute("pragma application_id").fetchone()[0] != 1280068949 or
                db.execute("pragma user_version").fetchone()[0] not in (1,2,3,4)):
            raise ValueError("Expected an Optime database")

    def one(self, sql, *args):
        row = self.run(sql, args).fetchone()
        if row is None:
            raise ValueError("Item no longer exists")
        return row

    def rows(self, sql, *args):
        return [dict(r) for r in self.run(sql, args)]

    @contextmanager
    def reader(self):
        """Keep retrieval on the caller's thread and release the WAL reader promptly."""
        conn=sqlite3.connect(self.path.absolute().as_uri()+'?mode=ro',uri=True,timeout=2)
        try:
            conn.row_factory=sqlite3.Row
            conn.execute("pragma trusted_schema=off")
            yield conn
        finally:
            conn.close()

    local_generation=None

    def settings(self):
        values = {k: json.loads(v) for k, v in self.run("select * from settings")}
        if any(k not in DEFAULTS or not isinstance(v, str) for k, v in values.items()):
            raise ValueError("Invalid preferences")
        cfg=DEFAULTS | values
        if self.local_generation and self.local_generation[:2]==(cfg['endpoint'],cfg['model']):
            overrides=self.local_generation[2]
            cfg.update({k:overrides[k] for k in inference.SAMPLING if k in overrides})
        return cfg

    def save(self, **values):
        with self.db:
            self.db.executemany("insert or replace into settings values(?,?)",
                                [(k, json.dumps(v)) for k, v in values.items() if k in DEFAULTS])

    def projects(self):
        return self.rows("""select p.*, coalesce(d.description,'') as description from projects p
            left join project_descriptions d on d.project=p.id order by p.id desc""")

    def project(self, pid, name, prompt, description=None):
        if not name.strip():
            raise ValueError("Enter a project name")
        with self.db:
            if pid:
                self.run("update projects set name=?,prompt=? where id=?", (name.strip(), prompt, pid))
            else:
                pid = self.run("insert into projects(name,prompt) values(?,?)", (name.strip(), prompt)).lastrowid
            if description is not None:
                self.run("insert or replace into project_descriptions values(?,?)", (pid, description.strip()))
            return pid

    def change(self, action, item, value=None):
        with self.db:
            if action == "delete":
                documents.unindex(self.db,item)
                self.run("delete from pending where scope=?", (item,))
                self.run("delete from projects where id=?", (item,))
            elif action == "expand":
                self.run("update projects set expanded=? where id=?", (int(value), item))
            elif action == "move":
                self.run("update chats set project=? where id=?", (value or None, item))
            elif action == "rename" and value.strip():
                self.run("delete from title_jobs where chat=?",(item,))
                self.run("update chats set title=? where id=?", (value.strip(), item))
            else:
                raise ValueError("Enter a title")

    def title_job(self):
        # Only explicitly queued new chats. No scan or renaming of legacy titles.
        for row in self.run("""select t.*,m.body,coalesce(c.project,0) as scope
                from title_jobs t join messages m on m.id=t.mid and m.chat=t.chat
                join chats c on c.id=t.chat
                where t.attempts<3 and c.source is null and m.role='user'
                and exists(select 1 from messages a where a.chat=t.chat and a.id>m.id
                           and a.role='assistant' and a.status='complete')
                order by t.attempts,t.mid"""):
            if memory.PRIVATE.search(self.prompt(row['scope'])):
                continue
            return dict(row,title=True,messages=[
                dict(role='system',content=memory.TITLE_RULES),
                dict(role='user',content=json.dumps(dict(user=row['body'][:1600]),ensure_ascii=False))])

    def apply_title(self,job,response):
        obj=memory.structured(response)
        if not isinstance(obj,dict) or set(obj)!={'title'} or not isinstance(obj['title'],str):
            raise ValueError("Expected a single title string")
        title=obj['title'].strip()
        if not 1<=len(title)<=72 or not title.isprintable() or memory.SECRET.search(title) or memory.PRIVATE.search(title):
            raise ValueError("Invalid or sensitive chat title")
        with self.db:
            # Manual rename and deletion revoke the outstanding job, even in flight.
            if self.run("delete from title_jobs where chat=? and mid=?",(job['chat'],job['mid'])).rowcount:
                self.run("update chats set title=? where id=? and source is null",(title,job['chat']))

    def delete_chat(self,cid):
        with self.db:
            self.one("select id from chats where id=?",cid)
            # pending jobs, extras and summaries cascade from messages.
            self.run("delete from messages where chat=?",(cid,))
            self.run("delete from chats where id=?",(cid,))

    def sources(self,pid):
        return self.rows("select id,name,size from sources where project=? order by id desc",pid)

    def add_sources(self,pid,paths):
        documents.add(self.db,pid,paths)

    def remove_source(self,pid,sid):
        with self.db:
            documents.unindex(self.db,pid,sid)
            if not self.run("delete from sources where project=? and id=?",(pid,sid)).rowcount:
                raise ValueError("Source no longer exists in this project")

    def excerpts(self,pid,query):
        return documents.excerpts(self.db,pid,query)

    def chats(self, pid=0, limit=10, query=""):
        fields = "select id,title,project,source,datetime(activity,'unixepoch','localtime') as date from chats "
        if query:
            return self.rows(fields + """where instr(lower(title),lower(?)) or exists(
                select 1 from messages where chat=chats.id and
                (instr(lower(body),lower(?)) or instr(lower(reasoning),lower(?))))
                order by activity desc,id desc""", query, query, query)
        return self.rows(fields + "where project is ? order by activity desc,id desc limit ?", pid or None, limit)

    def overview(self, pid, limit):
        return self.rows("""select id,title,project,source,datetime(activity,'unixepoch','localtime') as date,
            (select substr(body,1,160) from messages where chat=chats.id and body!=''
             order by id desc limit 1) as snippet from chats
            where project=? order by activity desc,id desc limit ?""", pid, limit)

    def history(self, cid, limit=-1):
        rows=self.rows("""select m.*,e.files,e.metrics from messages m left join extras e on m.id=e.mid
                        where chat=? order by id desc limit ?""",cid,limit)[::-1]
        for r in rows:
            r['files']=json.loads(r['files'] or '[]')
            r['metrics']=json.loads(r['metrics'] or '{}')
        if rows:
            last=rows[-1]
            if last['status'] in ('failed','stopped','interrupted'):
                job=self.run("""select a.size,coalesce((select max(end) from analysis_steps
                    where mid=a.mid and level=0),0) as covered from analyses a
                    join chats c on c.id=? and c.project=a.project
                    join sources s on s.id=a.sid and s.project=a.project where a.mid=?""",
                    (cid,last['id'])).fetchone()
                if job:
                    last['resume']=dict(job)
        return rows

    def prompt(self, pid):
        return self.one("select prompt from projects where id=?", pid)[0] if pid else self.settings()['prompt']

    def search_conversations(self,query,limit=6,scope=None):
        """General relevance-ranked search over the user's own conversation library.

        No topic-specific logic: chats score by term frequency across messages,
        so follow-up clarifications naturally refine results by their terms."""
        terms=[w for w in re.split(r'\W+',str(query).lower()) if len(w)>2][:10]
        if not terms:
            return []
        best={}
        with self.reader() as reader:
            for row in reader.execute("""select m.chat,m.body,c.title,c.project,c.activity,p.name as pname,m.request
                                                from messages m join chats c on c.id=m.chat
                                                left join projects p on p.id=c.project
                                                where m.role!='system'"""):
                if scope is not None and row['request']:
                    # A model tool must not quote another project's source-based answers.
                    request=json.loads(row['request'])
                    if request.get('project')!=scope and (request.get('document') or request.get('sources')):
                        continue
                low=row['body'].lower()
                hits=sum(low.count(t) for t in terms)
                if not hits:
                    continue
                current=best.get(row['chat'])
                if current is None or hits>current['hits']:
                    positions=[low.find(t) for t in terms if low.find(t)>=0]
                    start=max(0,min(positions)-80) if positions else 0
                    best[row['chat']]=dict(id=row['chat'],title=row['title'],project=row['pname'] or '',
                                           date=row['activity'],hits=hits,
                                           snippet=' '.join(row['body'][start:start+240].split()))
        ranked=sorted(best.values(),key=lambda r:(-r['hits'],-int(r['date'] or 0)))
        return ranked[:limit]

    def effective(self,cid,pid,query,extra=None):
        prompt=self.prompt(pid)
        memories=self.memory.relevant(pid or 0,query) if self.settings()['memory']=='on' and not memory.PRIVATE.search(prompt) else []
        context=[]
        if memories:
            context.append(attachments.reference('saved_memory','selected',
                {m['topic']:m['fact'] for m in memories}))
        if extra:
            prompt='\n\n'.join(p for p in (prompt,extra.get('startup'),extra.get('policy'))
                                if p and p.strip())
            if extra.get('refs'):
                context.append(attachments.reference('memory_file','partial',extra['refs']))
        messages=[dict(role='system',content=prompt)] if prompt else []
        compact=self.run("select * from summaries where chat=? order by through desc limit 1",(cid,)).fetchone()
        through=0
        if compact:
            through=compact['through']
            messages.append(attachments.reference('summary','partial',compact['summary'],
                                                   through=through))
        rows=self._visible_rows(cid,through)
        references=[]
        for row in rows:
            files=json.loads(row['files'] or '[]')
            if files:
                messages.append(attachments.reference('attachment','full',files))
                references.append(dict(type='attachment',coverage='full',mid=row['id'],
                                       names=[f['name'] for f in files]))
            messages.append(dict(role=row['role'],content=row['body']))
        # Context applies to this request only. Attachments above stay paired
        # with their original turns, including on branches and regeneration.
        messages[-1:-1]=context
        references.extend(json.loads(m['content']) for m in context)
        return messages,prompt,dict(compact) if compact else None,references

    def _visible_rows(self,cid,through,before=None):
        return self.rows("""select id,role,body,files from (
            select m.*,e.files,lead(status) over (order by id) as next_status from messages m
            left join extras e on e.mid=m.id where chat=? and id>? and (? is null or id<?)
            ) where status='complete' and (role='assistant' or next_status is null or next_status='complete')
            order by id""",cid,through,before,before)

    def user_evidence(self,cid,mid):
        """Freeze only canonical user turns in this answer's visible branch prefix."""
        answer=self.one("select request from messages where chat=? and id=? and role='assistant'",cid,mid)
        summary=json.loads(answer['request']).get('summary')
        rows=self._visible_rows(cid,summary['through'] if summary else 0,mid)
        return tuple(row['body'] for row in rows if row['role']=='user' and row['body'].strip()
                     and not memory.PRIVATE.search(row['body']) and not memory.SECRET.search(row['body']))

    def start(self,cid,pid,body,branch=0,files=(),extra=None,source_id=0):
        """Fork a prefix for edits/retries, retaining its attachments and audit metadata."""
        cfg=self.settings()
        with self.db:
            if cid:
                chat=self.one("select * from chats where id=?",cid)
                if chat['source']:
                    raise ValueError("Imported chats are read-only")
                pid=chat['project'] or 0
            now=time.time()
            new_chat=not cid or bool(branch)
            if new_chat:
                title='New chat' if not branch else chat['title']+' · branch'
                target=self.run("insert into chats(project,title,activity) values(?,?,?)",
                                (pid or None,title,now)).lastrowid
                if branch:
                    origin=self.one("select * from messages where chat=? and id=?",cid,branch)
                    if origin['role']=='user':
                        stored=self.run("select files from extras where mid=?",(branch,)).fetchone()
                        files=json.loads(stored[0]) if stored else []
                        if not body.strip() and not files:
                            raise ValueError("Enter a message")
                    elif body or files:
                        raise ValueError("Retry an answer without extra input")
                    for (mid,) in self.run("select id from messages where chat=? and id<? order by id",(cid,branch)):
                        new=self.run("""insert into messages(chat,role,body,reasoning,status,stamp,request,error)
                            select ?,role,body,reasoning,status,stamp,request,error from messages
                            where id=?""",(target,mid)).lastrowid
                        self.run("insert into extras select ?,files,metrics from extras where mid=?",(new,mid))
                        self.run("insert into summaries select ?,?,summary,created from summaries where through=? and chat=?",
                                 (target,new,mid,cid))
                cid=target
            else:
                self.run("update chats set activity=? where id=?",(now,cid))
            if body.strip() or files:
                user=self.run("""insert into messages(chat,role,body,reasoning,status,stamp)
                    values(?,'user',?,'','complete',datetime('now'))""",(cid,body)).lastrowid
                if files:
                    self.run("insert into extras(mid,files) values(?,?)",(user,json.dumps(files,ensure_ascii=False)))
                if cfg['memory']=='on' and memory.eligible(body) and not memory.PRIVATE.search(self.prompt(pid)):
                    self.run("insert into pending(mid,scope,chat) values(?,?,?)",(user,pid or 0,cid))
            elif not branch:
                raise ValueError("Enter a message")
            query=self.one("select body from messages where chat=? and role='user' order by id desc limit 1",cid)[0]
            if new_chat and query.strip() and not (memory.PRIVATE.search(self.prompt(pid)) or
                    memory.PRIVATE.search(query) or memory.SECRET.search(query)):
                self.run("""insert into title_jobs(chat,mid)
                            select chat,id from messages where chat=? and role='user' order by id desc limit 1""", (cid,))
            messages,prompt,summary,references=self.effective(cid,pid,query,extra)
            if branch and not body:
                job=self.run("select sid from analyses where mid=?",(branch,)).fetchone()
                if job:
                    source_id=job[0]
            document=documents.select(self.db,pid,query,source_id,attached=bool(files))
            sources=[] if document else self.excerpts(pid,query)
            if sources:
                # Request-only references never enter history, search or memory jobs.
                turn=messages[-1]
                if turn['role']!='user':
                    raise ValueError("No current user turn for project references")
                messages.insert(-1,attachments.reference('project_source','partial',sources))
                references.append(dict(type='project_source',coverage='partial',
                                       names=[s['name'] for s in sources]))
            if document:
                references.append(dict(type='project_source',coverage='full requested',
                                       names=[document['name']]))
            payload=dict(model=cfg['model'],stream=True,messages=messages)
            if not document and extra and extra.get('tools'):
                payload['tools']=extra['tools']
            payload.update(inference.generation(cfg))
            # Reasoning effort maps to the template knobs the backend actually
            # supports; unsupported levels are never offered by the UI.
            effort=cfg.get('reasoning','')
            if effort=='off':
                payload['chat_template_kwargs']={'enable_thinking':False}
            elif effort:
                payload['chat_template_kwargs']={'reasoning_effort':effort}
            snapshot=json.dumps(dict(cfg,prompt=prompt,project=pid,summary=summary,sources=sources,document=document,
                                     references=references),ensure_ascii=False)
            mid=self.run("""insert into messages(chat,role,body,reasoning,status,stamp,request)
                values(?,'assistant','','','streaming',datetime('now'),?)""",(cid,snapshot)).lastrowid
            if document:
                self.run("insert into analyses values(?,?,?,?,?,?)",
                         (mid,pid,document['id'],document['sha'],document['size'],json.dumps(payload,ensure_ascii=False)))
        return cid,mid,payload

    def resume(self,cid,pid,mid):
        with self.db:
            row=self.one("""select a.payload from analyses a join messages m on m.id=a.mid
                join chats c on c.id=m.chat join sources s on s.id=a.sid
                join source_info i on i.sid=s.id and i.sha=a.sha
                where m.chat=? and c.project=? and a.project=c.project and s.project=c.project
                and a.mid=? and m.status in ('interrupted','failed','stopped')
                and a.mid=(select max(id) from messages where chat=c.id)""",cid,pid,mid)
            if json.loads(row[0])['model']!=self.settings()['model']:
                raise ValueError("Select the original model to resume this analysis")
            self.run("update messages set status='streaming',error='',body='',reasoning='' where id=?",(mid,))

    def finish(self,mid,body,reasoning,status,error="",metrics=None):
        with self.db:
            if self.run("""update messages set body=?,reasoning=?,status=?,error=?
                         where id=? and status='streaming'""",(body,reasoning,status,error,mid)).rowcount!=1:
                raise ValueError("Generation no longer active")
            if metrics:
                self.run("""insert into extras(mid,metrics) values(?,?) on conflict(mid)
                            do update set metrics=excluded.metrics""",(mid,json.dumps(metrics)))

    def compact(self,cid,summary):
        if not summary.strip() or len(summary)>16000:
            raise ValueError("Enter a summary up to 16,000 characters")
        with self.db:
            last=self.one("""select m.id from messages m join chats c on c.id=m.chat
                            where c.source is null and m.chat=? and m.role='assistant' and m.status='complete'
                            order by m.id desc limit 1""",cid)[0]
            self.run("insert into summaries values(?,?,?,?)",(cid,last,summary,time.time()))

    @contextmanager
    def import_writer(self):
        # The main library retains the exclusive profile lock.
        db = sqlite3.connect(self.path, timeout=5)
        try:
            db.execute("pragma trusted_schema=off")
            db.execute("pragma foreign_keys=on")
            db.execute("pragma synchronous=FULL")
            yield ArchiveWriter(db)
        finally:
            db.close()

    def export(self, cid, path):
        data = dict(self.one("select * from chats where id=?", cid), messages=self.history(cid),
                    summaries=self.rows("select * from summaries where chat=?",cid))
        with new_file(path) as file:
            file.write(json.dumps(data, ensure_ascii=False, indent=2).encode())
            file.flush()
            os.fsync(file.fileno())

    def backup(self, path):
        with new_file(path):
            pass
        dest = sqlite3.connect(path)
        try:
            self.db.backup(dest)
            dest.execute("pragma journal_mode=delete")
            if dest.execute("pragma integrity_check").fetchone()[0] != 'ok':
                raise ValueError("Backup integrity check failed")
        finally:
            dest.close()

    def restore(self, path):
        if self.one("select (select count(*) from chats)+(select count(*) from projects)+(select count(*) from revisions)+(select count(*) from profiles)")[0]:
            raise ValueError("Restore requires an empty library. Start with --library /new/directory")
        src = sqlite3.connect(Path(path).resolve(strict=True).as_uri() + '?mode=ro&immutable=1', uri=True)
        try:
            src.execute("pragma trusted_schema=off")
            self.validate(src)
            if (src.execute("pragma integrity_check").fetchone()[0] != 'ok' or
                    src.execute("pragma foreign_key_check").fetchone()):
                raise ValueError("Damaged backup")
            with self.db:
                self.run("delete from settings")
                tables=('projects','chats','messages','settings')
                version=src.execute("pragma user_version").fetchone()[0]
                if version>=2:
                    tables+=memory.TABLES
                    if version<4:
                        # Legacy backups predate stable ids and deletion proposals.
                        tables=tuple(t for t in tables if t!='memory_deletions')
                    if version>=3 or src.execute("select 1 from sqlite_master where type='table' and name='sources'").fetchone():
                        tables+=('sources',)
                        if version>=3:
                            tables+=documents.TABLES
                if src.execute("select 1 from sqlite_master where type='table' and name='project_descriptions'").fetchone():
                    tables+=('project_descriptions',)
                for optional in ('memory_issues','title_jobs'):
                    if src.execute("select 1 from sqlite_master where type='table' and name=?", (optional,)).fetchone():
                        tables+=(optional,)
                legacy={'memories':['scope','topic','fact','status','protected','source','created','updated'],
                        'revisions':['id','scope','topic','record','reason']}
                for table in tables:
                    if version<4 and table in legacy:
                        cols=[row[1] for row in src.execute(f"pragma table_info({table})")]
                        if cols!=legacy[table]:
                            raise ValueError("Unexpected backup schema")
                        marks=','.join('?' for _ in legacy[table])
                        rows=src.execute(f"select {','.join(legacy[table])} from {table}")
                        self.db.executemany(f"insert into {table}({','.join(legacy[table])}) values({marks})",rows)
                        continue
                    if src.execute("select sql from sqlite_master where name=?", (table,)).fetchone() != (
                            self.one("select sql from sqlite_master where name=?", table)[0],):
                        raise ValueError("Unexpected backup schema")
                    rows = src.execute(f"select * from {table}")
                    marks = ','.join('?' for _ in rows.description)
                    self.db.executemany(f"insert into {table} values({marks})", rows)
                if version>=2 and version<4:
                    memory.link_revisions(self.db)
                self.run("update messages set status='interrupted' where status='streaming'")
                documents.restore_index(self.db)
                self.settings()
        finally:
            src.close()
