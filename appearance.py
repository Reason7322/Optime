"""Small JSON token palette and passive rich text rendering.

Typography: IBM Plex Sans carries conversation text and controls; IBM Plex
Mono carries code. Both families ship under fonts/ with their OFL licenses.
The palette is warm-neutral, in the understated spirit of early Claude.
"""
import html
import json
import re
from PySide6.QtGui import QTextDocument, QFont, QFontDatabase, QFontInfo

DARK = dict(bg='#1a1918', sidebar='#171615', surface='#2e2d2b', menu='#242322',
            dialog='#232220', text='#f2f0ec', muted='#a9a49c', border='#403d39',
            hover='#0df2f0ec', selected='#35332f', active='#474440', disabled='#79756e',
            bubble='#302e2b', code='#131211', accent='#e0906d', onAccent='#221108',
            danger='#ff9d8a', keyword='#d4a8f0', string='#9fd6b4', number='#f0b98a',
            font='IBM Plex Sans', mono='IBM Plex Mono', size=15, radius=10, padding=12, gap=6, line=1)
LIGHT = DARK | dict(bg='#faf9f6',sidebar='#f4f2ee',surface='#eeece7',menu='#fbfaf8',
                    dialog='#fbfaf8',text='#211f1c',muted='#6d675e',border='#ddd8d0',
                    hover='#0b211f1c',selected='#e2ded6',active='#d6d1c7',disabled='#8e887e',
                    bubble='#f1efe9',code='#f4f2ed',accent='#bc5b35',onAccent='#fff8f3',
                    danger='#a83a2e',keyword='#7a3fb8',string='#1c6b4a',number='#96491a')


TEXT_FAMILIES = ("IBM Plex Sans","Cantarell","DejaVu Sans","Noto Sans","monospace")
CODE_FAMILIES = ("IBM Plex Mono","JetBrains Mono","Fira Code","Fira Mono","DejaVu Sans Mono","monospace")


def _family(names):
    available=set(QFontDatabase.families())
    return next((name for name in names if name in available),'monospace')


def preferred_font():
    font=QFont(_family(TEXT_FAMILIES))
    font.setStyleHint(QFont.SansSerif)
    return font


def preferred_mono():
    font=QFont(_family(CODE_FAMILIES))
    font.setStyleHint(QFont.Monospace)
    return font


def themes(directory,glass=None):
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    font=_family(TEXT_FAMILIES)
    mono=_family(CODE_FAMILIES)
    result = {name:base | dict(font=font,mono=mono) for name,base in [('Dark',DARK),('Light',LIGHT)]}
    result['LiquidGlass']=result['Dark'] | (glass or {})
    if glass:
        result['LiquidGlass']['hover']='#0effffff'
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


INLINE_CODE = re.compile(r'`([^`\n]+)`')
STASHED = '\ue000{}\ue001'


def _polish(markup,t):
    """Qt emits flat zero-margin markdown HTML; restore readable rhythm and
    honest accent links. Table cells keep their own tight layout."""
    size = t['size']
    def heading(m):
        level = int(m.group(1))
        top = {1:0.7,2:0.6}.get(level,0.5)*size
        bottom = {1:0.3,2:0.25}.get(level,0.2)*size
        return f'<h{level} style=" margin-top:{round(top)}px; margin-bottom:{round(bottom)}px;'
    def quote(m):
        gap = round(0.2*size)
        return (f'<p style=" margin-top:{gap}px; margin-bottom:{gap}px; margin-left:40px;'
                f' margin-right:40px; color:{t["muted"]};')
    def paragraph(m):
        gap = round(0.45*size)
        return f'<p style=" margin-top:{gap}px; margin-bottom:{gap}px;'
    def item(m):
        gap = round(0.12*size)
        return f'<li style=" margin-top:{gap}px; margin-bottom:{gap}px;'
    def listblock(m):
        gap = round(0.15*size)
        return f'{m.group(1)} style="margin-top: {gap}px; margin-bottom: {gap}px;'
    def outside_tables(text):
        text = re.sub(r'<h([1-6]) style=" margin-top:0px; margin-bottom:0px;', heading, text)
        text = re.sub(r'<p style=" margin-top:0px; margin-bottom:0px; margin-left:40px; margin-right:40px;', quote, text)
        text = re.sub(r'<p style=" margin-top:0px; margin-bottom:0px;', paragraph, text)
        text = re.sub(r'<li style=" margin-top:0px; margin-bottom:0px;', item, text)
        return text
    parts = re.split(r'(<table.*?</table>)', markup, flags=re.S)
    markup = ''.join(part if i%2 else outside_tables(part) for i,part in enumerate(parts))
    markup = re.sub(r'(<ul|<ol) style="margin-top: 0px; margin-bottom: 0px;', listblock, markup)
    return markup.replace('color:#0000ff', f"color:{t['accent']}")


def blocks(text,t):
    result = []
    def add(lines,lang):
        raw = ''.join(lines)
        if lang is not None:
            result.append(dict(language=lang or 'code',raw=raw,markup=highlight(raw,t)))
        elif raw.strip():
            spans = []
            def stash(m):
                spans.append(m.group(1))
                return STASHED.format(len(spans)-1)
            doc = PassiveDocument()
            font = QFont(t['font'])
            font.setPixelSize(t['size'])
            doc.setDefaultFont(font)
            flags = QTextDocument.MarkdownFeature
            doc.setMarkdown(INLINE_CODE.sub(stash,raw), flags.MarkdownDialectGitHub | flags.MarkdownNoHTML)
            markup = re.sub(r'<img\b[^>]*>', '[image omitted]', doc.toHtml(), flags=re.I)
            markup = re.sub(r'</?a\b[^>]*>', '', markup, flags=re.I)
            markup = _polish(markup,t)
            chip = f" font-family:'{t['mono']}'; background-color:{t['code']};"
            markup = re.sub('\ue000(\\d+)\ue001',
                            lambda m: f'<span style="{chip}">{html.escape(spans[int(m.group(1))])}</span>',
                            markup)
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
