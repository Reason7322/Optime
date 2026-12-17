"""Loopback OpenAI-compatible client. Call on a worker, never the Qt thread."""
import http.client
import ipaddress
import json
import re
import socket
import threading
from contextlib import contextmanager, suppress
from urllib.parse import urlsplit


def _target(endpoint):
    error = "Use an HTTP loopback API base, e.g. http://127.0.0.1:8080/v1"
    if not isinstance(endpoint, str) or not re.fullmatch(
            r"http://(?:localhost|[0-9.]+|\[::1\])(?::[0-9]{1,5})?(?:/[A-Za-z0-9_.~-]*)*", endpoint):
        raise ValueError(error)
    parts = urlsplit(endpoint)
    host = "127.0.0.1" if parts.hostname == "localhost" else parts.hostname
    if not ipaddress.ip_address(host).is_loopback or parts.port == 0:
        raise ValueError(error)
    return host, parts.port, parts.path.rstrip("/")


def validate(endpoint):
    _target(endpoint)


def _error(data):
    if isinstance(data, dict):
        data = data.get("error", data)
    if isinstance(data, dict):
        data = data.get("message", data)
    return str(data)[:500]


def _interrupt(sock, stop, done):
    # A model may take minutes before its first token. Interrupt blocking reads,
    # including getresponse(), without imposing a short token deadline.
    while not done.wait(0.08):
        if stop.is_set():
            with suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)
            return


@contextmanager
def _request(endpoint, path, body=None, stop=None, accept="text/event-stream"):
    host, port, base = _target(endpoint)
    conn = http.client.HTTPConnection(host, port, timeout=5)
    done = threading.Event()
    try:
        conn.connect()
        if stop is not None:
            conn.sock.settimeout(180)
            threading.Thread(target=_interrupt, args=(conn.sock, stop, done), daemon=True).start()
        if body is None:
            conn.request("GET", base + path)
        else:
            conn.request("POST", base + path, json.dumps(body, allow_nan=False).encode(),
                         {"Content-Type": "application/json", "Accept": accept})
        with conn.getresponse() as response:
            if response.status != 200:
                data = response.read(4096).decode("utf8", "replace")
                with suppress(ValueError):
                    data = json.loads(data)
                raise ValueError(f"HTTP {response.status} {response.reason}: {_error(data)}")
            yield response
    except (OSError, http.client.HTTPException) as exc:
        raise ConnectionError(f"Local server {endpoint}: {exc}. Check server and API base.") from exc
    finally:
        done.set()
        conn.close()


def models(endpoint):
    with _request(endpoint, "/models") as response:
        data = json.loads(response.read(4 << 20))
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            raise ValueError(f"Expected a model list: {_error(data)}")
        return list(dict.fromkeys(m["id"] for m in data["data"] if isinstance(m, dict)
                                  and isinstance(m.get("id"), str) and m["id"]))


def _events(response):
    lines = []
    size = 0
    while True:
        line = response.readline(1 << 20)
        if not line:
            raise ValueError("Stream interrupted before [DONE]. Response is incomplete.")
        size += len(line)
        if size > 1 << 20:
            raise ValueError("Oversized stream event or invalid streaming endpoint.")
        line = line.rstrip(b"\r\n")
        if line.startswith(b"data:"):
            lines.append(line[5:].lstrip(b" "))
        elif not line:
            if lines:
                yield b"\n".join(lines).decode("utf8")
            lines = []
            size = 0
        elif line.startswith(b"{"):
            raise ValueError(f"Expected server-sent events: {_error(json.loads(line))}")


class _Thinking:
    """Hold only a possible partial tag across deltas."""

    def __init__(self):
        self.pending = ""
        self.inside = False

    def feed(self, text):
        text = self.pending + text
        self.pending = ""
        while text:
            tag = "</think>" if self.inside else "<think>"
            before, found, text = text.partition(tag)
            if not found:
                for n in range(len(tag) - 1, 0, -1):
                    if before.endswith(tag[:n]):
                        before, self.pending = before[:-n], before[-n:]
                        break
            if before:
                yield ("", before) if self.inside else (before, "")
            if found:
                self.inside = not self.inside


