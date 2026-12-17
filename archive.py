"""Read only explicitly selected transcript files. Never follow paths in a database."""
import gzip
import json
import sqlite3
from compression import zstd
from datetime import datetime
from pathlib import Path

SUFFIXES = ('.jsonl', '.jsonl.gz', '.jsonl.zst', '.jsonl.zstd')


def transcript(path):
    opener = gzip.open if path.suffix == '.gz' else zstd.open if path.suffix in ('.zst', '.zstd') else open
    meta, messages, events = {}, [], []
    total = 0
    activity = 0
    with opener(path, 'rb') as file:
        while line := file.readline(8 * 1024**2 + 1):
            total += len(line)
            if len(line) > 8 * 1024**2 or total > 128 * 1024**2:
                raise ValueError("Transcript exceeds 8 MiB per line or 128 MiB total")
            if not line.strip():
                continue
            row = json.loads(line.decode())
            kind, p = row.get('type'), row.get('payload', {})
            stamp = str(row.get('timestamp', ''))
            if kind == 'session_meta':
                if meta:
                    raise ValueError("Multiple session headers")
                meta = {k: p[k] for k in ('session_id','id','timestamp','cwd','originator','cli_version',
                                          'source','model_provider') if k in p}
            elif kind == 'response_item' and p.get('type') == 'message' and p.get('role') in ('user','assistant'):
                content = p['content']
                body = content if isinstance(content,str) else '\n'.join(
                    c['text'] for c in content if c.get('type') in ('input_text','output_text','text'))
                if body.strip():
                    messages.append((p['role'], body, stamp))
            elif kind == 'event_msg' and p.get('type') in ('user_message','agent_message') and p.get('message'):
                events.append(('user' if p['type']=='user_message' else 'assistant',p['message'],stamp))
            try:
                activity = max(activity, int(datetime.fromisoformat(stamp).timestamp()))
            except (ValueError, OverflowError, OSError):
                pass
    sid = meta.get('session_id') or meta.get('id')
    if not isinstance(sid,str) or not sid.strip() or len(sid)>256 or not (messages or events):
        raise ValueError("Missing session ID or readable messages")
    return 'codex:' + sid, dict(meta, path=str(path)), messages or events, activity


def ingest(lib, name):
    path = Path(name).expanduser()
    if not path.is_absolute() or path.is_symlink():
        raise ValueError("Select an absolute, non-symlink path")
    path = path.resolve(strict=True)
    if path.is_dir():
        files = sorted(f for f in path.rglob('*') if f.name.endswith(SUFFIXES))
    elif path.suffix in ('.sqlite','.db','.sqlite3') and path.is_file():
        # Codex state.sqlite is an index, not message storage. Match only local sibling
        # transcripts beneath this archive, never arbitrary rollout_path entries.
        db = sqlite3.connect(path.as_uri()+'?immutable=1&mode=ro', uri=True)
        try:
            db.execute("pragma trusted_schema=off")
            if not db.execute("select 1 from sqlite_master where type='table' and name='threads'").fetchone():
                raise ValueError("Expected a Codex threads index")
            names = {Path(row[0]).name for row in db.execute("select rollout_path from threads where rollout_path is not null")}
            files = [f for f in path.parent.rglob('*') if f.name in names and f.name.endswith(SUFFIXES)]
        finally:
            db.close()
    else:
        files = [path]
    if not files:
        raise ValueError("No compatible JSONL files found beside this index or in the folder")
    added = duplicates = 0
    errors = []
    for file in files:
        try:
            if file.is_symlink() or not file.is_file() or not file.name.endswith(SUFFIXES):
                raise ValueError("Expected regular .jsonl, .jsonl.gz or .jsonl.zst")
            if lib.archive(*transcript(file)):
                added += 1
            else:
                duplicates += 1
        except Exception as exc:
            errors.append(f"{file.name}: {exc}")
    return f"{added} imported · {duplicates} already present · {len(errors)} failed" + ''.join('\n'+e for e in errors[:5])
