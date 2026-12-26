"""Explicit one-child llama.cpp lifecycle. Never signal a discovered process."""
import errno
import fcntl
import os
import re
import socket
import subprocess
import threading
import time
from pathlib import Path
import client
import inference

def find_server():
    """Only search absolute PATH entries. Never auto-probe the working directory."""
    configured = os.environ.get('OPTIME_LLAMA_SERVER')
    if configured:
        return configured
    for directory in os.get_exec_path():
        if os.path.isabs(directory):
            candidate = Path(directory) / 'llama-server'
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)
    return ''


SERVER = find_server()
SWIFT = 'ukisai_Swift-Qwen4-35B-A3B-Q4_K_M.gguf'
ORIGINAL = 'Qwen4-35B-A3B-Q4_K_M.gguf'


def executable(selected=''):
    path = selected or SERVER
    if not path or not os.path.isabs(path):
        raise ValueError('Choose an absolute llama-server executable in Advanced or add it to PATH.')
    return str(path)


QUANT=re.compile(r'[-_.](?:Q\d+(?:K[_-]?[SM])?|IQ\d+[A-Z0-9_]*)$',re.I)


def display(model):
    """Friendly chat-UI name. The real backend id stays internal to requests."""
    if not model:
        return 'No model selected'
    known={SWIFT:'Qwen 4 Swift',ORIGINAL:'Qwen4 35B'}
    if '/' in model and Path(model).name in known:
        return known[Path(model).name]
    base=Path(model).name if '/' in model else model
    if base.lower().endswith('.gguf'):
        base=base[:-5]
    base=QUANT.sub('',base).strip('-_. ')
    low=base.lower()
    if 'qwen4' in low:
        return 'Qwen4 35B' if '35b' in low else 'Qwen4'
    if '/' in model:
        # A raw weight path reached the UI. Never show it; ask for a friendlier id.
        return 'Local model'
    return base or 'Local model'


def profile(path):
    swift=Path(path).name==SWIFT
    original=Path(path).name==ORIGINAL
    return dict(path=str(path),port=8082 if swift else 8081 if original else 8080,
                context=393216 if swift else 225280 if original else 8192,
                moe=23 if swift else 25 if original else 0,threads=6,gpu=99,reasoning=swift or original)


def validate(cfg):
    cfg=inference.expanded(cfg)
    p=Path(cfg['path'])
    if not p.is_absolute() or p.suffix.lower()!='.gguf' or p.is_symlink() or not p.is_file():
        raise ValueError("Choose an existing GGUF file")
    inference.validate(cfg)
    for k in inference.LIMITS:
        cfg[k]=int(cfg[k])  # Qt may send integral doubles.
    return cfg


def discover(path):
    p=Path(path)
    if not p.is_absolute() or p.is_symlink():
        raise ValueError("Choose a local file or directory")
    found=[profile(x) for x in (sorted(p.glob('*.gguf')) if p.is_dir() else [p])
           if x.is_file() and not x.is_symlink() and x.suffix.lower()=='.gguf']
    if not found:
        raise ValueError("No GGUF files found")
    return found


def command(cfg):
    cfg=validate(cfg)
    threads=str(cfg['threads'])
    args=[executable(cfg['executable']),'-m',cfg['path']]
    for key,flag in [('mapping','--load-mode'),('lazy','--lazy-mode'),('gpu','-ngl'),
                     ('context','-c'),('flash','-fa'),('batch','-b'),('micro','-ub')]:
        if cfg[key]!='':
            args.extend([flag,str(cfg[key])])
    args+=['-np','1','-t',threads,'-tb',str(cfg['batch_threads'] or threads),
           '--jinja','--host','127.0.0.1','--port',str(cfg['port'])]
    if cfg['moe']:
        args+=['--n-cpu-moe',str(cfg['moe'])]
    if cfg['embedding']:
        args+=['-ot','per_layer_token_embd=CPU']
    for key,flag in [('cache_k','--cache-type-k'),('cache_v','--cache-type-v'),('thinking','--reasoning')]:
        if cfg[key]:
            args.extend([flag,cfg[key]])
    for key,(_,_,_,flag,_) in inference.SAMPLING.items():
        value=cfg['sampling'].get(key,'')
        if flag and value!='':
            args.extend([flag,str(value)])
    return args+list(inference.custom(cfg['extra']))


