"""Filesystem capabilities for local model tools. Linux directory descriptors pin each walk."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import secrets
import stat

from attachments import TYPES

MAX_EDIT = 65536
PAGE = 12000
MAX_READ = 16 << 20
MAX_SCAN = 64 << 20
MAX_ENTRIES = 3000
DIR_FLAGS = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
NAME_DENY = re.compile(
    r'(?:^|[_. -])(?:secrets?|credentials?|passwords?|passwd|tokens?|api[_-]?keys?|'
    r'auth|oauth|login|cookies?|private[_-]?keys?|id_rsa|id_ecdsa|id_dsa|id_ed25519|keyring|keystore|env)(?:$|[_. -])', re.I)
SENSITIVE = re.compile(
    r'-----BEGIN [^-\n]*PRIVATE KEY-----|(?:password|passwd|secret|api[_-]?key|'
    r'private[_-]?key|client[_-]?secret|access[_-]?token|refresh[_-]?token|authorization|token)["\x27 ]*[:=]\s*\S|'
    r'bearer\s+\S+|(?:sk-|gh[pousr]_|github_pat_)[a-zA-Z0-9_-]{12,}|'
    r'://[^/\s:]+:[^/\s]+@', re.I)
DOCUMENTS = {'.md','.markdown','.txt'}
SYSTEM = ('etc','usr','boot','run','var','root','opt','bin','sbin','lib','lib64')
CONFIG = {'.conf','.cfg','.ini','.toml','.json','.yaml','.yml','.lua',''}
RESTRICTED = set(('.ssh .gnupg .aws .azure .kube .docker .git .pki .mozilla .password-store '
                  'gh glab gcloud chromium google-chrome BraveSoftware firefox keyrings '
                  'ssh gnupg pass keepassxc kwalletd 1password bitwarden rclone FileZilla '
                  'shadow gshadow netrc sudoers autostart systemd .local-credentials .netrc .npmrc .bashrc .zshrc .profile '
                  'bashrc zshrc fish .kde .mozilla .subversion .secrets .vault .passwords .terraform.d .azure .oci').lower().split())
SHELL = {'.sh','.bash','.zsh','.fish','.ps1'}
FORMATS = 'Markdown, txt or configuration (conf/cfg/ini/toml/json/yaml/yml/lua/extensionless). Config changes require interactive approval.'
SCHEMAS = {
    'list_directory': ('List immediate directory entries.', {}),
    'read_file': ('Read UTF-8 text. Continue with next_offset in characters.', {'offset': 'integer'}),
    'search_files': ('Recursively search filenames and optionally text for a literal query.',
                     {'query': 'string', 'contents': 'boolean'}),
    'write_file': ('Create a new file only. '+FORMATS, {'text': 'string'}),
    'edit_file': ('Replace one unique exact old string with new. '+FORMATS,
                  {'old': 'string', 'new': 'string'}),
}


def _path(raw):
    if (not isinstance(raw, str) or not raw.startswith('/') or raw.startswith('//')
            or len(raw)>4096 or not raw.isprintable() or '..' in raw.split('/')):
        raise ValueError('Expected absolute path without traversal')
    path = Path(raw)
    if (path != Path('/') and len(path.parts)<2) or (len(path.parts)>1 and path.parts[1] in ('dev','proc','sys')):
        raise ValueError('System path unavailable')
    return path


@contextmanager
def _directory(path, create=False):
    fd = os.open('/', DIR_FLAGS)
    try:
        for part in path.parts[1:]:
            if create:
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _regular(info):
    return stat.S_ISREG(info.st_mode) and info.st_nlink==1


def _load(parent, name, limit):
    info = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if not _regular(info):
        raise ValueError('Expected regular file without links')
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, 'rb') as f:
        opened = os.fstat(fd)
        if not _regular(opened) or not os.path.samestat(info,opened):
            raise ValueError('File changed during access')
        if opened.st_size>limit:
            raise ValueError('File exceeds the read limit')
        raw = f.read(limit+1)
    if len(raw)>limit or b'\x00' in raw:
        raise ValueError('Oversized or binary file')
    if opened.st_mode & 0o111:
        raise ValueError('Executable file protected')
    text = raw.decode('utf-8')
    if text.lstrip('\ufeff').startswith('#!') or re.search(r'[\x00-\x08\x0b\x0e-\x1f]', text):
        raise ValueError('Script or binary file protected')
    return text, opened


def _save(parent, name, data, original=None):
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_EXCL, 0o600, dir_fd=parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            if original:
                if original.st_uid != os.geteuid() or original.st_mode & 0o7000:
                    raise ValueError('Protected owner or special file mode')
                if os.fstat(fd).st_gid != original.st_gid:
                    os.fchown(fd, -1, original.st_gid)
                os.fchmod(fd, stat.S_IMODE(original.st_mode))
            os.fsync(f.fileno())
    except Exception:
        os.unlink(name, dir_fd=parent)
        raise


def _readable(path):
    suffix = path.suffix.lower()
    return suffix not in SHELL and (suffix in CONFIG or suffix[1:] in TYPES)


def _clean(text):
    if SENSITIVE.search(text):
        raise ValueError('Potential credential in file')
    return text


class Workspace:
    def __init__(self, roots, protected=(), backup_dir=None, denied=(), approve=None):
        self.approve = approve
        self.roots = {}
        self.protected = {_path(str(p)) for p in protected}
        self.denied = tuple(_path(str(p)) for p in denied)
        self.backup = _path(str(backup_dir)) if backup_dir else None
        for root in roots:
            path = _path(root['path'])
            if path in self.roots or type(root['write']) is not bool:
                raise ValueError('Invalid or duplicate root configuration')
            self.roots[path] = root['write']

    def _authorize(self, path, write=False):
        root = next((p for p in (path,*path.parents) if p in self.roots), None)
        if root is None or (write and (not self.roots[root] or path==root)):
            raise ValueError('Outside authorized '+('writable ' if write else '')+'roots')
        if any(path.is_relative_to(p) for p in self.denied):
            raise ValueError('Restricted path')
        if self.backup and path.is_relative_to(self.backup):
            raise ValueError('Backup area unavailable')
        if (any(part.startswith('.') for part in path.relative_to(root).parts)
                or any(NAME_DENY.search(part) or part.lower() in RESTRICTED or not part.isprintable()
                       for part in path.parts[1:])
                or path.parts[1:2] in (('dev',), ('sys',), ('proc',))):
            raise ValueError('Hidden or sensitive path')
        if write and (len(root.parts)==1 or path.parts[1] in SYSTEM
                      or any(path.is_relative_to(p) for p in self.protected)
                      or path.name.lower()=='agents.md' or re.fullmatch(r'about-.+\.md',path.name,re.I)
                      or path.suffix.lower() not in DOCUMENTS | CONFIG):
            raise ValueError('Protected target or unsupported type. '+FORMATS)

    def tools(self):
        visible = {}
        for path, write in self.roots.items():
            try:
                self._authorize(path)
            except ValueError:
                continue
            visible[path] = write and len(path.parts)>1 and path.parts[1] not in SYSTEM and not any(
                path.is_relative_to(p) for p in self.protected)
        if not visible:
            return []
        roots = json.dumps({str(p):'read/write' if w else 'read' for p,w in visible.items()})
        result = []
        for name,(desc,fields) in SCHEMAS.items():
            if name in ('write_file','edit_file') and not any(visible.values()):
                continue
            if name=='edit_file' and not self.backup:
                continue
            props = {'path':dict(type='string',description='Absolute local path')}
            props.update({k:dict(type=v) for k,v in fields.items()})
            required = [k for k in props if k not in ('contents','offset')]
            if name=='list_directory':
                desc += ' Nearest listed grant wins. Hidden children, secrets, shell scripts, executables, links and restricted areas excluded. New .conf and extensionless access needs a dedicated root. Available roots: '+roots
            params = dict(type='object',properties=props,required=required,additionalProperties=False)
            result.append(dict(type='function',function=dict(name=name,description=desc,parameters=params)))
        return result

    def _readable(self, path):
        # The legacy global read grant must not silently expose extensionless
        # files across the system. Require a dedicated directory for new types.
        if (path.suffix.lower() in ('','.conf') and path.name.lower() not in ('readme','license','changelog')
                and not any(p != Path('/') and path.is_relative_to(p) for p in self.roots)):
            return False
        return _readable(path)

    def read(self, path, limit=65536):
        path = _path(str(path))
        self._authorize(path)
        if not self._readable(path):
            raise ValueError('Unsupported file type or missing dedicated folder grant for .conf/extensionless file')
        with _directory(path.parent) as parent:
            text,_ = _load(parent,path.name,min(limit,MAX_READ))
        return _clean(text)

    def _change(self,path,args):
        self._authorize(path,True)
        edit = 'old' in args
        with _directory(path.parent) as parent:
            if edit:
                if not self.backup:
                    raise ValueError('A recovery directory is required to edit')
                original,info = _load(parent,path.name,MAX_EDIT)
                _clean(original)
                if info.st_mode & 0o111 or not args['old'] or original.count(args['old'])!=1:
                    raise ValueError('Need a non-executable file with one unique match')
                text = original.replace(args['old'],args['new'],1)
            else:
                text = args['text']
            data = _clean(text).encode('utf-8')
            if (len(data)>MAX_EDIT or re.search(rb'[\x00-\x08\x0b\x0e-\x1f]', data)
                    or text.lstrip('\ufeff').startswith('#!')):
                raise ValueError('Invalid or oversized text document')
            if (path.suffix.lower() in CONFIG
                    or any(part.startswith('.') for part in path.parts[1:])
                    or path.is_relative_to(Path(os.environ.get('XDG_CONFIG_HOME') or Path.home()/'.config'))):
                action = 'Edit file' if edit else 'Create file'
                preview = json.dumps(dict(path=str(path), **{k:v for k,v in args.items() if k!='path'}),
                                     indent=2, ensure_ascii=True)
                if not self.approve or not self.approve(action,preview):
                    raise ValueError('Exact file change requires user approval. Do not retry.')
            with _directory(path.parent) as current_parent:
                if not os.path.samestat(os.fstat(parent),os.fstat(current_parent)):
                    raise ValueError('Parent folder changed, read again')
            token = secrets.token_hex(16)
            temp = '.llmui-'+token
            _save(parent,temp,data,info if edit else None)
            try:
                if edit:
                    with _directory(self.backup,create=True) as backups:
                        record = json.dumps(dict(path=str(path),text=original)).encode()
                        _save(backups,token+'.json',record)
                        os.fsync(backups)
                    current = os.stat(path.name,dir_fd=parent,follow_symlinks=False)
                    if (not os.path.samestat(current,info) or current.st_ctime_ns!=info.st_ctime_ns
                            or current.st_size!=info.st_size or current.st_mtime_ns!=info.st_mtime_ns):
                        raise ValueError('File changed, read again')
                    os.replace(temp,path.name,src_dir_fd=parent,dst_dir_fd=parent)
                else:
                    os.link(temp,path.name,src_dir_fd=parent,dst_dir_fd=parent,follow_symlinks=False)
            finally:
                try:
                    os.unlink(temp,dir_fd=parent)
                except FileNotFoundError:
                    pass
            os.fsync(parent)
        return dict(path=str(path),bytes=len(data),revision=token if edit else None)

    def _entries(self,path,query=None,contents=True):
        queue = [path]
        results = []
        scanned = skipped = size = 0
        remaining = PAGE
        while queue:
            directory = queue.pop()
            try:
                with _directory(directory) as fd, os.scandir(fd) as entries:
                    for entry in entries:
                        scanned += 1
                        if scanned>MAX_ENTRIES or len(results)>=80:
                            return dict(entries=results,limited=True,skipped=skipped)
                        child = directory/entry.name
                        try:
                            self._authorize(child)
                            info = entry.stat(follow_symlinks=False)
                            folder = stat.S_ISDIR(info.st_mode)
                            if not folder and not (_regular(info) and not info.st_mode & 0o111 and self._readable(child)):
                                continue
                            row = dict(path=str(child),directory=folder)
                            if query is not None:
                                if folder:
                                    queue.append(child)
                                match = query in entry.name.casefold()
                                if contents and not folder and info.st_size<=min(MAX_READ,MAX_SCAN-size):
                                    size += info.st_size
                                    text,_ = _load(fd,entry.name,MAX_READ)
                                    for i,line in enumerate(_clean(text).splitlines(),1):
                                        pos = line.casefold().find(query)
                                        if pos>=0 and not SENSITIVE.search(line):
                                            row.update(line=i,snippet=line[max(0,pos-100):pos+220])
                                            match = True
                                            break
                                elif contents and not folder:
                                    skipped += 1
                                if not match:
                                    continue
                            remaining -= len(json.dumps(row))
                            if remaining<0:
                                return dict(entries=results,limited=True,skipped=skipped)
                            results.append(row)
                        except (ValueError,OSError):
                            skipped += 1
            except OSError:
                if directory==path:
                    raise
                skipped += 1
        return dict(entries=results,limited=False,skipped=skipped)

    def execute(self,name,arguments):
        schema = next((t['function']['parameters'] for t in self.tools()
                       if t['function']['name']==name),None)
        if (not schema or not isinstance(arguments,dict)
                or set(arguments)-schema['properties'].keys()
                or not set(schema['required'])<=arguments.keys()):
            raise ValueError('Unknown tool or invalid arguments')
        for k,v in arguments.items():
            expected = {'integer':int,'boolean':bool,'string':str}[schema['properties'][k]['type']]
            if type(v) is not expected or (type(v) is str and len(v)>MAX_EDIT):
                raise ValueError('Invalid tool parameter')
        path = _path(arguments['path'])
        self._authorize(path)
        if name=='list_directory':
            return self._entries(path)
        if name=='search_files':
            query = arguments['query'].strip()
            if not 1<=len(query)<=200:
                raise ValueError('Use a literal query, 1–200 characters')
            return self._entries(path,query.casefold(),arguments.get('contents',True))
        if name=='read_file':
            start = arguments.get('offset',0)
            text = self.read(path,MAX_READ)
            if not 0<=start<=len(text):
                raise ValueError('Offset out of range')
            end = start+PAGE
            return dict(text=text[start:end],next_offset=end if end<len(text) else None)
        return self._change(path,arguments)
