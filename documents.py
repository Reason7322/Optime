"""Project sources: immutable UTF-8 pages, searchable independently of chat history."""
from collections import Counter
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


# Generic words carry no subject signal: they appear in most documents and must
# never drag unrelated Sources into an ordinary conversation on their own.
COMMON=set("""the this that and for with what which when where how are can you from about please
tell have does source sources project document file work works working explain explains explained
should would could will shall may might must use uses used using two three many much time times
thing things way ways make makes made making get gets got getting know knows knew like likes liked
want wants wanted need needs needed also even really actually probably maybe sure okay yes nope lot
lots goes go going went come comes came done take takes took taken keep keeps kept let lets put
puts set sets run runs running start starts started end ends ended finish finishes finished
continue continues continued change changes changed changing different same show shows showed shown
give gives gave given say says said ask asks asked mean means meant part parts point points
question questions answer answers example examples case cases something anything everything nothing
someone anyone everyone one ones first second third new old good bad today tomorrow week month year
days day now still just again always often sometimes usually specifically stuff kind kinds sort
sorts around into over under very thing table tables history data""".split())


EXCERPT_LIMIT=1400
# A short topic lookup may legitimately have only one identifying word.
TOPIC=re.compile(r"\b(?:about|discuss|what happened to|what is|explain|describe)\s+([^?.!\n]+)[?.!]*$",re.I)
BLOCK=re.compile(r'\n[ \t]*\r?\n+|\n(?=#{1,6} |[-*+] |\d+\. |\x60\x60\x60|~~~)')
SENTENCE=re.compile(r'(?<=[.!?])["”’)]*\s+(?=[A-Z#*\-"])')


def _passage(text,start,end):
    """Keep the winning span, then expand to natural boundaries within budget."""
    limit=EXCERPT_LIMIT
    if len(text)<=limit:
        return text.strip()
    # Reserve room after the match for the answer, even in a long paragraph.
    left=max(0,min(start-350,len(text)-limit))
    cuts=[BLOCK,SENTENCE,re.compile(r'\n'),re.compile(r'\s+')]
    if left:
        for pattern in cuts:
            match=pattern.search(text,left,start)
            if match:
                left=match.end()
                break
        else:
            return ''  # No safe break before the match in an oversized token.
    right=min(len(text),left+limit)
    if right<len(text):
        for pattern in cuts:
            # Avoid dropping most of the answer for a break just after the hit.
            radius=120 if pattern is BLOCK else 450
            breaks=[m for m in pattern.finditer(text,max(end,right-radius),right+1)
                    if m.end()<=right]
            if breaks:
                right=breaks[-1].end()
                break
        else:
            return ''
    # Do not drag a partial fenced example into the surrounding prose.
    fences=list(re.finditer(r'(?m)^ {0,3}(?:```|~~~).*$',text))
    for opening,closing in zip(fences[::2],fences[1::2]):
        if opening.start()<left<closing.end()<=start:
            left=closing.end()
        if end<=opening.start()<right<closing.end():
            right=opening.start()
        if opening.start()<=start and end<=closing.end() and closing.end()-opening.start()<=limit:
            left=min(left,opening.start())
            right=max(right,closing.end())
            if right-left>limit:
                left,right=opening.start(),closing.end()
    return text[left:right].strip()


def _keywords(text):
    return list(dict.fromkeys(t for t in re.findall(r'[^\W_]+',text.casefold())
                              if len(t)>=3 and t not in COMMON))


def _score(text,hits,title,terms,lookup,coordinated,explicit):
    """Reject weak matches before ranking. Source size never grants eligibility."""
    present=Counter(m[0].casefold() for m in hits)
    count=len(present)
    phrase=any(a[0].casefold()!=b[0].casefold() and
               not text[a.end():b.start()].strip(" -_/")
               for a,b in zip(hits,hits[1:]))
    title_hits=len(title & present.keys())
    if not explicit:
        if count==1:
            # Coordinated topics can name a recurring entity alongside
            # an acronym absent from the source ("Discuss CS2 and Falcons").
            recurring=(coordinated and terms[-1] in present and len(hits)>=2
                       and hits[0][0][0].isupper())
            if not lookup or (len(terms)!=1 and not recurring):
                return 0
        elif count==2:
            # Two passing mentions are weak even in a tiny source.
            if len(terms)>2 or not (phrase or title_hits or min(present.values())>=2):
                return 0
        elif 3*count<2*len(terms):
            return 0
    start=hits[0].start()
    heading=text.startswith('#',text.rfind('\n',0,start)+1)
    # Reward repeated support across the subject, not a flood of
    # mentions of one name. Distinct matches dominate the ranking.
    support=sum(min(n,3) for n in present.values())
    return 100*count+4*title_hits+4*heading+2*phrase+support


