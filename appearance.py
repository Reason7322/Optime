"""Small JSON token palette and passive rich text rendering."""
import html
import json
import re
from PySide6.QtGui import QTextDocument, QFont, QFontDatabase, QFontInfo

DARK = dict(bg='#19191b', sidebar='#161618', surface='#303033', menu='#262628',
            dialog='#252527', text='#f3f3f4', muted='#b0b0b6', border='#414145',
            hover='#29292c', selected='#343438', active='#46464b', disabled='#787881',
            bubble='#303034', code='#101012', accent='#85b6ff', onAccent='#102140',
            danger='#ff9898', keyword='#c8a4ff', string='#94dabc', number='#ffbd85',
            font='monospace', mono='monospace', size=15, radius=10, padding=12, gap=6, line=1)
LIGHT = DARK | dict(bg='#ffffff',sidebar='#f7f7f8',surface='#f3f3f5',menu='#ffffff',
                    dialog='#ffffff',text='#19191b',muted='#595961',border='#dcdce1',
                    hover='#ececf0',selected='#e4e4eb',active='#d5d5df',disabled='#83838c',
                    bubble='#eeeeef',code='#f6f6f9',accent='#245fbd',onAccent='#ffffff',
                    danger='#ab2632',keyword='#703bb4',string='#116646',number='#943b0d')


FAMILIES = ("Fira Code","Fira Mono","Menlo","Consolas","DejaVu Sans Mono","monospace")


def preferred_font():
    available=set(QFontDatabase.families())
    names=[name for name in FAMILIES if name in available] or ['monospace']
    font=QFont(names)
    font.setStyleHint(QFont.Monospace)
    return font


def themes(directory,glass=None):
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    font=QFontInfo(preferred_font()).family()
    result = {name:base | dict(font=font,mono=font) for name,base in [('Dark',DARK),('Light',LIGHT)]}
    result['LiquidGlass']=result['Dark'] | (glass or {})
    errors = []
    for path in sorted(directory.glob('*.json')):
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size>65536 or path.stem in result:
                raise ValueError("Choose a distinct name and a regular file under 64 KiB")
            values = json.loads(path.read_text())
            base = {k:result[k] for k in ('Dark','Light')}[values.pop('base','Dark')]
            for k,v in values.items():
                if k not in base:
                    raise ValueError(f"Unknown key {k}")
                if isinstance(base[k],int):
                    lo,hi = {'line':(0,3),'radius':(0,22),'size':(12,24)}.get(k,(3,20))
                    if type(v) is not int or not lo<=v<=hi:
                        raise ValueError(f"{k} must be {lo}–{hi}")
                elif k in ('font','mono'):
                    if not isinstance(v,str) or not v.strip() or len(v)>100:
                        raise ValueError("Invalid font")
                elif not re.fullmatch('#[0-9a-fA-F]{6}',v):
                    raise ValueError(f"{k} needs #RRGGBB")
            result[path.stem] = base | values
        except Exception as exc:
            errors.append(f"{path.name}: {exc}")
    return result, errors


class PassiveDocument(QTextDocument):
    def loadResource(self, kind, url):
        return None


TOKEN = re.compile(r'''(?P<string>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|(?P<comment>\#.*|//.*)|(?P<number>\b\d+(?:\.\d+)?\b)|(?P<keyword>\b(?:and|as|async|await|break|case|catch|class|const|continue|def|delete|do|elif|else|enum|except|export|false|False|finally|fn|for|from|function|if|import|in|int|let|new|None|not|null|or|pass|print|public|raise|return|self|static|str|struct|switch|this|throw|true|True|try|var|void|while|with|yield)\b)''')


def highlight(body,t):
    parts = []
    pos = 0
    for m in TOKEN.finditer(body):
        color = t['muted' if m.lastgroup=='comment' else m.lastgroup]
        parts += [html.escape(body[pos:m.start()]),f'<span style="color:{color}">{html.escape(m[0])}</span>']
        pos = m.end()
    return '<pre style="white-space:pre-wrap">' + ''.join(parts) + html.escape(body[pos:]) + '</pre>'


def blocks(text,t):
    result = []
    def add(lines,lang):
        raw = ''.join(lines)
        if lang is not None:
            result.append(dict(language=lang or 'code',raw=raw,markup=highlight(raw,t)))
        elif raw.strip():
            doc = PassiveDocument()
            font = QFont(t['font'])
            font.setPixelSize(t['size'])
            doc.setDefaultFont(font)
            flags = QTextDocument.MarkdownFeature
            doc.setMarkdown(raw, flags.MarkdownDialectGitHub | flags.MarkdownNoHTML)
            markup = re.sub(r'<img\b[^>]*>', '[image omitted]', doc.toHtml(), flags=re.I)
            markup = re.sub(r'</?a\b[^>]*>', '', markup, flags=re.I)
            result.append(dict(language='',raw=raw,markup=markup))
    lines,lang = [],None
    for line in text.splitlines(True):
        if line.startswith('```') and (lang is None or line.strip()=='```'):
            add(lines,lang)
            lang = line[3:].strip() if lang is None else None
            lines = []
        else:
            lines.append(line)
    add(lines,lang)
    return result
