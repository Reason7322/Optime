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


CHOICES = dict(mapping=('--load-mode', ('','mmap','none','auto')),
               lazy=('--lazy-mode', ('','on','off','auto')),
               flash=('-fa', ('','on','off','auto')),
               thinking=('--reasoning', ('','on','off','auto')),
               cache_k=('--cache-type-k', CACHE), cache_v=('--cache-type-v', CACHE))
LIMITS = dict(context=(512,1048576),port=(1024,65535),threads=(1,128),moe=(0,256),
              gpu=(0,999),batch=(1,1048576),micro=(1,1048576))
NUMBER = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?')


def context_preferences(values):
    warnings=values.get('warnings','')
    if not re.fullmatch(r'[0-9]{1,3}(?: *, *[0-9]{1,3}){2}', warnings):
        raise ValueError('Enter three warning percentages, e.g. 75,90,95')
    low,mid,high=map(int,warnings.split(','))
    if not 1<=low<mid<high<=100:
        raise ValueError('Warnings must increase from 1 to 100%')
    capacity=values.get('capacity','')
    if capacity and (not re.fullmatch('[0-9]+',capacity) or not 1<=int(capacity)<=10000000):
        raise ValueError('Fallback capacity must be 1–10000000 or blank')


def generation(values):
    result = {}
    for key, (cast, low, high, _, _) in SAMPLING.items():
        value = values.get(key, '')
        if value == '':
            continue
        try:
            if not NUMBER.fullmatch(str(value)):
                raise ValueError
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


def launch_errors(cfg):
    """Report all draft problems without changing even one input."""
    errors={}
    for key,(low,high) in LIMITS.items():
        value=cfg.get(key)
        if type(value) not in (int,float) or not low<=value<=high or int(value)!=value:
            errors[key]=f"{key.replace('_',' ')} must be a whole number from {low} to {high}"
    for key,(_,choices) in CHOICES.items():
        if cfg[key] not in choices:
            errors[key]=f"Unsupported {key.replace('_',' ')} · {cfg[key]}"
    if cfg['lazy']=='on' and cfg['mapping']=='none':
        errors['lazy']='Lazy loading requires memory mapping'
    if cfg['flash']=='off' and 'q' in cfg['cache_v']:
        errors['flash']='Quantized V cache requires Flash Attention'
    if not {'batch','micro'} & errors.keys() and cfg['micro']>cfg['batch']:
        errors['micro']='Micro-batch cannot exceed batch size'
    if cfg['batch_threads']!='':
        if not re.fullmatch('[0-9]{1,3}',str(cfg['batch_threads'])) or not 1<=int(cfg['batch_threads'])<=128:
            errors['batch_threads']='Batch threads must be 1–128 or blank'
    try:
        list(custom(cfg['extra']))
    except ValueError as exc:
        errors['extra']=str(exc)
    return errors


def validate(cfg):
    errors=launch_errors(cfg)
    if errors:
        raise ValueError(next(iter(errors.values())))
    generation(cfg['sampling'])
    generation(cfg.get('generation',{}))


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


def options_for(executable):
    path = Path(executable)
    if not path.is_absolute() or not path.is_file() or not os.access(path,os.X_OK):
        raise ValueError(f'Choose an executable llama-server file. Missing or invalid: {path}')
    stat = path.stat()
    return parse_help(help_text(str(path),(stat.st_ino,stat.st_mtime_ns,stat.st_size)))


@lru_cache(maxsize=8)
def parse_help(help_output):
    options = {}
    for block in re.split(r'\n(?=-[a-zA-Z-])',help_output):
        aliases = re.match(r'^(-[\w-]+(?:,\s*-[\w-]+)*)',block)
        if aliases:
            for flag in re.split(r',\s*',aliases[1]):
                options[flag] = block
    return options


def selectable(options):
    result={}
    for key,(flag,allowed) in CHOICES.items():
        block=options.get(flag,'')
        if key in ('mapping','lazy'):
            tokens=re.findall(r'^\s*- ([\w+]+):',block,re.M)
        elif key in ('flash','thinking'):
            group=re.search(r'\[([a-z|]+)\]',block)
            tokens=group[1].split('|') if group else []
        else:
            tokens=re.findall(r'\b\w+\b',block.split('(default')[0])
        if not tokens:
            tokens=re.findall(r'\b\w+\b',block)
        result[key]=[v for v in allowed if not v or v in tokens]
    return result


def check(args, options=None):
    if options is None:
        options=options_for(args[0])
    choices=selectable(options)
    for i,flag in enumerate(args[1:],1):
        if not flag.startswith('-') or NUMBER.fullmatch(flag):
            continue
        if flag not in options:
            raise ValueError(f'Backend does not advertise {flag}. Clear that option or choose another server.')
        for key,(managed,_) in CHOICES.items():
            if flag==managed and args[i+1] not in choices[key]:
                raise ValueError(f'Backend does not advertise {flag} {args[i+1]}')
    return args