def excerpts(db,pid,query):
    """Use FTS for candidates only. Require local subject evidence before inclusion."""
    if not pid:
        return []
    folded=query.casefold()
    # Exact filenames take precedence over coincidental body or stem hits.
    named=[]
    for sid,name in db.execute('select id,name from sources where project=? order by id',(pid,)):
        key=name.casefold()
        if key in folded and re.search(r'(?<![\w-])'+re.escape(key)+r'(?![\w-])',folded):
            named.append(sid)
            if len(named)==3:
                break
    topic=TOPIC.search(query.strip())
    subject=topic[1] if topic else re.sub(r"^\s*(?:what|how|why) did\s+", "", query, flags=re.I)
    question=re.match(r"^\s*(?:which|what) (\w+) (?:are|is|do|does)\b",query,re.I)
    terms=_keywords(subject)[:12]
    if not terms and not named:
        return []
    lookup=bool(topic or re.fullmatch(r'\s*[\w-]+[?!.]*\s*',query))
    coordinated=len(terms)==2 and re.fullmatch(r'[A-Z][A-Z0-9]+ and [A-Z]\w+',subject)
    ids=[row[0] for sid in named for row in db.execute(
        'select id from source_pages where sid=? and page=0',(sid,))]
    if terms:
        match='scope:"'+str(int(pid))+'" AND words:('+' OR '.join('"'+t+'"' for t in terms)+')'
        ids.extend(r[0] for r in db.execute(
            "select rowid from source_search where source_search match ? limit 32",(match,)))
    words=re.compile(r'(?<!\w)(?:'+'|'.join(map(re.escape,terms))+r')(?!\w)',re.I) if terms else None
    best={}
    for rowid in dict.fromkeys(ids):
        row=db.execute("""select s.id,s.name,p.text,substr(prev.text,-1400),substr(nxt.text,1,1400)
            from source_pages p join sources s on s.id=p.sid
            left join source_pages prev on prev.sid=p.sid and prev.page=p.page-1
            left join source_pages nxt on nxt.sid=p.sid and nxt.page=p.page+1
            where p.id=? and s.project=?""",(rowid,pid)).fetchone()
        if not row:
            continue
        sid,name,page,prev,nxt=row
        if named and sid not in named:
            continue
        text=(prev or '')+page+(nxt or '')
        if named and sid not in best:
            best[sid]=(0,name,text,0,0)
        if not words:
            continue
        title=set(_keywords(Path(name).stem))
        # A leading label can directly answer "Which X are ...?" even
        # when the rest of the turn includes unrelated preferences.
        direct=(question and not prev and re.match(
            r'^[# \t]*'+re.escape(question[1])+r'(?=\s*[·:|—\n])',page,re.I))
        if direct:
            label=question[1].casefold()
            if label in terms:
                best.setdefault(sid,(1,name,text,direct.start(),direct.end()))
        # Overlapping windows avoid summing scattered mentions across a file.
        # Neighbours supply context only. The index includes a 128-character
        # prefix from the previous page for words crossing the seam.
        begin=max(0,len(prev or '')-128)
        stop=len(prev or '')+len(page)
        for offset in range(begin,stop,320):
            hits=[m for m in words.finditer(text,offset,offset+640)
                  if m.end()==len(text) or not text[m.end()].isalnum()]
            if not hits or hits[0].start()>=stop or hits[-1].end()<=len(prev or ''):
                continue
            score=_score(text,hits,title,terms,lookup,coordinated,bool(named))
            if not score:
                continue
            start,end=hits[0].start(),hits[-1].end()
            if sid not in best or score>best[sid][0]:
                best[sid]=(score,name,text,start,end)
    result=[]
    for _,name,text,start,end in sorted(best.values(),key=lambda x:-x[0]):
        passage=_passage(text,start,end)
        if passage:
            result.append(dict(name=name,text=passage))
        if len(result)==3:
            break
    return result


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
