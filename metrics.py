"""Accounting for one submitted chat completion, independent of stored transcript length."""
import math
import time
from urllib.parse import urlsplit
import client


def number(value):
    return value if type(value) in (float,int) and math.isfinite(value) and value>=0 else 0


def estimate(messages):
    return 3+sum(4+math.ceil(len(m['content'].encode())/3) for m in messages)


def preflight(url,payload,cfg,cancel):
    # /props reports the configured slot size, not the GGUF's training maximum.
    capacity=0
    source='unknown'
    exact=False
    count=estimate(payload['messages'])
    root=urlsplit(url)
    if root.path.rstrip('/')=='/v1':
        try:
            props=client.request_json(f'{root.scheme}://{root.netloc}','/props',stop=cancel)
            defaults=props.get('default_generation_settings') or {}
            capacity=int(number(defaults.get('n_ctx') or props.get('n_ctx')))
            if capacity:
                source='server'
        except (ValueError,OSError,AttributeError):
            pass
        if not cancel.is_set():
            try:
                data=client.request_json(url,'/chat/completions/input_tokens',
                                         dict(payload,stream=False),cancel)
                tokens=data.get('input_tokens')
                if type(tokens) is int and tokens>0:
                    count,exact=tokens,True
            except (ValueError,OSError):
                pass
    if not capacity and cfg.get('capacity'):
        capacity=int(cfg['capacity'])
        source='manual'
    return dict(capacity=capacity,source=source,input=count,exact=exact,
                reserve=payload.get('max_tokens',0),warnings=cfg['warnings'])


def display(stats):
    if not stats:
        return dict(label="Context · send to measure",details="No measured request yet.",warning=0)
    cap=stats.get('capacity',0)
    used=stats.get('input',0)+stats.get('output',0)
    reserve=max(0,stats.get('reserve',0)-stats.get('output',0)) if not stats.get('done') else 0
    total=used+reserve
    pct=100*total/cap if cap else 0
    level=sum(pct>=int(t) for t in stats.get('warnings','75,90,95').split(','))
    approx='' if stats.get('exact') else '≈'
    left=max(0,cap-total)
    label=f"{approx}{total:,} / {cap:,} · {pct:.1f}% · {left:,} left" if cap else f"{approx}{total:,} tokens · capacity unknown"
    if stats.get('done') and 'output' not in stats:
        label=f"Input {approx}{used:,} · output unknown"
    details=(f"Submitted request · {stats.get('source','unknown')} capacity\n"
             f"Input {approx}{stats.get('input',0):,} tokens · output {stats.get('output','unknown')}\n"
             f"Unused output reservation {reserve:,} · {label}\n"
             "Input includes the effective prompt, selected memories, history, references and template. "
             "≈ uses a UTF-8 size estimate when the server cannot count. No draft is included.")
    if stats.get('documentPass'):
        details+="\nThis count covers the current document pass. Each pass has its own context budget."
    return dict(label=label,details=details,warning=level)


class Meter:
    def __init__(self,stats):
        self.stats=stats
        self.start=time.monotonic()
        self.tick=0

    def observe(self,chunk):
        usage=chunk.get('usage') or {}
        timing=chunk.get('timings') or {}
        s=self.stats
        if number(usage.get('prompt_tokens')):
            s.update(input=int(usage['prompt_tokens']),exact=True)
        n=number(usage.get('completion_tokens')) or number(timing.get('predicted_n'))
        if n:
            s['output']=int(n)
        for key,prefix in [('prompt','prompt'),('predicted','generation')]:
            for field,suffix in [('ms','Ms'),('per_second','Rate'),('n','Count')]:
                val=number(timing.get(key+'_'+field))
                if val:
                    s[prefix+suffix]=val
        if 'generationMs' in s and 'output' in s and not timing.get('predicted_per_second'):
            s['generationRate']=1000*s['output']/s['generationMs']

    def finish(self):
        s=self.stats
        s['done']=True
        s['elapsedMs']=(time.monotonic()-self.start)*1000
        if s.get('output') and not s.get('generationRate') and s['elapsedMs']:
            s['wallRate']=s['output']*1000/s['elapsedMs']
        return s
