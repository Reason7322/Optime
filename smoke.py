"""Opt-in, self-contained product exercise. No user profile, clipboard or global input."""
import json
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from PySide6.QtCore import QTimer, QObject, QPointF, Qt
from PySide6.QtTest import QTest


class Mock(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        payload=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.requests.append(payload)
        self.send_response(200)
        self.send_header("Content-Type","text/event-stream")
        self.end_headers()
        for delta in [dict(reasoning_content="Considering the order of the planets."),
                      dict(content="## Inner planets\n\n- Mercury\n- Venus\n\n"),
                      dict(content="| Planet | Moons |\n| --- | --- |\n| Earth | 1 |\n| Mars | 2 |\n\n"),
                      dict(content='```python\nfor name in ["Earth", "Mars"]:\n    print(name)\n```')]:
            data = json.dumps(dict(choices=[dict(delta=delta)]))
            try:
                self.wfile.write(f"data: {data}\n\n".encode())
            except OSError:
                return
            time.sleep(.10)
        try:
            self.wfile.write(b"data: [DONE]\n\n")
        except OSError:
            pass


def run(app,win,bridge,root):
    def wait(ms):
        until=time.monotonic()+ms/1000
        while time.monotonic()<until:
            app.processEvents()
            time.sleep(.005)

    def item(name):
        obj=win.findChild(QObject,name)
        if obj is None:
            stack=[win.contentItem()]
            while stack:
                node=stack.pop()
                if node.objectName()==name:
                    obj=node
                    break
                stack.extend(node.childItems())
        assert obj is not None, name
        return obj

    def click(name):
        obj=item(name)
        point=obj.mapToScene(QPointF(obj.width()/2,obj.height()/2)).toPoint()
        assert obj.isVisible(),name
        QTest.mouseClick(win,Qt.LeftButton,Qt.NoModifier,point)
        wait(90)

    def shot(name):
        wait(90)
        assert win.grabWindow().save(str(root/(name+'.png')))

    def check():
        try:
            print("platform",app.platformName(),"DPR",win.devicePixelRatio(),flush=True)
            server=ThreadingHTTPServer(('127.0.0.1',0),Mock)
            server.requests=[]
            threading.Thread(target=server.serve_forever,daemon=True).start()
            bridge.lib.save(endpoint=f'http://127.0.0.1:{server.server_port}/v1',model="Local chat")
            shot("home")
            click("newProject")
            item("projectName").setProperty("text","Astronomy")
            item("projectPrompt").setProperty("text","Use metric units.")
            shot("project")
            click("saveProject")
            assert bridge.pid
            item("composer").setProperty("text","Which planets are closest to the Sun?")
            QTest.keyClick(win,Qt.Key_Return)
            wait(175)
            assert bridge.mid and bridge.reason and bridge.body
            shot("stream")
            wait(520)
            assert not bridge.mid and bridge.lib.history(bridge.cid)[-1]['status']=='complete'
            assert server.requests[0]['messages'][0]==dict(role='system',content='Use metric units.')
            shot("answer")
            click("chatOptions")
            shot("menu")
            click("move")
            shot("move")
            QTest.keyClick(win,Qt.Key_Escape)
            click("settings")
            shot("settings")
            QTest.keyClick(win,Qt.Key_Escape)
            assert bridge.act('theme',dict(value='Light'))
            shot("light")
            (root/'themes'/'Lake.json').write_text('{"bg":"#132329","accent":"#7ee2cf"}')
            assert bridge.act('theme',dict(value='Lake'))
            assert bridge.state()['palette']['bg']=='#132329'
            shot("lake")
            item("composer").setProperty("text","Continue")
            click("submit")
            wait(70)
            click("submit")
            wait(380)
            assert bridge.lib.history(bridge.cid)[-1]['status']=='stopped'
            assert len(server.requests[-1]['messages'])==4
            shot("stopped")
            original=bridge.cid
            assert bridge.act('open',dict(id=original))
            wait(100)
            click("edit3")
            shot("editing")
            item("editContent").setProperty("text","Edited")
            click("sendBranch")
            wait(570)
            assert bridge.cid!=original and server.requests[-1]['messages'][-1]['content']=='Edited'
            branch=bridge.cid
            click("regen"+str(bridge.lib.history(branch)[-1]['id']))
            wait(550)
            assert bridge.cid!=branch and len(bridge.lib.history(original))==4
            click("chatOptions")
            click("move")
            click("dest0")
            assert not bridge.pid and bridge.state()['prompt']==''
            click("project1")
            shot("overview")
            click("files")
            shot("library")
            click("chooseFile")
            assert item("picker").property("visible")
            for window in app.topLevelWindows():
                if window!=win and window.isVisible() and hasattr(window,'grabWindow'):
                    window.grabWindow().save(str(root/'picker.png'))

            QTest.keyClick(win,Qt.Key_Escape)
            print("PASS · project, prompt, streaming, completion, live themes, continuation, stop, edit, regenerate, move",flush=True)
            app.exit(0)
        except BaseException:
            traceback.print_exc()
            app.exit(1)
    QTimer.singleShot(350,check)
