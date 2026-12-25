"""Profile defaults, request overrides and llama-server capability checks."""
import os
import re
import shlex
import subprocess
from functools import lru_cache
from pathlib import Path

SAMPLING = {
    'temperature': (float, 0, 2, '--temp', '1.0'),
    'top_p': (float, 0, 1, '--top-p', '0.95'),
    'top_k': (int, 0, 1000000, '--top-k', '20'),
    'min_p': (float, 0, 1, '--min-p', '0.0'),
    'presence_penalty': (float, -2, 2, '--presence-penalty', '0.0'),
    'repeat_penalty': (float, 0, 100, '--repeat-penalty', '1.0'),
    'max_tokens': (int, 1, 10000000, None, ''),
}
CACHE = ('', 'f32','f16','bf16','f8_e4m3','q8_0','q4_0','q4_1','iq4_nl','q5_0','q5_1')


def generation(values):
    result = {}
    for key, (cast, low, high, _, _) in SAMPLING.items():
        value = values.get(key, '')
        if value == '':
            continue
        try:
            number = cast(str(value))
            if not low <= number <= high:
                raise ValueError
        except ValueError:
            raise ValueError(f"{key.replace('_',' ')} must be {low}–{high}" +
                             (" (integer)" if cast is int else "")) from None
        result[key] = number
    return result


def defaults(qwen):
    cache = 'q4_0' if qwen else ''
    return dict(mapping='mmap', lazy='on', flash='on', batch=512, micro=256,
                batch_threads='', cache_k=cache, cache_v=cache, embedding=qwen,
                thinking='on' if qwen else '', executable='', extra='',
                sampling={k: v[4] if qwen else '' for k,v in SAMPLING.items() if v[3]})


def expanded(cfg):
    return defaults(cfg.get('reasoning', False)) | cfg


def custom(text):
    # Do not let a preset replace ownership, network binding, files or model flags.
    words = iter(shlex.split(text))
    seen = set()
    for flag in words:
        if flag in seen:
            raise ValueError(f'Duplicate argument {flag}')
        seen.add(flag)
        if flag not in ('--poll','--threads-http','--metrics','--offline','--verbose','--no-cache-prompt'):
            raise ValueError(f'Unsupported or managed argument {flag}. Use the dedicated fields.')
        yield flag
        if flag in ('--poll','--threads-http'):
            lo,hi = (0,100) if flag=='--poll' else (1,128)
            value = next(words,'')
            if not re.fullmatch('[0-9]{1,3}',value) or not lo<=int(value)<=hi:
                raise ValueError(f'{flag} requires {lo}–{hi}')
            yield value


def validate(cfg):
    for key,choices in dict(mapping=('','mmap','none','auto'), lazy=('','on','off','auto'),
                            flash=('','on','off','auto'), thinking=('','on','off','auto'),
                            cache_k=CACHE,cache_v=CACHE).items():
        if cfg[key] not in choices:
            raise ValueError(f"Invalid {key}. Choose from {', '.join(choices[1:])} or leave blank")
    if cfg['lazy']=='on' and cfg['mapping']=='none':
        raise ValueError('Lazy loading requires memory mapping')
    if cfg['flash']=='off' and 'q' in cfg['cache_v']:
        raise ValueError('Quantized V cache requires Flash Attention')
    if cfg['micro']>cfg['batch']:
        raise ValueError('Micro-batch cannot exceed batch size')
    if cfg['batch_threads']!='':
        if not re.fullmatch('[0-9]{1,3}',str(cfg['batch_threads'])) or not 1<=int(cfg['batch_threads'])<=128:
            raise ValueError('Batch threads must be 1–128 or blank')
    generation(cfg['sampling'])
    generation(cfg.get('generation',{}))
    list(custom(cfg['extra']))


def environment():
    return {k:v for k,v in os.environ.items() if not k.startswith(('LD_','LLAMA_ARG_','PYTHON','QT_','QML'))}


@lru_cache(maxsize=8)
def help_text(path, identity):
    try:
        proc = subprocess.run([path,'--help'], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, env=environment(), timeout=4)
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise ValueError(f'Cannot inspect llama-server: {exc}') from exc
    if proc.returncode:
        raise ValueError('llama-server --help failed. Check executable and dependencies.')
    return proc.stdout.decode(errors='replace')


def check(args):
    path = Path(args[0])
    if not path.is_absolute() or not path.is_file() or not os.access(path,os.X_OK):
        raise ValueError(f'Choose an executable llama-server file. Missing or invalid: {path}')
    stat = path.stat()
    help_output = help_text(str(path),(stat.st_ino,stat.st_mtime_ns,stat.st_size))
    options = {}
    for block in re.split(r'\n(?=-[a-zA-Z-])',help_output):
        aliases = re.match(r'^(-[\w-]+(?:,\s*-[\w-]+)*)',block)
        if aliases:
            for flag in re.split(r',\s*',aliases[1]):
                options[flag] = block
    for i,flag in enumerate(args[1:],1):
        if not flag.startswith('-') or re.match(r'^-\d',flag):
            continue
        if flag not in options:
            raise ValueError(f'Backend does not advertise {flag}. Clear that option or choose another server.')
        block = options[flag]
        if flag in ('--cache-type-k','--cache-type-v','--load-mode','--lazy-mode','-fa','--reasoning'):
            if not re.search(r'\b'+re.escape(args[i+1])+r'\b',block):
                raise ValueError(f'Backend does not advertise {flag} {args[i+1]}')
    return args
