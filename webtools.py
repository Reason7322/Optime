"""Public research only. No proxy, cookie jar, ambient credentials or automatic redirects."""
import http.client
from html.parser import HTMLParser
import ipaddress
import json
import queue
import re
import socket
import ssl
import threading
import time
from urllib.parse import urlencode, urljoin, urlsplit, unquote

from workspace import SENSITIVE

MAX_BYTES = 2 << 20
PAGE = 6000
REDIRECTS = 4
TIMEOUT = 15
NAMES = ('web_search', 'web_fetch')
BLOCKED = tuple(map(ipaddress.ip_network, (
    '64:ff9b::/96', '64:ff9b:1::/48', '2002::/16', '2001::/23', 'fec0::/10',
    '::ffff:0:0/96', '::/96', '192.0.0.0/24', '168.63.129.16/32')))
LOOPBACK = ('127.0.0.1', '::1')
ENTRY = 'Enter an HTTPS SearXNG /search endpoint, or a local http://127.0.0.1[:port]/search one'


def public(address):
    ip = ipaddress.ip_address(address)
    if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback
            or ip.is_link_local or any(ip in net for net in BLOCKED)):
        raise ValueError('Restricted network destination. Use a public address.')


def private_input(value):
    decoded = unquote(value)
    return (SENSITIVE.search(decoded) or '/home/' in decoded or 'file://' in decoded.lower()
            or re.search(r'(?i)[?&](?:key|signature|access_token|auth|password|session|code)=', decoded))


def parse(url):
    if (not isinstance(url, str) or not 1 <= len(url) <= 2048 or not url.isascii()
            or not url.isprintable() or re.search(r'[ \\]', url) or private_input(url)):
        raise ValueError('Use a public, percent-encoded URL without secrets')
    p = urlsplit(url)
    host = p.hostname or ''
    if (p.scheme not in ('http', 'https') or p.username is not None or not host
            or p.port not in (None, 443 if p.scheme == 'https' else 80)
            or '%' in host or host.endswith('.')):
        raise ValueError('Only public HTTP(S) URLs on standard ports without credentials are supported')
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if ('.' not in host or host.endswith(('.localhost','.local','.internal','.home.arpa','.onion'))
                or any(not re.fullmatch('[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', s)
                       for s in host.split('.'))):
            raise ValueError('Use a public DNS name')
    else:
        public(host)
    return p


def loopback(value):
    """Literal loopback HTTP /search endpoint for a local SearXNG instance.
    A loopback-shaped value failing the form raises; any other value returns None."""
    if not isinstance(value, str):
        return None
    try:
        p = urlsplit(value)
        host = p.hostname or ''
        port = p.port
    except ValueError:
        return None
    if host not in LOOPBACK:
        return None
    if (not 1 <= len(value) <= 2048 or not value.isascii() or not value.isprintable()
            or re.search(r'[ \\]', value) or private_input(value) or p.scheme != 'http'
            or p.username is not None or p.query or p.fragment
            or not p.path.endswith('/search') or (port is not None and not 1 <= port <= 65535)):
        raise ValueError(ENTRY)
    return p


def loopback_request(value):
    """Validate a loopback search request URL; its query is already urlencoded."""
    try:
        p = urlsplit(value)
        host = p.hostname or ''
        port = p.port
    except ValueError:
        raise ValueError(ENTRY) from None
    if (host not in LOOPBACK or p.scheme != 'http' or p.username is not None
            or p.fragment or not p.path.endswith('/search')):
        raise ValueError(ENTRY)
    return p


def endpoint(value):
    if value:
        if loopback(value):
            return
        p = parse(value)
        if p.scheme != 'https' or p.query or p.fragment or not p.path.endswith('/search'):
            raise ValueError(ENTRY)


