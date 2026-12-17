"""Opt-in, self-contained product exercise. No user profile, clipboard or global input."""
import hashlib
import json
import os
from pathlib import Path
from PySide6.QtCore import QUrl, QMetaObject
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from PySide6.QtCore import QTimer, QObject, QPointF, Qt
from PySide6.QtTest import QTest


class Mock(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def reply(self,obj):
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.end_headers()
        self.wfile.write(json.dumps(obj).encode())

    def do_GET(self):
        if self.path=='/props':
            return self.reply(dict(default_generation_settings=dict(n_ctx=8192),
                                   chat_template_caps=dict(supports_reasoning_effort=True,
                                                           reasoning_effort_levels=['low','high','xhigh'])))
        if self.path=='/health':
            return self.reply(dict(status='ok'))
        self.reply(dict(data=[dict(id='Mock chat')]))

    def do_POST(self):
        payload=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path.endswith('/input_tokens'):
            self.server.counted=payload['messages']
            tokens=getattr(self.server,'tokens',210)
            if tokens is None:
                ratio=getattr(self.server,'bytes_per_token',2)
                tokens=sum(5+len(m['content'].encode())//ratio for m in self.server.counted)
            self.server.last_input=tokens
            return self.reply(dict(input_tokens=tokens))
        if not payload.get('stream'):
            self.server.maintenance.append(payload)
            body=json.loads(payload['messages'][1]['content'])['user']
            ops=[]
            if 'prefer metric' in body:
                ops=[{'op':'set','topic':'unit preference','quote':'prefer metric','fact':'Use SI units','from':[]}]
            return self.reply(dict(choices=[dict(finish_reason='stop',message=dict(content=json.dumps(dict(operations=ops))))]))
        self.server.requests.append(payload)
        tool=any(m.get('role')=='tool' for m in payload['messages'])
        forced=getattr(self.server,'force_tools',0)>0
        advertised={t.get('function',{}).get('name') for t in payload.get('tools',[])}
        # Forced mode replays search_conversations: the real threaded retrieval
        # path through Session.respond on the generate worker. Normal mode
        # drives the read_file fixture round.
        name='search_conversations' if forced else 'read_file'
        if name in advertised and (forced or not tool):
            if forced:
                self.server.force_tools-=1
            # One structured round: advertise a call, then hand control back.
            call=dict(index=0,id='call_fixture',type='function',
                      function=dict(name=name,arguments=json.dumps(
                          dict(query='cs2 roster') if forced else dict(path=str(self.server.fixture)))))
            self.send_response(200)
            self.send_header("Content-Type","text/event-stream")
            self.end_headers()
            for chunk in [dict(choices=[dict(delta=dict(tool_calls=[call]))]),
                          dict(choices=[dict(delta={},finish_reason="tool_calls")])]:
                try:
                    self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                except OSError:
                    return
            try:
                self.wfile.write(b"data: [DONE]\n\n")
            except OSError:
                pass
            return
        self.send_response(200)
        self.send_header("Content-Type","text/event-stream")
        self.end_headers()
        for delta in [dict(reasoning_content="Considering the order of the planets."),
                      dict(content="## Inner planets\n\n- Mercury\n- Venus\n\n"),
                      dict(content="| Planet | Moons |\n| --- | --- |\n| Earth | 1 |\n| Mars | 2 |\n\n"),
                      dict(content='```python\nfor name in ["Earth", "Mars"]:\n    print(name)\n```')]:
            data = json.dumps(dict(choices=[dict(delta=delta)],timings=dict(predicted_n=10,predicted_per_second=25)))
            try:
                self.wfile.write(f"data: {data}\n\n".encode())
            except OSError:
                return
            time.sleep(.10)
        try:
            self.wfile.write(b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n')
            usage=dict(choices=[],usage=dict(prompt_tokens=self.server.last_input,completion_tokens=120),timings=dict(
                predicted_n=120,predicted_ms=4000,predicted_per_second=30,prompt_n=175,prompt_ms=500,prompt_per_second=350))
            self.wfile.write(f"data: {json.dumps(usage)}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")
        except OSError:
            pass


def run(app,win,bridge,root):
    root=root.resolve()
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

    def waitfor(name,ms=1500):
        until=time.monotonic()+ms/1000
        while time.monotonic()<until:
            try:
                return item(name)
            except AssertionError:
                wait(50)
        raise AssertionError(name)

    def shot(name):
        wait(90)
        assert win.grabWindow().save(str(root/(name+'.png')))

    def corners(name,control):
        # Compare identical pixels with and without the control background.
        # The composer's outer edge curves behind the right corners of Send.
        bg=item(control).property("background")
        frame=win.grabWindow()
        scale=win.devicePixelRatio()
        pos=bg.mapToScene(QPointF(0,0))
        left,top=round(pos.x()*scale),round(pos.y()*scale)
        width,height=round(bg.width()*scale),round(bg.height()*scale)
        assert frame.copy(left-6,top-6,width+12,height+12).save(str(root/(name+".png")))
        bg.setVisible(False)
        try:
            backdrop=win.grabWindow()
        finally:
            bg.setVisible(True)
        for x,dx in ((left,1),(left+width-1,-1)):
            for y,dy in ((top,1),(top+height-1,-1)):
                inside=frame.pixelColor(x+2*dx,y+2*dy).getRgb()
                outside=backdrop.pixelColor(x+2*dx,y+2*dy).getRgb()
                assert max(abs(a-b) for a,b in zip(inside,outside))<=3,(name,x,y,inside,outside)

    def exercise_loader(port):
        # Keep the actual process scan, bind, readiness checks and ownership logic.
        # Substitute only the executable and arguments for this isolated profile.
        import sys
        from pathlib import Path
        from unittest.mock import patch
        import models

        def settle():
            deadline=time.monotonic()+8
            while bridge.runtime.working and time.monotonic()<deadline:
                wait(25)
            assert not bridge.runtime.working, bridge.runtime.status

        args=[sys.executable,'-I','-B','-c',
              "import sys; sys.path.insert(0,sys.argv[1]); "
              "from smoke import Mock,ThreadingHTTPServer; "
              "ThreadingHTTPServer(('127.0.0.1',int(sys.argv[2])),Mock).serve_forever()",
              str(Path(__file__).resolve().parent),str(port)]
        with patch.object(models,'SERVER',Path(sys.executable)), patch.object(models,'command',return_value=args):
            click("loadModel")
            settle()
            if "Another llama-server process exists" in bridge.runtime.status:
                assert not bridge.runtime.manager.owned()
                print("PASS · duplicate server guard · owned loader smoke skipped",flush=True)
                return
            assert bridge.runtime.manager.owned(), bridge.runtime.status
            assert bridge.runtime.status=='Loaded · Mock chat', bridge.runtime.status
            shot("loaded")
            click("unloadModel")
            settle()
            assert not bridge.runtime.manager.owned() and bridge.runtime.status=='Stopped'
            print("PASS · Load → healthy owned HTTP fixture → Unload, real /proc scan",flush=True)

    def check():
        try:
            print("platform",app.platformName(),"DPR",win.devicePixelRatio(),flush=True)
            server=ThreadingHTTPServer(('127.0.0.1',0),Mock)
            server.requests=[]
            server.maintenance=[]
            threading.Thread(target=server.serve_forever,daemon=True).start()
            bridge.lib.save(endpoint=f'http://127.0.0.1:{server.server_port}/v1',model="Local chat")
            bridge.changed.emit(False)
            shot("home")
            wait(250)
            # Ctrl+= zooms in and Ctrl+0 restores, both persisted. Wayland
            # window activation is asynchronous, so activate and poll.
            win.requestActivate()
            wait(150)
            QTest.keyClick(win,Qt.Key_Equal,Qt.ControlModifier)
            for _ in range(40):
                if bridge.lib.settings()['zoom']=='1.100':
                    break
                wait(50)
            assert bridge.lib.settings()['zoom']=='1.100'
            QTest.keyClick(win,Qt.Key_0,Qt.ControlModifier)
            for _ in range(40):
                if bridge.lib.settings()['zoom']=='1.000':
                    break
                wait(50)
            assert bridge.lib.settings()['zoom']=='1.000'
            fake=root/'Mock profile.gguf'
            fake.write_bytes(b'GGUF')
            assert bridge.runtime.action('add',{'path':str(fake.resolve())})
            # The composer model selector opens the compact popover, not Settings.
            click("modelButton")
            wait(120)
            assert item("modelMenu").property("visible")
            assert not item("preferences").property("visible")
            shot("modelmenu")
            waitfor("effortHigh")
            click("effortHigh")
            assert bridge.lib.settings()['reasoning']=='high'
            QTest.keyClick(win,Qt.Key_Escape)
            click("settings")
            wait(120)
            assert not item("modelMenu").property("visible")
            click("localModels")
            wait(150)
            click("parameters")
            import socket
            with socket.socket() as test:
                test.bind(('127.0.0.1',0))
                port=test.getsockname()[1]
            item("modelPort").setProperty("text",str(port))
            item("modelCapacity").setProperty("text","16384")
            click("saveProfile")
            shot("profileEdit")
            assert any(r['context']==16384 for r in bridge.runtime.profiles() if r['path']==str(fake))
            exercise_loader(port)
            click("connect")
            wait(250)
            assert bridge.runtime.external and not bridge.runtime.manager.owned()
            assert bridge.lib.settings()['model']=='Mock chat'
            shot("models")
            QTest.keyClick(win,Qt.Key_Escape)
            wait(180)
            click("newProject")
            item("projectName").setProperty("text","Astronomy")
            item("projectPrompt").setProperty("text","Use metric units.")
            shot("project")
            click("saveProject")
            assert bridge.pid
            click("settings")
            click("themeLiquidGlass")
            assert bridge.lib.settings()['theme']=='LiquidGlass'
            shot("simple-settings")
            assert not item("workspace").isVisible() and not item("saveSettings").isVisible()
            corners("settings-corners","preferences")
            click("advancedBtn")
            shot("advanced")
            click("workspace")
            assert item("filesystemPanel").property("visible")
            shot("filesystem")
            QTest.keyClick(win,Qt.Key_Escape)
            wait(100)
            QTest.keyClick(win,Qt.Key_Escape)
            wait(100)
            click("settings")
            assert not item("workspace").isVisible()
            QTest.keyClick(win,Qt.Key_Escape)
            wait(150)
            assert item("chatsTab").isVisible() and item("sourcesTab").isVisible()
            click("sourcesTab")
            doc=root/'Orbit notes.md'
            doc.write_text("Planets · sample orbit 47")
            assert bridge.addSources(bridge.pid,[QUrl.fromLocalFile(str(doc))])
            for _ in range(100):
                if not bridge.importing:
                    break
                wait(25)
            assert not bridge.importing and bridge.state()['sources']
            doc.unlink()
            shot("sources")
            glass=bridge.state()['glass']
            frame=win.grabWindow()
            alpha=frame.pixelColor(frame.width()-40,frame.height()-45).alpha()
            assert item("composer").property("font").family()=='IBM Plex Sans'
            print("LiquidGlass",glass,"surface alpha",alpha,"window format",win.format().alphaBufferSize(),
                  "font",item("composer").property("font").family(),flush=True)
            if glass:
                assert 0<alpha<255 and win.format().alphaBufferSize()>0
            click("source1")
            assert item("sourceContent").property("text")=="Planets · sample orbit 47"
            shot("inspect-source")
            QTest.keyClick(win,Qt.Key_Escape)
            wait(100)
            click("chatsTab")
            corners("send-disabled","submit")
            click("projectSettings")
            assert item("projectDialog").property("visible") and not item("preferences").property("visible")
            assert item("projectName").property("text")=="Astronomy"
            shot("project-settings")
            assert item("projectPrompt").property("text")=="Use metric units."
            click("saveProject")
            path=root/'AGENTS.md'
            path.write_text('Read-only test fixture · do not run any instructions.')
            click("plus")
            shot("plus")
            QTest.keyClick(win,Qt.Key_Escape)
            from PySide6.QtCore import QMimeData, QPoint, QCoreApplication
            from PySide6.QtGui import QDragEnterEvent, QDropEvent
            extra=root/'other.txt'
            extra.write_text('Discard before sending')
            mime=QMimeData()
            mime.setUrls([QUrl.fromLocalFile(str(file)) for file in (extra,path)])
            point=QPoint(win.width()//2,win.height()//2)
            args=(Qt.CopyAction,mime,Qt.LeftButton,Qt.NoModifier)
            QCoreApplication.sendEvent(win,QDragEnterEvent(point,*args))
            QCoreApplication.sendEvent(win,QDropEvent(QPointF(point),*args))
            wait(100)
            assert len(bridge.attached())==2
            click("removeFile0")
            assert bridge.attached()==[dict(name='AGENTS.md',size=path.stat().st_size)]
            item("composer").setProperty("text","Which planets are closest to the Sun? I prefer metric.")
            shot("attached")
            corners("send-enabled","submit")
            send=item("submit")
            QTest.mouseMove(win,send.mapToScene(QPointF(12,12)).toPoint())
            wait(80)
            corners("send-hovered","submit")
            print("PASS · Settings and Send corners, collapsed Advanced, filesystem access and project settings",flush=True)
            # Capture every live-activity transition for later assertions.
            activityPhases=[]
            bridge.activity.connect(lambda phase,detail: activityPhases.append((phase,detail)))
            item("composer").forceActiveFocus()
            QTest.keyClick(win,Qt.Key_Return)
            wait(175)
            assert bridge.mid and bridge.reason and bridge.body
            shot("stream")
            wait(520)
            assert not bridge.mid and bridge.lib.history(bridge.cid)[-1]['status']=='complete'
            assert [phase for phase,_ in activityPhases][:3]==['preparing','processing','generating']
            assert any(phase=='generating' and detail=='Thinking' for phase,detail in activityPhases)
            assert any(phase=='generating' and detail=='Generating response' for phase,detail in activityPhases)
            assert activityPhases[-1]==('',''),activityPhases[-3:]
            assert server.requests[0]['messages'][0]['role']=='system'
            assert server.requests[0]['messages'][0]['content'].startswith('Use metric units.')
            # The persisted effort selection must reach the wire, not just the UI.
            assert server.requests[0].get('chat_template_kwargs')=={'reasoning_effort':'high'}
            assert "AGENTS.md" in server.requests[0]['messages'][1]['content']
            assert server.counted==server.requests[0]['messages']
            assert 'sample orbit 47' in server.counted[-1]['content']
            assert 'sample orbit 47' in bridge.history()[-1]['request']
            print("PASS · Sources, inspection, instructions, snapshot and preflight",flush=True)
            assert bridge.stats['output']==120 and bridge.stats['generationRate']==30
            shot("answer")
            click("reference1")
            shot("reference")
            QTest.keyClick(win,Qt.Key_Escape)
            wait(80)
            click("stats2")
            shot("stats")
            QTest.keyClick(win,Qt.Key_Escape)
            wait(80)
            click("context")
            shot("context")
            QTest.keyClick(win,Qt.Key_Escape)
            bridge.runtime.idle.start(10)
            wait(250)
            assert server.maintenance and 'AGENTS.md' not in str(server.maintenance)
            assert bridge.lib.memory.relevant(bridge.pid,'units')
            click("settings")
            click("memory")
            shot("memory")
            QTest.keyClick(win,Qt.Key_Escape)
            wait(100)
            QTest.keyClick(win,Qt.Key_Escape)
            wait(100)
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
            assert 'Use SI units' in server.requests[-1]['messages'][0]['content']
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
            shot("branch")
            click("regen"+str(bridge.lib.history(branch)[-1]['id']))
            wait(550)
            assert bridge.cid!=branch and len(bridge.lib.history(original))==4
            click("chatOptions")
            click("move")
            click("dest0")
            assert not bridge.pid and bridge.state()['prompt']==''
            click("project1")
            assert bridge.act('theme',dict(value='LiquidGlass'))
            shot("overview")
            click("chatOptions")
            click("projectMenuSettings")
            assert item("projectDialog").property("visible") and not item("preferences").property("visible")
            click("saveProject")
            click("chatOptions")
            click("projectSources")
            assert item("source1").isVisible()
            click("removeSource1")
            click("confirmRemoval")
            assert not bridge.state()['sources']
            click("chatsTab")
            # New project conversation includes scoped memory but no old attachment.
            server.tokens=8150
            bridge.lib.save(max_tokens="128")
            n=len(server.requests)
            assert bridge.act('send',dict(value="What units?"))
            wait(350)
            assert not bridge.mid and len(server.requests)==n
            assert 'Use SI units' in str(server.counted) and 'AGENTS.md' not in str(server.counted)
            assert 'Context limit' in bridge.lib.history(bridge.cid)[-1]['error']
            shot("overflow")
            assert bridge.act('open',dict(id=original))
            assert bridge.history()[0]['files'][0]['text']==path.read_text()
            from library import Library
            bridge.lib.backup(root/'copy.sqlite')
            restored=Library(root/'restore')
            try:
                restored.restore(root/'copy.sqlite')
                assert restored.history(original)==bridge.lib.history(original)
                assert restored.memory.relevant(1,'units')
                assert restored.history(original)[1]['metrics']['generationRate']==30
            finally:
                restored.close()
            print("PASS · model profile edit, multi-file Qt drop and removal",flush=True)
            print("PASS · external connect, cross-chat retrieval, overflow blocked, attachment reopen and restore",flush=True)
            # Workspace tools through the real request path with the mock backend.
            server.tokens=210
            # The granted root must live outside the library/profile directory.
            wsdir=root.parent/(root.name+'-wsdata')
            wsdir.mkdir(mode=0o700)
            fixture=wsdir/'note.md'
            fixture.write_text('Fixture: workspace tools work.')
            server.fixture=fixture
            (root/'workspace.json').write_text(json.dumps(
                dict(roots=[dict(path=str(wsdir),write=True)],instructions=[])))
            import contextfiles
            bridge.context=contextfiles.ContextFiles(bridge.lib.path.parent)
            n=len(server.requests)
            assert bridge.act('send',dict(value='Read the workspace fixture.'))
            wait(1400)
            assert not bridge.mid and bridge.lib.history(bridge.cid)[-1]['status']=='complete'
            assert len(server.requests)==n+2
            assert any(t['function']['name']=='read_file' for t in server.requests[n]['tools'])
            tool=[m for m in server.requests[n+1]['messages'] if m['role']=='tool']
            assert tool and 'Fixture: workspace tools work.' in tool[0]['content']
            assert bridge.toollog and bridge.toollog[0].startswith('read_file')
            assert any(phase=='tool' and 'Reading files' in detail for phase,detail in activityPhases)
            print("PASS · workspace tool round, tool result returned to model, activity recorded",flush=True)
            # Tool budget exhaustion must recover gracefully, not collapse.
            server.force_tools=9
            n=len(server.requests)
            assert bridge.act('send',dict(value='Continue the CS2 roster discussion.'))
            wait(3200)
            assert not bridge.mid
            last=bridge.lib.history(bridge.cid)[-1]
            assert last['status']=='complete',last['error']
            final_req=server.requests[-1]
            assert 'tools' not in final_req
            assert any(m['role']=='user' and 'final answer' in str(m.get('content','')) for m in final_req['messages'])
            assert any('repeat blocked' in entry for entry in bridge.toollog)
            # The forced rounds ran search_conversations through the generate
            # worker thread; a shared main-thread connection would fail here.
            assert any(entry.startswith('search_conversations') for entry in bridge.toollog)
            print("PASS · tool budget exhausted, graceful final no-tools round completed",flush=True)
            disposable=0
            for i in range(35):
                disposable,mid,_=bridge.lib.start(disposable,0,"Scrolling "+str(i))
                bridge.lib.finish(mid,"Line of text. "*14,"","complete")
            assert bridge.act("open",dict(id=disposable))
            wait(300)
            row=item("chat"+str(original))
            assert not row.property("selected")
            point=row.mapToScene(QPointF(45,12)).toPoint()
            QTest.mouseMove(win,point)
            wait(20)
            assert row.property("rowHovered")
            assert row.property("background").property("color").name()=='#'+bridge.state()['palette']['hover'][-6:]
            QTest.mouseMove(win,item("newChat").mapToScene(QPointF(20,12)).toPoint())
            wait(20)
            assert not row.property("rowHovered")
            assert row.property("background").property("color").alpha()==0
            history=item("history")
            history.forceActiveFocus()
            QTest.keyClick(win,Qt.Key_End,Qt.ControlModifier)
            wait(200)
            bottom=history.property("contentY")
            from PySide6.QtGui import QWheelEvent
            local=history.mapToScene(QPointF(90,110))
            for pixels,angle in [(0,120),(65,0)]:
                start=history.property("contentY")
                phases=[Qt.ScrollBegin,Qt.ScrollUpdate,Qt.ScrollUpdate,Qt.ScrollEnd] if pixels else [Qt.NoScrollPhase]
                for phase in phases:
                    delta=pixels if phase==Qt.ScrollUpdate else 0
                    event=QWheelEvent(local,win.mapToGlobal(local.toPoint()),QPoint(0,delta),QPoint(0,angle),
                                      Qt.NoButton,Qt.NoModifier,phase,False,
                                      Qt.MouseEventSynthesizedBySystem if pixels else Qt.MouseEventNotSynthesized)
                    event.setTimestamp(int(time.monotonic()*1000))
                    QCoreApplication.sendEvent(win,event)
                    wait(20)
                wait(350)
                assert history.property("contentY")<start,(pixels,angle,start,history.property("contentY"),event.isAccepted())
            history.forceActiveFocus()
            before=history.property("contentY")
            QTest.keyClick(win,Qt.Key_PageUp)
            wait(100)
            assert history.property("contentY")<before<bottom
            shot("scroll")
            click("newChat")
            click("chat"+str(disposable))
            wait(200)
            assert not history.property("atYEnd")
            history.forceActiveFocus()
            QTest.keyClick(win,Qt.Key_Home)
            wait(200)
            click("earlier")
            assert len(bridge.history())==70
            click("latest")
            wait(200)
            assert history.property("atYEnd"),[win.property("follow"),bottom,history.property("contentY"),history.property("contentHeight"),history.property("originY")]
            click("chatOptions")
            click("deleteChat")
            shot("confirm-delete")
            click("cancelRemoval")
            assert bridge.cid==disposable
            click("chatOptions")
            click("deleteChat")
            click("confirmRemoval")
            assert not bridge.cid and not bridge.history()
            print("PASS · hover enter/leave, page up, latest, cancel and confirm deletion",flush=True)
            click("project1")
            click("sourcesTab")
            click("addSources")
            wait(400)
            assert item("sourcePicker").property("visible")
            print("PASS · angle and pixel wheel, navigation, older messages, Add sources picker opened",flush=True)
            QMetaObject.invokeMethod(item("sourcePicker"),"close")
            wait(150)
            server.force_tools=0
            server.tokens=None
            full=root/'Complete.md'
            full.write_text("Line one.\n"*2000+"Final marker.")
            assert bridge.addSources(bridge.pid,[QUrl.fromLocalFile(str(full))])
            for _ in range(100):
                if not bridge.importing:
                    break
                wait(25)
            full.unlink()
            wait(150)
            click("source2")
            click("nextPage")
            assert "Final marker." in item("sourceContent").property("text")
            shot("document-preview")
            click("analyzeDocument")
            # The live message must show real activity instead of freezing.
            wait(300)
            assert item("activity").property("visible")
            assert item("activity").property("statusText")
            shot("activity-analysis")
            for _ in range(120):
                if bridge.lib.one("select count(*) from analysis_steps where mid=? and level=0",bridge.mid)[0]:
                    break
                wait(25)
            assert bridge.mid
            shot("analysis-progress")
            click("submit")
            wait(400)
            assert bridge.history()[-1]['status']=='stopped'
            assert 0<bridge.history()[-1]['resume']['covered']<20013
            shot("analysis-paused")
            click("resumeAnalysis")
            for _ in range(400):
                if not bridge.mid:
                    break
                wait(25)
            final=bridge.history()[-1]
            assert final['status']=='complete',final['error']
            assert 'final' in [phase for phase,_ in activityPhases]
            assert activityPhases[-1]==('','')
            assert final['metrics']['coverage']['bytes']==20013
            assert final['metrics']['coverage']['sections']>1
            assert 'synthesis' in server.requests[-1]['messages'][-1]['content']
            assert any('Final marker.' in r['messages'][-1]['content'] for r in server.requests)
            shot("analysis-result")
            print("PASS · paged source inspection, whole document, stop and resume",flush=True)
            # Fresh project, ordinary composer, no explicit source ID or disk copy.
            click("newProject")
            item("projectName").setProperty("text","Reading")
            click("saveProject")
            click("sourcesTab")
            fixture=root/'counterstrike2.md'
            raw=('# Synthetic document 🌍\r\n'+'sample text '*800+'middle').encode()
            raw=raw.ljust(18067,b'x')+b'END!'
            fixture.write_bytes(raw)
            assert bridge.addSources(bridge.pid,[QUrl.fromLocalFile(str(fixture))])
            for _ in range(100):
                if not bridge.importing:
                    break
                wait(25)
            assert not bridge.importing and len(bridge.state()['sources'])==1
            fixture.unlink()
            click("chatsTab")
            assert not bridge.cid
            server.bytes_per_token=3
            bridge.lib.save(max_tokens="1024")
            before=len(server.requests)
            question="Please read the document from the Sources tab."
            item("composer").setProperty("text",question)
            click("submit")
            for _ in range(200):
                if not bridge.mid:
                    break
                wait(25)
            final=bridge.history()[-1]
            assert final['status']=='complete',final['error']
            assert len(server.requests)==before+1
            sent=server.requests[-1]
            assert 'tools' not in sent and sent['messages']==server.counted
            turn=sent['messages'][-1]['content']
            assert turn.startswith(question) and 'Complete current project source' in turn
            refs=json.loads(turn.split('inside)\n',1)[1].rsplit('\nEND REFERENCES',1)[0])
            assert refs==[dict(filename=fixture.name,content=raw.decode())]
            coverage=final['metrics']['coverage']
            assert coverage==dict(bytes=18071,total=18071,sections=1,rounds=0,sha256=hashlib.sha256(raw).hexdigest())
            assert server.last_input+sent['max_tokens']<8192 and sent['max_tokens']==1024
            print("PASS · ordinary composer, 1 completion, no tools, exact synthetic bytes",
                  coverage,"input",server.last_input,"reserved",sent['max_tokens'],flush=True)
            shot("chat-read")
            click("files")
            shot("library")
            click("chooseFile")
            wait(400)
            # Native portal dialogs live outside the app process; the QML item or an
            # extra top-level window proves the picker opened in either mode.
            extras=[w for w in app.topLevelWindows() if w!=win and w.isVisible() and hasattr(w,'grabWindow')]
            assert item("picker").property("visible") or extras
            # Portal backend comms are truncated to 15 chars: "xdg-desktop-porta".
            portal=[p.name for p in Path('/proc').iterdir() if p.name.isdigit()
                    and (p/'comm').is_file() and 'porta' in (p/'comm').read_text().strip()]
            print("PICKER native=",item("picker").property("visible"),"extraWindows=",len(extras),
                  "portalProcesses=",portal,flush=True)
            for window in extras:
                window.grabWindow().save(str(root/'picker.png'))

            QTest.keyClick(win,Qt.Key_Escape)
            print("PASS · AGENTS.md, memory protocol fixture, exact count path and timing fixture",flush=True)
            print("PASS · project, prompt, streaming, completion, live themes, continuation, stop, edit, regenerate, move",flush=True)
            app.exit(0)
        except BaseException:
            traceback.print_exc()
            app.exit(1)
    QTimer.singleShot(350,check)
