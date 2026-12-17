"""Project sources: immutable UTF-8 pages, searchable independently of chat history."""
import codecs
import hashlib
import io
import os
from pathlib import Path
import re
import stat

import attachments

PAGE = 16384
TABLES = ('source_info','source_pages','analyses','analysis_steps')
SCHEMA = """
CREATE TABLE IF NOT EXISTS source_info(
 sid INTEGER PRIMARY KEY REFERENCES sources ON DELETE CASCADE, sha TEXT NOT NULL, pages INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS source_pages(
 id INTEGER PRIMARY KEY, sid INTEGER NOT NULL REFERENCES sources ON DELETE CASCADE,
 page INTEGER NOT NULL, offset INTEGER NOT NULL, text TEXT NOT NULL, UNIQUE(sid,page));
CREATE INDEX IF NOT EXISTS project_sources ON sources(project,id);
CREATE VIRTUAL TABLE IF NOT EXISTS source_search USING fts5(scope,words,content='',contentless_delete=1);
CREATE TABLE IF NOT EXISTS analyses(
 mid INTEGER PRIMARY KEY REFERENCES messages ON DELETE CASCADE, project INTEGER NOT NULL,
 sid INTEGER NOT NULL, sha TEXT NOT NULL, size INTEGER NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS analysis_steps(
 mid INTEGER NOT NULL REFERENCES analyses ON DELETE CASCADE, level INTEGER NOT NULL,
 seq INTEGER NOT NULL, start INTEGER NOT NULL, end INTEGER NOT NULL, digest TEXT NOT NULL,
 result TEXT NOT NULL, stats TEXT NOT NULL, PRIMARY KEY(mid,level,seq));
"""


def index(db,pid,rowid,text):
    db.execute("insert into source_search(rowid,scope,words) values(?,?,?)",(rowid,pid,text))


def store(db,pid,sid,stream,size,progress):
    decoder=codecs.getincrementaldecoder('utf-8')()
    sha=hashlib.sha256()
    offset=page=0
    nonempty=False
    tail=''
    while True:
        raw=stream.read(PAGE)
        if b'\0' in raw:
            raise ValueError("Binary files are unsupported")
        try:
            text=decoder.decode(raw,final=not raw)
        except UnicodeDecodeError:
            raise ValueError("Choose UTF-8 text files") from None
        if not raw:
            break
        sha.update(raw)
        nonempty=nonempty or bool(text.strip())
        rowid=db.execute("insert into source_pages(sid,page,offset,text) values(?,?,?,?)",
                         (sid,page,offset,text)).lastrowid
        index(db,pid,rowid,tail+text)
        tail=text[-128:]
        offset+=len(text.encode())
        page+=1
        progress(offset,size)
    if not nonempty:
        raise ValueError("Choose non-empty text files")
    if offset!=size:
        raise ValueError("File size changed during import. Try again.")
    db.execute("insert into source_info values(?,?,?)",(sid,sha.hexdigest(),page))


def migrate(db):
    # Old builds stored at most 1 MiB per row. Convert one at a time.
    while True:
        row=db.execute("select id,project,size,body from sources where body!='' limit 1").fetchone()
        if not row:
            return
        sid,pid,size,body=row
        store(db,pid,sid,io.BytesIO(body.encode()),size,lambda *_:None)
        db.execute("update sources set body='' where id=?",(sid,))


def restore_index(db):
    previous=None
    tail=""
    for rowid,sid,pid,text in db.execute("""select p.id,p.sid,s.project,p.text from source_pages p
            join sources s on s.id=p.sid order by p.sid,p.page"""):
        index(db,pid,rowid,(tail if previous==sid else '')+text)
        previous,tail=sid,text[-128:]
    migrate(db)


def add(db,pid,paths,progress=lambda *_:None):
    if not paths:
        raise ValueError("Select text files")
    with db:
        for i,value in enumerate(paths,1):
            path=Path(value)
            attachments.validate_path(path)
            with os.fdopen(attachments.open_regular(path),'rb') as f:
                info=os.fstat(f.fileno())
                if not stat.S_ISREG(info.st_mode):
                    raise ValueError("Only regular files are supported")
                sid=db.execute("insert into sources(project,name,size,body) values(?,?,?,'')",
                               (pid,path.name,info.st_size)).lastrowid
                store(db,pid,sid,f,info.st_size,lambda pos,size:progress(i,len(paths),pos,size))
                if os.fstat(f.fileno()).st_mtime_ns!=info.st_mtime_ns:
                    raise ValueError("Document changed during import. Try again.")


def unindex(db,pid,sid=None):
    db.execute("""delete from source_search where rowid in (
        select p.id from source_pages p join sources s on s.id=p.sid
        where s.project=? and (? is null or s.id=?))""",(pid,sid,sid))