def other_server():
    """Return a live candidate PID for the resource guard, not API readiness."""
    for status in Path('/proc').glob('[0-9]*/status'):
        try:
            # One snapshot avoids pairing an old comm with a reused PID's state.
            with status.open('rb') as stream:
                if stream.readline().rstrip()!=b'Name:\tllama-server':
                    continue
                for line in stream:
                    if line.startswith(b'State:'):
                        state=line.split()[1:2]
                        if state and state[0] not in (b'Z',b'X',b'x'):
                            return int(status.parent.name)
                        break
        except OSError:
            # The process may have disappeared while enumerating /proc.
            continue
    return False


def free_memory(cfg):
    ram=int(next(x.split()[1] for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:')))*1024
    gpu=0
    if cfg['gpu']:
        for total in Path('/sys/class/drm').glob('card*/device/mem_info_vram_total'):
            gpu=max(gpu,int(total.read_text())-int(total.with_name('mem_info_vram_used').read_text()))
    return ram,gpu


def available(cfg):
    ram,gpu=free_memory(cfg)
    if ram+gpu<Path(cfg['path']).stat().st_size+2*1024**3:
        raise ValueError("Insufficient available RAM + VRAM for weights and headroom")


class Manager:
    def __init__(self,folder):
        self.folder=folder
        self.child=None
        self.lock=None
        self.guard=threading.Lock()
        self.stop=threading.Event()
        self.endpoint=''
        self.last_args=[]

    def owned(self):
        return self.child is not None and self.child.poll() is None

    def start(self,cfg):
        with self.guard:
            if self.owned():
                raise ValueError("Unload the owned model first")
            if self.lock:
                self.lock.close()
                self.lock=None
            args=command(cfg)
            lock=open(args[0],'rb')
            try:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                pid=other_server()
                if pid:
                    raise ValueError(f"Another llama-server process exists (PID {pid}). "
                                     "Load blocked to avoid duplicate models. API readiness unknown.")
                with socket.socket() as test:
                    test.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
                    try:
                        test.bind(('127.0.0.1',int(cfg['port'])))
                        test.listen(1)
                    except OSError as exc:
                        if exc.errno!=errno.EADDRINUSE:
                            raise
                        raise ValueError(f"Loopback port {cfg['port']} is in use. "
                                         "Choose another port or verify the endpoint with Connect.") from exc
                available(cfg)
                inference.check(args)
                # Do not let the AppImage's bundled libraries override the Vulkan build.
                env=inference.environment()
                if self.stop.is_set():
                    raise ValueError("Loading cancelled")
                logfd=os.open(self.folder/'llama.log',os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
                with os.fdopen(logfd,'wb') as log:
                    self.child=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=log,
                        stderr=subprocess.STDOUT,env=env,start_new_session=True)
                self.last_args=args
                self.lock=lock
                self.endpoint=f"http://127.0.0.1:{int(cfg['port'])}/v1"
            except Exception:
                lock.close()
                raise

    def unload(self):
        self.stop.set()
        with self.guard:
            if self.owned():
                self.child.terminate()
                self.child.wait(timeout=12)
            if self.lock:
                self.lock.close()
                self.lock=None
            self.child=None
            self.endpoint=''

    def ready(self):
        deadline=time.monotonic()+300
        while not self.stop.wait(.5):
            if not self.owned():
                raise ValueError(f"Server exited. See {self.folder}/llama.log")
            try:
                data=client.request_json(self.endpoint[:-3],'/health')
                if data.get('status')=='ok':
                    names=client.models(self.endpoint)
                    if names and self.owned():
                        return self.endpoint,names[0]
            except (OSError,ValueError):
                continue
            if time.monotonic()>deadline:
                raise TimeoutError("Loading timed out")
        raise ValueError("Loading cancelled")