def stream(endpoint, payload, stop, observe=None, calls=None):
    """Yield (answer, reasoning) deltas. A stopped stream is always partial.

    With calls, structured tool-call deltas are assembled by toolflow.Calls; a
    tool_calls finish ends the round normally and calls.complete() decides whether
    a call is actionable. Without calls, any non-stop finish is an error."""
    if stop.is_set():
        return
    thinking = _Thinking()
    has_answer = False
    tool_round = False
    try:
        with _request(endpoint, "/chat/completions", dict(payload, stream=True), stop) as response:
            for event in _events(response):
                if stop.is_set():
                    return
                if event.strip() == "[DONE]":
                    if thinking.inside:
                        raise ValueError("Stream ended during <think>. Response is incomplete.")
                    if thinking.pending:
                        yield thinking.pending, ""
                    elif not has_answer and not tool_round:
                        raise ValueError("The server returned no answer. Check the token budget.")
                    return
                chunk = json.loads(event)
                if not isinstance(chunk, dict) or "error" in chunk:
                    raise ValueError(f"Server error: {_error(chunk)}")
                if observe:
                    observe(chunk)
                choices = chunk.get("choices")
                if choices == [] and "usage" in chunk:
                    continue
                if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                    raise ValueError(f"Missing stream choices: {_error(chunk)}")
                choice = choices[0]
                delta = choice.get("delta", {})
                if not isinstance(delta, dict):
                    raise ValueError("Invalid response delta")
                if calls is not None and "tool_calls" in delta:
                    calls.feed(delta, None)
                reason = delta.get("reasoning_content") or delta.get("reasoning") or delta.get("thinking") or ""
                text = delta.get("content") or ""
                if not isinstance(text, str) or not isinstance(reason, str):
                    raise ValueError("Expected text in streamed response")
                if reason:
                    yield "", reason
                for answer, reasoning in thinking.feed(text):
                    has_answer |= bool(answer.strip())
                    yield answer, reasoning
                finish = choice.get("finish_reason")
                if finish:
                    if calls is not None:
                        calls.feed({}, finish)
                        if finish == "tool_calls":
                            tool_round = True
                            continue
                    if finish != "stop":
                        raise ValueError(f"Generation ended early ({finish}). Response may be incomplete.")
    except (ConnectionError, ValueError):
        if not stop.is_set():
            raise


def request_json(endpoint,path,body=None,stop=None):
    with _request(endpoint,path,body,stop,'application/json') as response:
        result=json.loads(response.read(4<<20))
        if not isinstance(result,dict) or 'error' in result:
            raise ValueError(_error(result))
        return result


class InvalidCompletion(ValueError):
    """A job-specific failure, distinct from a disconnected backend."""


def complete(endpoint,model,messages,cancel,*,schema,name,max_tokens):
    payload=dict(model=model,messages=messages,temperature=0,max_tokens=max_tokens,
                 stream=False,response_format=dict(type='json_schema',
                     json_schema=dict(name=name,strict=True,schema=schema)),
                 chat_template_kwargs={'enable_thinking':False})
    try:
        try:
            result=request_json(endpoint,'/chat/completions',payload,cancel)
        except ValueError as exc:
            # Older local servers may explicitly reject schema decoding.
            if (cancel.is_set() or not re.match(r'HTTP (400|422) ',str(exc)) or
                    not re.search(r'schema|response.format|grammar',str(exc),re.I)):
                raise
            payload['response_format']={'type':'json_object'}
            result=request_json(endpoint,'/chat/completions',payload,cancel)
    except ValueError as exc:
        code=re.match(r'HTTP (\d+)',str(exc))
        if code and code[1] not in ('400','413','422'):
            raise ConnectionError('Backend HTTP '+code[1]) from None
        raise InvalidCompletion('Backend rejected request (HTTP '+code[1]+')' if code else
                                'Malformed completion response') from None
    try:
        choice=result['choices'][0]
        finish=choice.get('finish_reason')
        if finish!='stop':
            if finish=='length':
                raise InvalidCompletion(f"Truncated response ({max_tokens} token limit)")
            raise InvalidCompletion("Completion ended without stop")
        text=choice['message']['content']
        if not isinstance(text,str) or not text.strip():
            raise InvalidCompletion("Empty completion content")
        return text
    except (KeyError,IndexError,TypeError,AttributeError):
        raise InvalidCompletion("Missing completion choice or message content") from None