def excerpts(db,pid,query):
    if not pid:
        return []
    ignore=set("the this that and for with what which when where how are can you from about please tell have does source sources project document file".split())
    terms=list(dict.fromkeys(t for t in re.findall(r'[^\W_]+',query.casefold())
                             if len(t)>=3 and t not in ignore))[:12]
    if not terms:
        return []
    match='scope:"'+str(int(pid))+'" AND words:('+' OR '.join('"'+t+'"' for t in terms)+')'
    # Bound page reads even when a term occurs throughout a large collection.
    ids=[r[0] for r in db.execute("select rowid from source_search where source_search match ? limit 32",(match,))]
    ids.extend(row[0] for row in db.execute("""select p.id from sources s join source_pages p
        on p.sid=s.id and p.page=0 where s.project=? and ("""+
        ' or '.join('instr(lower(s.name),?)' for _ in terms)+") order by s.id desc limit 8",(pid,*terms)))
    best={}
    for rowid in dict.fromkeys(ids):
        row=db.execute("""select s.id,s.name,p.text,prev.text from source_pages p
            join sources s on s.id=p.sid left join source_pages prev on prev.sid=p.sid and prev.page=p.page-1
            where p.id=? and s.project=?""",(rowid,pid)).fetchone()
        if not row:
            continue
        sid,name,text,prev=row
        text=(prev or '')[-128:]+text
        title=sum(t in name.casefold() for t in terms)
        for i in range(0,len(text),1100):
            passage=text[i:i+1400]
            lower=passage.casefold()
            score=title*2+sum(t in lower for t in terms)
            if score>best.get(sid,(0,))[0]:
                best[sid]=(score,dict(name=name,text=passage))
    return [r for _,r in sorted(best.values(),key=lambda x:-x[0])[:3]]


# Interpret the object of a leading request. Never combine unrelated hits in
# separate sentences, headings, log entries or pasted Markdown tables.
REQUEST=re.compile(
    r"(?:(?:can|could|would|will) you )?(?:please )?"
    r"(?:(?P<direct>read(?: through)?|go through|analy[sz]e|review|summari[sz]e|inspect|"
    r"study|examine|process) |(?P<scoped>check|audit|translate|extract|scan|explain|compare|search|"
    r"critique|proofread) |(?:(?:give|provide|write|do) (?:me )?)?(?:a |an )?"
    r"(?:complete|full|entire) (?:analysis|review|summary|overview|breakdown|critique) of )"
    r"(?P<object>.+)",re.I)
SCOPE=re.compile(
    r"(?:(?:the|this|my|our|your|that) )?(?P<scope>entirety of|entire|whole|complete|full|"
    r"every (?:page|line|section|chapter|part|word)|all (?:of|pages|lines|sections|chapters|parts))"
    r"(?: of)?(?: |$)",re.I)
ENDING=re.compile(r" (?:in (?:its entirety|full)|cover to cover|end to end|from (?:start|beginning) to (?:the )?end)$",re.I)

LOCATION=re.compile(
    r" (?:from|in|under|on) (?:(?:the|my|our|this) )?(?:project(?:['’]s)? )?"
    r"sources(?: tab| list| section)?$",re.I)
GENERIC=re.compile(r"(?:(?:the|this|my|our|your|that) )?(?:project )?(?:document|file|source|paper|report|book|text)",re.I)


def select(db,pid,query,sid=0,*,attached=False):
    """Explicit selection wins. Never guess between documents or projects."""
    if not sid and not pid:
        return None
    sql="""select s.id,s.name,s.size,i.sha from sources s
        join source_info i on i.sid=s.id where s.project=?"""
    if sid:
        matches=[dict(r) for r in db.execute(sql+" and s.id=?",(pid,sid))]
    else:
        text=re.split(r'[.!?]\s+',query.strip(),maxsplit=1)[0]
        text=' '.join(text.split()).rstrip(' !?.')
        request=REQUEST.fullmatch(text)
        if not request:
            return None
        obj=re.split(r',? (?:and|then) (?:summari[sz]e|explain|tell|list|give|answer|report|identify|analy[sz]e)\b',
                     request['object'].casefold(),maxsplit=1)[0]
        scope=SCOPE.match(obj)
        ending=ENDING.search(obj)
        whole=bool(scope or ending or not (request['direct'] or request['scoped']))
        if request['scoped'] and not whole:
            return None
        obj=obj[:ending.start()] if ending else obj
        location=LOCATION.search(obj)
        if attached and not location:
            return None
        obj=LOCATION.sub('',obj)
        rows=[dict(r) for r in db.execute(sql,(pid,))]
        # Match literal names first, including filenames beginning with "Full ".
        quotes=' "“”\'‘’`'
        matches=[r for r in rows if r['name'].casefold()==obj.strip(quotes)]
        if not matches:
            name=obj[scope.end():] if scope else obj
            name=re.sub(r'^(?:the|this|my|our|your|that) ','',name)
            generic=GENERIC.fullmatch(name) or (whole and name=='it')
            if scope and not name and scope['scope'].startswith(('every ','all ')):
                generic=True
            if generic:
                if not rows and not location:
                    return None
                matches=rows
            else:
                name=re.sub(r'^(?:document|file|source) | (?:document|file|source)$','',name).strip(quotes)
                matches=[r for r in rows if r['name'].casefold()==name]
                if not matches:
                    if location or (whole and re.fullmatch(r'[\w.-]+\.\w+',name)):
                        raise ValueError("Check the document name in this project's Sources.")
                    return None
    if len(matches)!=1:
        raise ValueError("Choose one document by including its exact filename in your message. Check this project's Sources for names.")
    return matches[0]