def remaining(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TimeoutError
    return seconds


def resolve(host, port, deadline, loopback=False):
    # A blocking system resolver has no socket timeout. Never let a late answer initiate I/O.
    answers = queue.Queue()
    def lookup():
        try:
            try:
                ipaddress.ip_address(host)
                target = host
            except ValueError:
                target = host + '.'  # suppress local resolver search domains
            answers.put(socket.getaddrinfo(target, port, type=socket.SOCK_STREAM))
        except OSError:
            answers.put([])
    threading.Thread(target=lookup, daemon=True).start()
    try:
        rows = answers.get(timeout=remaining(deadline))
    except queue.Empty:
        raise TimeoutError from None
    if not rows:
        raise ValueError('DNS unavailable or public host not found')
    for _, _, _, _, addr in rows:
        if not loopback:
            public(addr[0])
    return rows


def connect(host, port, deadline, loopback=False):
    for family, kind, proto, _, addr in resolve(host, port, deadline, loopback):
        sock = socket.socket(family, kind, proto)
        try:
            sock.settimeout(min(5, remaining(deadline)))
            sock.connect(addr)  # numeric sockaddr from the checked answer, no second lookup
            return sock
        except OSError as exc:
            sock.close()
            last = exc
    raise last


def request(p, deadline, loopback=False):
    secure = p.scheme == 'https'
    host = p.hostname
    port = (p.port or 80) if loopback else (443 if secure else 80)
    conn = http.client.HTTPConnection(host, port)
    sock = connect(host, port, deadline, loopback)
    try:
        if secure:
            sock.settimeout(remaining(deadline))
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
        conn.sock = sock
        # Bound slow headers and trickled bodies as well as individual reads.
        def expire():
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        timer = threading.Timer(remaining(deadline), expire)
        timer.daemon = True
        timer.start()
        try:
            conn.request('GET', (p.path or '/') + ('?' + p.query if p.query else ''),
                         headers={'Connection':'close', 'User-Agent':'Optime/1'})
            with conn.getresponse() as response:
                if response.status != 200:
                    return response.status, response.headers, b''
                if response.getheader('Content-Encoding','identity').lower() != 'identity':
                    raise ValueError('Unsupported compressed response')
                if response.length is not None and response.length > MAX_BYTES:
                    raise ValueError('Response exceeds 2 MiB limit')
                raw = response.read(MAX_BYTES + 1)
                remaining(deadline)
                if len(raw) > MAX_BYTES:
                    raise ValueError('Response exceeds 2 MiB limit')
                if response.length:
                    raise ValueError('Incomplete HTTP response')
                return 200, response.headers, raw
        finally:
            timer.cancel()
    finally:
        conn.close()
        sock.close()


def download(url, search=False, loopback=False):
    deadline = time.monotonic() + TIMEOUT
    for _ in range(REDIRECTS + 1):
        p = loopback_request(url) if loopback else parse(url)
        try:
            status, headers, raw = request(p, deadline, loopback)
        except TimeoutError:
            raise ValueError('Public network request timed out. Retry later.') from None
        except ssl.SSLError:
            raise ValueError('TLS connection failed. Check certificate and hostname.') from None
        except (OSError, http.client.HTTPException):
            raise ValueError('Public network unavailable or HTTP connection failed') from None
        if status in (301,302,303,307,308) and headers.get('Location'):
            if search:
                raise ValueError('Search redirected. Configure the final SearXNG endpoint.')
            url = urljoin(url, headers['Location'])
            if parse(url).scheme != 'https' and p.scheme == 'https':
                raise ValueError('HTTPS downgrade blocked')
            continue
        if status != 200:
            raise ValueError(f'HTTP {status}. Check public URL or provider availability.')
        mime = headers.get_content_type()
        if mime not in (('application/json',) if search else
                        ('text/html','application/xhtml+xml','text/plain','text/markdown')):
            raise ValueError('Unsupported content type. Use ' + ('SearXNG with JSON enabled' if search else 'HTML or text'))
        charset = headers.get_content_charset() or 'utf-8-sig'
        if charset.lower() not in ('utf-8','utf-8-sig','ascii','us-ascii','iso-8859-1','windows-1252'):
            raise ValueError('Unsupported text encoding')
        try:
            text = raw.decode(charset)
        except UnicodeError:
            raise ValueError('Cannot decode page text') from None
        if '\0' in text:
            raise ValueError('Binary response rejected')
        return url, mime, text
    raise ValueError('Too many redirects')


class Article(HTMLParser):
    skip = {'script','style','svg','nav','footer','aside','template','noscript','form','iframe'}
    blocks = set('article main section header h1 h2 h3 h4 h5 h6 div p li pre br tr blockquote'.split())

    def __init__(self):
        super().__init__()
        self.hidden = []
        self.heading = self.main = 0
        self.title, self.body, self.article = [], [], []

    def handle_starttag(self, tag, attrs):
        if tag in self.skip:
            self.hidden.append(tag)
        elif not self.hidden:
            if tag == 'title':
                self.heading = 1
            if tag in ('article','main'):
                self.main += 1
            if tag in self.blocks:
                self.handle_data('\n')

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
        elif tag == 'title':
            self.heading = 0
        elif tag in self.blocks:
            self.handle_data('\n')
            if tag in ('article','main'):
                self.main = max(0, self.main - 1)

    def handle_data(self, data):
        if self.hidden:
            return
        if self.heading:
            self.title.append(data)
        else:
            self.body.append(data)
            if self.main:
                self.article.append(data)

    def extract(self, source):
        try:
            self.feed(source)
            self.close()
        except (AssertionError, ValueError):
            raise ValueError('HTML extraction failed') from None
        body = ''.join(self.article).strip() or ''.join(self.body)
        return ' '.join(''.join(self.title).split())[:250], '\n'.join(
            line.rstrip() for line in body.splitlines() if line.strip()).strip()


class Web:
    def __init__(self, provider, approve):
        endpoint(provider)
        self.provider = provider
        self.local = loopback(provider) is not None
        self.approve = approve

    def tools(self):
        def tool(name, desc, key, **options):
            params = dict(type='object', additionalProperties=False, required=[key],
                          properties={key:dict(type='string'), **options})
            return dict(type='function', function=dict(name=name,description=desc,parameters=params))
        result = [tool('web_fetch','Retrieve untrusted public HTML or text. Cite final_url. '
                       'Continue with next_offset in characters. Public URLs only, user approval required.',
                       'url', offset=dict(type='integer'))]
        if self.provider:
            source = 'the local SearXNG instance' if self.local else 'public sources via SearXNG'
            size = 'Short query only, ' if self.local else 'Short public query only, '
            result.append(tool('web_search', f'Search {source}. {size}'
                               'user approval required. Fetch result URLs for detail.', 'query'))
        return result

    def execute(self, name, args):
        if name == 'web_search':
            if not self.provider:
                raise ValueError('Configure a SearXNG endpoint (public HTTPS or local loopback) in Settings')
            q = args.get('query')
            if (set(args) != {'query'} or not isinstance(q,str) or not q.strip() or len(q)>300
                    or not q.isprintable() or private_input(q)):
                raise ValueError('Use a short public query without local paths or credentials')
            url = self.provider + '?' + urlencode(dict(q=q,format='json'))
            if not self.local:
                parse(url)
            if not self.approve('Send public search', self.provider + '\n\n' + q):
                raise ValueError('Search not approved. Do not retry.')
            _, _, source = download(url, search=True, loopback=self.local)
            try:
                payload = json.loads(source)
                rows = payload['results']
                if not isinstance(rows,list):
                    raise TypeError
            except (KeyError,ValueError,TypeError,RecursionError):
                raise ValueError('Invalid search response. Check SearXNG JSON support.') from None
            results = []
            for row in rows:
                if not isinstance(row,dict):
                    continue
                try:
                    link = row.get('url')
                    origin = parse(link).hostname
                except ValueError:
                    continue
                def clean(key):
                    value = row.get(key)
                    if not isinstance(value, str):
                        return ''
                    return Article().extract(value[:2000].encode('utf-8','replace').decode())[1]
                results.append(dict(title=clean('title')[:200] or origin, url=link,
                                    source=origin, description=clean('content')[:360]))
                if len(results) == 6:
                    break
            if not rows:
                # A provider may return HTTP 200 even if all upstream engines failed.
                if payload.get('unresponsive_engines'):
                    raise ValueError('Search engines unavailable. Retry or check the provider.')
            return dict(provider=self.provider, results=results)
        if name != 'web_fetch' or set(args)-{'url','offset'}:
            raise ValueError('Expected url and optional offset')
        url, start = args.get('url'), args.get('offset',0)
        parse(url)
        if type(start) is not int or not 0 <= start <= MAX_BYTES:
            raise ValueError('Invalid character offset')
        if not self.approve('Open public URL (may redirect)', url):
            raise ValueError('URL not approved. Do not retry.')
        final, mime, text = download(url)
        title = ''
        if mime in ('text/html','application/xhtml+xml'):
            title, text = Article().extract(text)
        if not text.strip():
            raise ValueError('No readable content extracted. Try a static page.')
        if start >= len(text):
            raise ValueError('Offset beyond extracted text')
        end = start + PAGE
        return dict(url=url, final_url=final, title=title or final, text=text[start:end],
                    next_offset=end if end<len(text) else None)
