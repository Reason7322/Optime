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


# Exact Markdown pasted into the offscreen composer, including hard breaks.
SAMPLE_REPORT = """# Field notes

### Garden plots

| Variety | Height |
|---|---|
| Basil | **12 cm** |
| Parsley | **9 cm** |

[Plot map](map.png)

""" + "".join(f"### Day {n}\n\n- **Light** · bright\n- Water after sunset.  \nMeasure again tomorrow.\n\n" for n in range(24)) + "End of notes."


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
        self.reply(dict(data=[dict(id=name) for name in getattr(self.server,'names',['Mock chat'])]))

    def _tool_round(self,call_id,name,args):
        call=dict(index=0,id=call_id,type='function',
                  function=dict(name=name,arguments=json.dumps(args)))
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
            schema=payload['response_format']['json_schema']
            assert schema['strict'] and not payload['chat_template_kwargs']['enable_thinking']
            if schema['name']=='chat_title':
                obj=dict(title="Inner Planets and Measurements")
            else:
                assert set(schema['schema']['properties']['operations']['items']['required'])=={'op','topic','fact','quote','from'}
                ops=[]
                if 'prefer metric' in body:
                    # First malformed reply, then a recoverable missing empty "from".
                    op=dict(op='set',topic='unit preference',fact='I prefer metric')
                    if getattr(self.server,'retried',False):
                        op['quote']='I prefer metric'
                    self.server.retried=True
                    ops.append(op)
                obj=dict(operations=ops)
            return self.reply(dict(choices=[dict(finish_reason='stop',message=dict(content=json.dumps(obj)))]))
        self.server.requests.append(payload)
        tool=any(m.get('role')=='tool' for m in payload['messages'])
        forced=getattr(self.server,'force_tools',0)>0
        advertised={t.get('function',{}).get('name') for t in payload.get('tools',[])}
        # Memory mode replays one model-initiated memory tool call per round.
        memory_mode=getattr(self.server,'memory_mode',None)
        wanted={'save':'save_memory','propose':'propose_memory_deletion'}.get(memory_mode or '')
        if wanted and wanted in advertised and not tool:
            self.server.memory_mode=None
            if memory_mode=='save':
                args=dict(topic='smoke note',fact='Smoke memory tool fact.',
                          basis='user_stated',quote='smoke memory tool fact')
                call_id='call_memory_save'
            else:
                args=dict(id=self.server.memory_propose_id,reason='Smoke cleanup')
                call_id='call_memory_delete'
            self._tool_round(call_id,wanted,args)
            return
        # Forced-fail mode replays the same failing read_file round, exercising
        # the repeated-failure loop break without any cumulative tool budget.
        if getattr(self.server,'force_fail',0)>0:
            self.server.force_fail-=1
            self._tool_round('call_fail','read_file',
                             dict(path=str(self.server.fixture)+'-missing.md'))
            return
        # Forced mode replays search_conversations: the real threaded retrieval
        # path through Session.respond on the generate worker. Normal mode
        # drives the read_file fixture round.
        name='search_conversations' if forced else 'read_file'
        if name in advertised and (forced or not tool):
            if forced:
                self.server.force_tools-=1
            # One structured round: advertise a call, then hand control back.
            self._tool_round('call_fixture',name,
                             dict(query='cs2 roster') if forced else dict(path=str(self.server.fixture)))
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
            prefs=win.findChild(QObject,"preferences")
            if prefs.property("visible"):
                from PySide6.QtQml import QQmlEngine, QQmlExpression
                expr=QQmlExpression(QQmlEngine.contextForObject(prefs),prefs,
                    "(function find(node){if(node.objectName==="+json.dumps(name)+
                    ") return node; for(const child of node.children){const found=find(child);"
                    "if(found) return found}})(contentItem)")
                value,_=expr.evaluate()
                if value is not None:
                    return value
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
        if name in ("localModels","backend","profiles","saveProfile","loadModel","unloadModel",
                    "connect","workspace","createProfile","diagnostics","validateBackend","generation","performance"):
            obj.forceActiveFocus()
            wait(150)
        point=obj.mapToScene(QPointF(obj.width()/2,obj.height()/2)).toPoint()
        assert obj.isVisible(),name
        if app.platformName()=="wayland" and os.environ.get("OPTIME_ADVANCED_ONLY") and hasattr(obj,"click"):
            assert obj.isEnabled(),name
            obj.click()
        else:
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
        with patch("inference.check"), patch.object(models,'SERVER',Path(sys.executable)), patch.object(models,'command',return_value=args):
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

    def check_sidebar():
        from PySide6.QtCore import QPoint
        win.requestActivate()
        win.resize(1440,900)
        win.setProperty("sidebar",True)
        wait(150)
        assert win.isActive()
        lib=bridge.lib
        assert bridge.act('theme',dict(value='Dark'))
        click("newProject")
        item("projectName").setProperty("text","Field notes")
        item("projectPrompt").setProperty("text","Use metric measurements.")
        click("saveProject")
        pid=bridge.pid
        titles=["Spring migration routes and observation dates along the Baltic coast",
                "Identifying birds by song","Reed beds near the lake","Comparing binoculars",
                "Wetland access map","Equipment for dawn surveys","Seasonal changes",
                "A guide to nesting sites","Recording calls","Rainfall and migration","Winter census"]
        for title in reversed(titles):
            cid,mid,_=lib.start(0,pid,title)
            lib.finish(mid,"The first sightings are usually in March.","","complete")
            lib.change("rename",cid,title)
        bridge.changed.emit(False)
        wait(120)
        chat="chat"+str(cid)
        dots="options-"+chat
        click(chat)
        assert bridge.cid==cid
        rail=item("sidebar")
        header=item('conversationHeader')
        assert not win.findChild(QObject,'chatOptions')
        hints=[child.property('hint') for child in header.childItems()]
        assert not {'Current instructions','Options','New chat'}.intersection(hints)
        assert not win.findChild(QObject,'models')
        assert item('modelButton').isVisible() and item('context').isVisible()
        assert [child.objectName() for child in header.childItems() if child.isVisible()]==['context']
        assert header.height()<=item('context').height()+1
        main=item("mainArea")
        menu=item("optionsMenu")

        def drag(width):
            start=QPoint(round(rail.width()),240)
            end=QPoint(width,240)
            halfway=(start+end)/2
            QTest.mousePress(win,Qt.LeftButton,Qt.NoModifier,start)
            QTest.mouseMove(win,halfway)
            wait(65)
            assert abs(rail.width()-halfway.x())<=1,rail.width()
            QTest.mouseMove(win,end)
            wait(60)
            QTest.mouseRelease(win,Qt.LeftButton,Qt.NoModifier,end)
            QTest.mouseMove(win,QPoint(16,30))
            wait(100)
            assert rail.width()==width and main.x()==width and main.width()+width==win.width()

        def positioned(side):
            wait(90)
            assert menu.property("visible")
            button=item(dots)
            point=button.mapToScene(QPointF(0,0))
            x,y,w,h=[menu.property(k) for k in ('x','y','width','height')]
            assert 0<=x and x+w<=win.width() and 0<=y and y+h<=win.height(),(x,y,w,h)
            gap=x-point.x()-button.width() if side=='right' else point.x()-x-w
            assert 0<gap<=14,(side,point,x,y,w,h)
            assert abs(y-min(point.y(),win.height()-8-h))<=1,(point,y,h)

        def escape():
            QTest.keyClick(win,Qt.Key_Escape)
            wait(100)
            assert not menu.property("visible")

        drag(224)
        short=item(chat).property('availableWidth')
        assert item(chat).property('contentItem').property('truncated')
        shot("sidebar-narrow")
        drag(492)
        assert item(chat).property('availableWidth')>short+250
        shot("sidebar-expanded")
        click("hideSidebar")
        assert not rail.isVisible() and main.x()==0
        click("showSidebar")
        assert rail.isVisible() and rail.width()==492
        shot("sidebar-reopened")
        click(dots)
        positioned('right')
        shot("sidebar-right")
        # A completed background title can refresh the entire navigation model.
        lib.change("rename",cid-1,"Changed title")
        bridge.changed.emit(False)
        wait(150)
        assert menu.property("visible"),"title refresh closed the menu"
        win.resize(850,640)
        positioned('right')
        assert rail.width()==390
        escape()
        assert item("chat"+str(cid-1)).property("text")=="Changed title"
        win.resize(610,620)
        wait(120)
        assert rail.property('drawer') and rail.width()==492
        click(dots)
        positioned('left')
        shot("sidebar-left")
        QTest.mouseClick(win,Qt.LeftButton,Qt.NoModifier,QPoint(20,25))
        wait(120)
        assert not menu.property("visible")
        win.resize(1440,900)
        win.setProperty("zoom",1.5)
        wait(160)
        click(dots)
        positioned('right')
        shot("sidebar-zoom")
        escape()
        win.resize(480,470)
        win.setProperty("zoom",2.0)
        wait(180)
        assert item("sidebarTree").height()>=rail.property("rowHeight")
        shot("sidebar-minimum")
        click(dots)
        wait(80)
        assert menu.property('visible')
        for action in ('renameChat','move','exportChat','deleteChat'):
            choice=item(action)
            bottom=choice.mapToScene(QPointF(0,choice.height())).y()
            assert 0<bottom<=win.height() and not choice.property('contentItem').property('truncated'),action
        shot("sidebar-minimum-menu")
        escape()
        win.resize(1440,710)
        win.setProperty("zoom",1.0)
        wait(150)
        last="chat"+str(cid-9)
        target=item(last)
        QTest.mouseClick(win,Qt.RightButton,Qt.NoModifier,target.mapToScene(QPointF(80,16)).toPoint())
        wait(150)
        shot('sidebar-bottom')
        assert menu.property('visible') and item('exportChat').isVisible()
        assert menu.property('y')+menu.property('height')<=win.height()-8
        click('exportChat')
        dest=root/'other-row.json'
        item('storagePath').setProperty('text',str(dest))
        click('storageRun')
        assert json.loads(dest.read_text())['id']==cid-9 and bridge.cid==cid
        win.resize(1440,900)
        wait(100)
        item(chat).forceActiveFocus()
        QTest.keyClick(win,Qt.Key_Menu)
        positioned('right')
        escape()
        click("more"+str(pid))
        assert sum(r['kind']=='chat' and r['project']==pid for r in bridge.state()['nav'])==11
        click("less"+str(pid))
        click("toggle"+str(pid))
        assert not bridge.state()['projects'][0]['expanded']
        click("toggle"+str(pid))
        QTest.keyClick(win,Qt.Key_K,Qt.ControlModifier)
        wait(100)
        item('sidebarSearch').setProperty('text','Baltic coast')
        wait(300)
        assert len(bridge.state()['nav'])==1
        escape()
        assert not bridge.query
        click(dots)
        click('renameChat')
        assert not menu.property('visible')
        item('renameField').setProperty('text','Spring migration')
        click('saveRename')
        assert bridge.state()['chat']['title']=='Spring migration'
        click(dots)
        click('exportChat')
        dest=root/'sidebar-export.json'
        item('storagePath').setProperty('text',str(dest))
        click('storageRun')
        assert json.loads(dest.read_text())['title']=='Spring migration'
        click('inspect'+str(mid))
        assert 'Use metric measurements.' in item('editContent').property('text')
        escape()
        click('settings')
        click('memoryBtn')
        click('memory')
        assert item('memoryDialog').property('visible')
        escape()
        escape()
        click('project'+str(pid))
        click('options-project'+str(pid))
        click("projectSources")
        assert not bridge.cid and bridge.pid==pid and item("projectContext").isVisible()
        click(chat)
        click(dots)
        click('move')
        click('dest0')
        assert not bridge.pid and bridge.cid==cid
        # After moving to global, the row can be below the instantiated viewport.
        QTest.keyClick(win,Qt.Key_K,Qt.ControlModifier)
        wait(100)
        item('sidebarSearch').setProperty('text','Spring migration')
        wait(280)
        click(dots)
        click('move')
        click('dest'+str(pid))
        assert bridge.pid==pid and lib.one("select project from chats where id=?",cid)[0]==pid
        click(dots)
        click('deleteChat')
        click('confirmRemoval')
        QTest.keyClick(win,Qt.Key_K,Qt.ControlModifier)
        wait(100)
        assert not bridge.cid and not lib.rows('select id from chats where id=?',cid)
        click('newChat')
        assert bridge.cid==bridge.pid==0 and item('composer').isVisible()
        print("PASS · sidebar drag 224→492, collapse, resize, both menu sides, zoom, search and chat actions",flush=True)

    def check_workspace():
        # A non-native file picker can leave the offscreen window inactive.
        win.requestActivate()
        wait(150)
        assert win.isActive()
        lib=bridge.lib
        old=win.size()
        win.resize(2048,1152)
        wait(150)
        assert bridge.act('theme',dict(value='Dark'))
        click("newProject")
        item("projectName").setProperty("text","Night sky")
        item("projectDescription").setProperty("text","Plan observing sessions and keep field notes for our astronomy club.")
        item("projectPrompt").setProperty("text","Use local time in Warsaw and metric units. Include a short checklist for each observing session.")
        click("saveProject")
        pid=bridge.pid
        for name in ('Telescope inventory.md','Winter observing plan.md'):
            source=root/name
            source.write_text('Field notes for the next observing session.')
            lib.add_sources(pid,[source])
        for i,(title,reply) in enumerate([
                ("Planning a dark sky trip","The best viewing window begins after moonset."),
                ("Comparing telescope mounts","An equatorial mount tracks the sky along one axis."),
                ("Photographing the Moon","Start with a short exposure to preserve crater detail."),
                ("Finding the Andromeda Galaxy","Look for the Great Square of Pegasus, then follow the chain of stars."),
                ("Geminids field notes","We recorded 26 meteors in the first hour."),
                ("What can we see this weekend?","Start with Jupiter at dusk, then look for the Pleiades.")]):
            cid,mid,_=lib.start(0,pid,title)
            lib.finish(mid,reply,'','complete')
            with lib.db:
                lib.run('update chats set activity=? where id=?',(int(time.time())-(5-i)//2*86400+i,cid))
        bridge.changed.emit(False)
        wait(160)
        assert item("projectHome").property("wide") and item("projectContext").isVisible()
        assert len(bridge.state()['sources'])==2
        shot("workspace")
        click("recent0")
        assert bridge.cid==cid and bridge.pid==pid
        click("project"+str(pid))
        target=item("recent1")
        QTest.mouseMove(win,target.mapToScene(QPointF(30,20)).toPoint())
        wait(100)
        assert target.property("hovered") and item("projectHome").property("lastChat")==cid
        shot("workspace-hover")
        click("recentMenu1")
        assert item("deleteChat").isVisible()
        QTest.keyClick(win,Qt.Key_Escape)
        wait(120)
        click("settings")
        for category in ("appearance","memory","instructions","advanced"):
            click(category+"Btn")
            content=item("categoryContent")
            if category!="advanced":
                assert content.property("contentHeight")<=content.height()+1,category
            assert item(category+"Btn").property('selected')
            shot("preferences-"+category)
        item("generation").click()
        item("contextManagement").click()
        wait(150)
        for key,value in dict(temperature='0.4',tokens='2048',capacity='8192',warnings='60,80,95').items():
            item(key).setProperty("text",value)
        click("instructionsBtn")
        item("defaultInstructions").setProperty("text","Answer briefly.")
        click("advancedBtn")
        click("saveSettings")
        assert not item("preferences").property("visible")
        assert lib.prompt(0)=="Answer briefly." and lib.prompt(pid).startswith("Use local")
        click("settings")
        click("instructionsBtn")
        assert item("defaultInstructions").property("text")=="Answer briefly."
        click("advancedBtn")
        assert item("temperature").property("text")=="0.4"
        assert lib.settings()['max_tokens']=='2048' and lib.settings()['warnings']=='60,80,95'
        assert lib.settings()['capacity']=='8192' and lib.settings()['reasoning']=='high'
        win.resize(680,540)
        win.setProperty("sidebar",False)
        wait(150)
        assert item("categoryPicker").isVisible()
        shot("preferences-small")
        win.setProperty("zoom",1.5)
        wait(180)
        item("advancedPage").setProperty("tab","contextManagement")
        wait(80)
        item("capacity").forceActiveFocus()
        wait(80)
        QTest.keyClick(win,Qt.Key_Tab)
        assert item("warnings").hasActiveFocus()
        wait(120)
        point=item("warnings").mapToScene(QPointF(0,item("warnings").height()))
        assert 0<point.y()<win.height(),point
        shot("preferences-zoom")
        win.resize(480,470)
        win.setProperty("zoom",2.0)
        wait(180)
        picker=item("categoryPicker")
        picker.forceActiveFocus()
        QTest.keyClick(win,Qt.Key_Up)
        wait(150)
        assert item("defaultInstructions").isVisible()
        QTest.keyClick(win,Qt.Key_Down)
        wait(150)
        assert item("advancedPicker").isVisible()
        shot("preferences-min")
        QTest.keyClick(win,Qt.Key_Escape)
        win.setProperty("zoom",1.0)
        win.resize(640,760)
        wait(180)
        assert item("chatsTab").isVisible() and not item("projectContext").isVisible()
        shot("workspace-narrow")
        click("sourcesTab")
        assert item("projectContext").isVisible() and not item("composer").isVisible()
        shot("workspace-context")
        click("chatsTab")
        assert item("composer").isVisible()
        win.resize(480,470)
        win.setProperty("zoom",2.0)
        wait(150)
        item("projectFeed").setProperty("contentY",item("composer").mapToScene(QPointF(0,0)).y()-220)
        wait(140)
        shot("workspace-min")
        win.setProperty("zoom",1.0)
        win.resize(old)
        win.setProperty("sidebar",True)
        wait(200)
        print("PASS · wide and narrow workspace, hover, menus, four categories with scrollable Advanced, zoom, saved fields",flush=True)

    def check_typography():
        """Fixed synthetic content for pixel comparisons using real application controls."""
        from PySide6.QtGui import QFontInfo
        from PySide6.QtQuick import QQuickWindow
        from PySide6.QtQml import QQmlExpression, QQmlEngine
        from PySide6.QtCore import QEventLoop
        from statistics import median
        lib=bridge.lib
        win.resize(2048,1152)
        win.requestActivate()
        wait(150)
        assert bridge.act('theme',dict(value='Dark'))
        click("newProject")
        item("projectName").setProperty("text","Field notes")
        item("projectDescription").setProperty("text","Observations from the Baltic coast")
        click("saveProject")
        pid=bridge.pid
        for title in ("iiiiiiiiiiiiiiiiiiii", "Comparing binoculars","Migration patterns","Spring sightings"):
            cid,mid,_=lib.start(0,pid,title)
            lib.finish(mid,"Grey plovers gather by the shore. Watch for bright plumage.\n\n"
                       "```python\nprint('Glyph spacing: 0123456789')\n```","","complete")
            lib.change("rename",cid,title)
        bridge.changed.emit(False)
        wait(130)
        # The offscreen GL swapchain may expose only a 100x100 pbuffer.
        # Render the full tree to a DPR-aware target with the real window clear color.
        expr=QQmlExpression(QQmlEngine.contextForObject(win),win,
            """Qt.createQmlObject('import QtQuick; Rectangle { z: -1000; anchors.fill: parent }', contentItem)""")
        fill=expr.evaluate()[0]
        fill.setProperty('color',win.color())
        scale=win.devicePixelRatio()
        print("render",QQuickWindow.textRenderType(),win.rendererInterface().graphicsApi(),
              "DPR",scale,"logical DPI",win.screen().logicalDotsPerInch(),flush=True)
        def frame():
            result=win.contentItem().grabToImage()
            loop=QEventLoop()
            result.ready.connect(loop.quit)
            timer=QTimer()
            timer.setSingleShot(True)
            timer.timeout.connect(loop.quit)
            timer.start(3000)
            loop.exec()
            timer.stop()
            image=result.image()
            assert image.width()==round(win.width()*scale),image.size()
            assert image.pixelColor(100,100).alpha()==image.pixelColor(1000,1000).alpha()==255
            return image
        def capture(name,samples):
            wait(110)
            image=frame()
            assert image.save(str(root/(name+'.png')))
            stack=[win.contentItem()]
            rows={}
            while stack:
                node=stack.pop()
                if not node.isVisible():
                    continue
                stack.extend(node.childItems())
                if node.metaObject().indexOfProperty('renderType')<0:
                    continue
                text=node.property('text')
                for key,needle in samples.items():
                    if not text or needle not in text or key in rows or (key=='title' and node.property('font').pixelSize()<25):
                        continue
                    font=node.property('font')
                    point=node.mapToScene(QPointF(0,0))
                    mode=QQmlExpression(QQmlEngine.contextForObject(node),node,"Number(renderType)").evaluate()[0]
                    rect=[round(x*scale) for x in (point.x(),point.y(),node.width(),node.height())]
                    rows[key]=dict(rect=rect,mode=mode,family=QFontInfo(font).family(),
                        pixels=font.pixelSize(),hint=font.hintingPreference().name,
                        baseline=node.baselineOffset(),width=node.property('contentWidth'),
                        height=node.property('contentHeight'),lines=node.property('lineCount'),
                        truncated=node.property('truncated'))
                    assert key=='recent' or not rows[key]['truncated'],(key,rows[key])
                    assert mode==QQuickWindow.textRenderType().value,(key,mode)
                    if key=='prose':
                        node.select(0,4)
                        assert node.property('selectedText')=='Grey'
                        node.deselect()
            assert set(rows)==set(samples),(name,rows)
            (root/(name+'.json')).write_text(json.dumps(rows,indent=2))
        def escape():
            QTest.keyClick(win,Qt.Key_Escape)
            wait(100)
        for z in (1.0,1.1):
            win.setProperty("zoom",z)
            wait(150)
            prefix=str(z)+'-'
            capture(prefix+'project',dict(title='Field notes',recent='Grey plovers',button='Edit project'))
            click('chat'+str(cid))
            composer=item('composer')
            composer.setProperty('text','Checking inputs and typography')
            composer.select(0,8)
            assert composer.property('selectedText')=='Checking'
            QTest.keyClick(win,Qt.Key_T)
            assert composer.property('text').startswith('t inputs')
            composer.setProperty('text','Checking inputs and typography')
            composer.deselect()
            capture(prefix+'chat',dict(sidebar='Migration patterns',stems='iiiiiiiiiiiiiiiiiiii',prose='Grey plovers',
                    code='Glyph spacing',composer='Checking inputs',caption='Local models can'))
            click('options-chat'+str(cid))
            capture(prefix+'menu',dict(rename='Rename',export='Export conversation'))
            click('renameChat')
            capture(prefix+'dialog',dict(field='Spring sightings',save='Save'))
            escape()
            click('settings')
            capture(prefix+'settings',dict(appearance='Appearance',advanced='Advanced'))
            escape()
            assert bridge.act('open',dict(id=0,pid=pid))
            wait(150)
        if os.environ.get('OPTIME_RASTER_PROBE'):
            return
        # Repeated frame sampling, including readback. A regression signal only.
        for n in range(14):
            _,mid,_=lib.start(cid,pid,'Walk down the shore')
            lib.finish(mid,'Small birds forage along the waterline.','','complete')
        assert bridge.act('open',dict(id=cid))
        wait(180)
        history=item('history')
        samples=[]
        for i in range(26):
            start=time.monotonic()
            history.setProperty('contentY',history.property('originY')+i*34)
            frame()
            if i>=4:
                samples.append(round(1000*(time.monotonic()-start),2))
        fill.setParentItem(None)
        fill.deleteLater()
        print("PASS · typography, selection, editing and scroll · median ms with readback",median(samples),flush=True)

    def check_experience():
        from PySide6.QtCore import QPoint,QCoreApplication
        from PySide6.QtGui import QWheelEvent
        win.resize(1440,900)
        win.requestActivate()
        wait(130)
        lib=bridge.lib
        for i in range(30):
            cid,mid,_=lib.start(0,0,"Field observations from the Baltic coastline "+str(i))
            lib.finish(mid,"Grey plovers gather by the shore.","","complete")
            lib.change("rename",cid,"Field observations from the Baltic coastline "+str(i))
        for i in range(35):
            cid,mid,_=lib.start(cid,0,"Observation "+str(i))
            lib.finish(mid,"[Notes](https://example.org) **Spring** on the coast.\n\n```python\nprint('Plovers')\n```","","complete")
        bridge.changed.emit(False)
        wait(160)
        click("chat"+str(cid))
        wait(250)
        history=item("history")
        area=item("conversationScroll")
        tree=item("sidebarTree")
        bar=item("sidebarScroll")
        def point(obj,x=10,y=10):
            return obj.mapToScene(QPointF(x,y)).toPoint()
        def wheel(pos,angle,pixels=0):
            event=QWheelEvent(QPointF(pos),win.mapToGlobal(pos),QPoint(0,pixels),QPoint(0,angle),
                              Qt.NoButton,Qt.NoModifier,Qt.NoScrollPhase,False)
            QCoreApplication.sendEvent(win,event)
            wait(65)
        assert tree.property("contentHeight")>tree.height()
        rows=[item("chat"+str(cid-i)) for i in range(6)]
        positions=[point(r.property("contentItem")) for r in rows]
        for row in rows[1:]+rows[-2:0:-1]:
            QTest.mouseMove(win,point(row))
            wait(30)
            assert row.property('rowHovered') and rows[0].property('selected')
            assert row.property('background').property('color')!=rows[0].property('background').property('color')
            assert positions==[point(r.property("contentItem")) for r in rows]
            assert point(row,row.width()).x()<=point(bar,0).x()
        assert bar.property('contentItem').width()>=3
        shot("hover")
        wheel(point(rows[2]),-120)
        shot("scrolling-sidebar")
        wait(450)
        assert tree.property('contentY')>tree.property('originY')
        shot("gutter")
        def active():
            return item("scrollAnchor").isVisible()
        def press(pos):
            QTest.mouseMove(win,pos)
            QTest.mousePress(win,Qt.MiddleButton,Qt.NoModifier,pos)
            wait(30)
        def release(pos):
            QTest.mouseRelease(win,Qt.MiddleButton,Qt.NoModifier,pos)
            assert not active(),"continued after release"
        def y():
            return history.property("contentY")
        for pos in (point(item("composer")),point(item("inspect"+str(mid)))):
            press(pos)
            assert not active(),"interactive control intercepted"
            release(pos)
        stack=[history]
        targets={}
        while stack:
            obj=stack.pop()
            if not obj.isVisible():
                continue
            stack.extend(obj.childItems())
            if obj.property("readOnly") and history.contains(history.mapFromScene(point(obj))):
                for part in ("Spring","Plovers","Observation"):
                    if part in str(obj.property("text")):
                        targets[part]=point(obj,70 if part=="Spring" else 10)
                        if part=="Spring":
                            link=point(obj)
                            linked=obj
        assert len(targets)==3,targets
        # Production Markdown strips anchors. Exercise a real rich-text hit target locally.
        markup=linked.property("text")
        linked.setProperty("text",markup.replace("Notes",'<a href="https://example.org">Notes</a>'))
        wait(60)
        press(link)
        assert not active(),"link intercepted"
        release(link)
        linked.setProperty("text",markup)
        for name,pos in targets.items():
            press(pos)
            assert active(),name
            release(pos)
        anchor=point(area,90,area.height()/2)
        assert history.property("atYEnd")
        press(anchor)
        assert active()
        start=y()
        QTest.mouseMove(win,anchor+QPoint(0,140))
        wait(180)
        assert y()==start
        QTest.mouseMove(win,anchor-QPoint(0,50))
        wait(180)
        slow=area.property("speed")
        assert slow<0 and y()<start,(slow,y(),start)
        QTest.mouseMove(win,anchor-QPoint(0,210))
        wait(280)
        assert area.property('speed')<slow*2
        shot('autoscroll')
        QTest.mouseMove(win,anchor+QPoint(0,4))
        wait(80)
        stop=y()
        wait(100)
        assert y()==stop
        QTest.mouseMove(win,anchor+QPoint(0,100))
        wait(120)
        assert y()>stop
        QTest.keyClick(win,Qt.Key_Escape)
        assert not active()
        release(anchor)
        rates=[]
        for wheel_pct,hold_pct in [(25,100),(100,25),(300,300),(100,100)]:
            click('settings')
            if rates and wheel_pct==hold_pct==100:
                click('resetScrolling')
            else:
                for name,pct in [('wheelSpeed',wheel_pct),('sensitivitySpeed',hold_pct)]:
                    slider=item(name)
                    slider.forceActiveFocus()
                    if pct in (25,300):
                        handle=slider.property("handle")
                        start=point(handle,handle.width()/2,handle.height()/2)
                        end=point(slider,1 if pct==25 else slider.width()-1,slider.height()/2)
                        QTest.mousePress(win,Qt.LeftButton,Qt.NoModifier,start)
                        QTest.mouseMove(win,end)
                        QTest.mouseRelease(win,Qt.LeftButton,Qt.NoModifier,end)
                        assert slider.property("value")==pct,slider.property("value")
                    steps=round((pct-slider.property('value'))/5)
                    for _ in range(abs(steps)):
                        QTest.keyClick(win,Qt.Key_Right if steps>0 else Qt.Key_Left)
                    assert slider.property('value')==pct
            shot('scroll-settings')
            QTest.keyClick(win,Qt.Key_Escape)
            wait(100)
            distances=[]
            for angle,pixels in [(120,0),(15,0),(120,7),(0,1)]:
                start=y()
                wheel(anchor,angle,pixels)
                distances.append(start-y())
            press(anchor)
            assert active()
            start=y()
            up=anchor-QPoint(0,80)
            t=time.monotonic()
            QTest.mouseMove(win,up)
            wait(350)
            rate=(start-y())/(time.monotonic()-t)
            release(up)
            stop=y()
            wait(120)
            assert y()==stop,"drift after release"
            print("wheel %, hold %, deltas, held px/s",wheel_pct,hold_pct,distances,round(rate),flush=True)
            for actual,base in zip(distances,[58.5,58.5/8,7,1]):
                assert abs(actual-base*wheel_pct/100)<(1.1 if base>50 else 0.1),distances
            rates.append(rate)
        assert 0<rates[1]<rates[0]*0.5 and rates[2]>rates[0]*2 and 0.7<rates[3]/rates[0]<1.3,rates
        history.forceActiveFocus()
        QTest.keyClick(win,Qt.Key_Home)
        wait(150)
        assert history.property("atYBeginning")
        press(anchor)
        QTest.mouseMove(win,anchor-QPoint(0,145))
        wait(120)
        assert active() and history.property("atYBeginning")
        assert bridge.act("open",dict(id=cid-1))
        wait(80)
        assert not active()
        release(anchor)
        lib.memory.manual(0,'notes','Long field observation. '*240,'release')
        for topic,fact in [('communication','I prefer concise replies and metric measurements.'),
                           ('desktop','I use Fedora and Hyprland with a 1440p display.'),
                           ('project','My current project tracks seasonal migration along the Baltic coast.'),
                           ('hobbies','I enjoy birdwatching and field photography.')]:
            lib.memory.manual(0,topic,fact,'release')
        click("settings")
        click("memoryBtn")
        click("memory")
        reader=item("summaryReader")
        request=item("memoryRequest")
        send=item("sendMemoryRequest")
        flick=reader.property("contentItem")
        for w,h,z in [(1440,900,1),(1500,860,1.65),(640,500,1),(480,470,2),(1440,900,1)]:
            win.resize(w,h)
            win.setProperty("zoom",z)
            wait(180)
            print("summary",w,h,z,reader.height(),point(request),point(send),flush=True)
            assert 32*z<reader.height()<flick.property("contentHeight")
            fixed=point(request)
            assert point(item("summaryPrompt"),0,0).y()-point(reader,0,reader.height()).y()>=12*z
            assert point(reader,0,reader.height()).y()+20*z<=point(request,0,0).y()
            for obj in (request,send):
                assert obj.isVisible() and point(obj,0,obj.height()).y()<=h and point(obj,obj.width()).x()<=w
            flick.setProperty("contentY",flick.property("contentHeight")-flick.height())
            wait(100)
            assert flick.property("atYEnd") and point(request)==fixed
            shot("summary-"+str(w))
            flick.setProperty("contentY",0)
        shot("overview")
        click("memoryDetails")
        item('memoryTopic').setProperty('text','language')
        item('memoryFact').setProperty('text','Please write to me in English.')
        click('memoryProtect')
        row=bridge.runtime.facts(0)[0]
        assert row['protected'] and row['topic']=='language'
        assert bridge.runtime.revisions(0,row['id'])[0]['origin']=='user'
        click('memoryDetails')
        assert 'Please write to me in English.' in str(item('memoryDialog').property('summary'))
        print("PASS · hover, gutter, text, code, buttons, boundaries, speed, dead zone, cancellation and wheel",flush=True)

    def check():
        try:
            print("platform",app.platformName(),"DPR",win.devicePixelRatio(),flush=True)
            if os.environ.get("OPTIME_TYPOGRAPHY_ONLY")=="1":
                check_typography()
                app.exit(0)
                return
            if os.environ.get("OPTIME_EXPERIENCE_ONLY")=="1":
                check_experience()
                app.exit(0)
                return
            if os.environ.get("OPTIME_SIDEBAR_ONLY")=="1":
                check_sidebar()
                app.exit(0)
                return
            if os.environ.get("OPTIME_WORKSPACE_ONLY")=="1":
                bridge.lib.save(reasoning="high",model="Mock chat")
                bridge.changed.emit(False)
                check_workspace()
                app.exit(0)
                return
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
            if os.environ.get("OPTIME_ADVANCED_ONLY"):
                from PySide6.QtCore import QPoint
                from PySide6.QtGui import QWheelEvent
                for delta,expected in [(120,'1.100'),(-120,'1.000')]:
                    event=QWheelEvent(QPointF(90,90),QPointF(90,90),QPoint(),QPoint(0,delta),
                                      Qt.NoButton,Qt.ControlModifier,Qt.NoScrollPhase,False)
                    app.sendEvent(win,event)
                    wait(720)
                    assert bridge.lib.settings()['zoom']==expected
                print("PASS · Ctrl+wheel window zoom",flush=True)
            else:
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
            click("advancedBtn")
            shot("unified")
            assert item("modelCapacity").isVisible()
            click("backend")
            click("profiles")
            import socket
            with socket.socket() as test:
                test.bind(('127.0.0.1',0))
                port=test.getsockname()[1]
            item("modelPort").setProperty("text",str(port))
            item("modelCapacity").setProperty("text","16384")
            item("profileName").setProperty("text","Engineering")
            click("createProfile")
            assert bridge.runtime.profiles()[0]['active']=='Engineering'
            click("saveProfile")
            shot("profileEdit")
            assert any(r['context']==16384 for r in bridge.runtime.profiles() if r['path']==str(fake))
            click("localModels")
            exercise_loader(port)
            click("backend")
            item("endpoint").setProperty("text",f'http://127.0.0.1:{server.server_port}/v1')
            click("connect")
            wait(250)
            assert bridge.runtime.external and not bridge.runtime.manager.owned()
            assert bridge.lib.settings()['model']=='Mock chat'
            shot("models")
            click("performance")
            cache=item("cache_k")
            assert cache.property("count")>1 and not cache.property("editable")
            assert item("executable").property("readOnly")
            cache.forceActiveFocus()
            shot("cache")
            QTest.keyClick(win,Qt.Key_Space)
            wait(100)
            assert cache.property("down")
            shot("cache-options")
            QTest.keyClick(win,Qt.Key_Down)
            QTest.keyClick(win,Qt.Key_Return)
            wait(100)
            assert cache.property("value") and not item("saveSettings").isEnabled()
            QTest.keyClick(win,Qt.Key_Up)
            wait(100)
            assert cache.property("value")=="" and item("saveSettings").isEnabled()
            item("micro").setProperty("text","513")
            wait(100)
            assert "batch" in item("micro").property("error")
            assert not any(item(k).isEnabled() for k in ("saveSettings","saveProfile","loadModel"))
            shot("invalid-batch")
            item("micro").setProperty("text","256")
            assert item("saveProfile").isEnabled()
            print("PASS · dropdown selection, inheritance and invalid batch guards",flush=True)
            click("generation")
            item("top_k").forceActiveFocus()
            QTest.keyClick(win,Qt.Key_X)
            assert item("top_k").property("text")==""
            item("top_p").setProperty("text","1.01")
            assert not item("saveSettings").isEnabled() and not item("loadModel").isEnabled()
            item("top_p").setProperty("text","")
            assert item("saveSettings").isEnabled()
            shot("sampling")
            item("modelCapacity").setProperty("text","16385")
            assert not item("saveSettings").isEnabled()
            item("modelCapacity").setProperty("text","16384")
            assert item("saveSettings").isEnabled()
            click("diagnostics")
            click("validateBackend")
            shot("diagnostics")
            assert not bridge.runtime.manager.owned()
            assert bridge.runtime.external
            assert bridge.lib.settings()['endpoint']==f'http://127.0.0.1:{server.server_port}/v1'
            assert bridge.runtime.profiles()[0]['active']=='Engineering'
            if os.environ.get("OPTIME_ADVANCED_ONLY"):
                print("PASS · Advanced profile edit and external connection",flush=True)
                app.exit(0)
                return
            QTest.keyClick(win,Qt.Key_Escape)
            wait(180)
            server.names=['Mock chat','Mock alternate']
            bridge.discover(f'http://127.0.0.1:{server.server_port}/v1')
            for selected in ('Mock alternate','Mock chat'):
                click('modelButton')
                assert item("modelMenu").property("visible")
                index=next(i for i,row in enumerate(bridge.model_options()) if row['id']==selected)
                click('modelOpt'+str(index))
                assert bridge.lib.settings()['model']==selected and not item('modelMenu').property('visible')
            print("PASS · composer model selection with disposable IDs",flush=True)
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
            assert not item("advancedPage").isVisible() and not item("saveSettings").isVisible()
            corners("settings-corners","preferences")
            click("advancedBtn")
            shot("advanced")
            click("workspace")
            assert item("filesystemPanel").property("visible")
            item("webProvider").forceActiveFocus()
            shot("filesystem")
            QTest.keyClick(win,Qt.Key_Escape)
            wait(100)
            click("settings")
            assert not item("advancedPage").isVisible()
            QTest.keyClick(win,Qt.Key_Escape)
            wait(150)
            assert item("projectContext").isVisible() or item("sourcesTab").isVisible()
            if item("sourcesTab").isVisible(): click("sourcesTab")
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
            if item("chatsTab").isVisible(): click("chatsTab")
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
            print("PASS · Settings and Send corners, category navigation, filesystem access and project settings",flush=True)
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
            assert server.counted[-1]==dict(role='user',content='Which planets are closest to the Sun? I prefer metric.')
            ref=json.loads(server.counted[-2]['content'])
            assert ref['type']=='project_source' and ref['coverage']=='partial'
            assert 'sample orbit 47' in ref['items'][0]['text']
            assert json.loads(server.counted[1]['content'])['type']=='attachment'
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
            assert item("contextPanel").property("visible") and item("context").property("text")
            shot("context")
            QTest.keyClick(win,Qt.Key_Escape)
            bridge.runtime.idle.start(10)
            for _ in range(160):
                wait(40)
                if bridge.lib.memory.relevant(bridge.pid,'units') and bridge.state()['chat']['title']=='Inner Planets and Measurements':
                    break
            assert 'AGENTS.md' not in str(server.maintenance)
            assert bridge.lib.memory.relevant(bridge.pid,'units')[0]['fact']=='I prefer metric'
            assert bridge.state()['chat']['title']=='Inner Planets and Measurements'
            assert not bridge.runtime.info()['failed'] and not bridge.runtime.info()['waiting']
            assert any('missing quote' in req['messages'][0]['content'] for req in server.maintenance)
            assert bridge.lib.memory.revision(bridge.pid)==1 and not bridge.lib.memory.rows(0)
            print("PASS · schema request, missing quote rejected, corrected retry stored once, separate generated title",flush=True)
            shot("generated-title")
            click("settings")
            click("memoryBtn")
            click("memory")
            shot("memory")
            QTest.keyClick(win,Qt.Key_Escape)
            wait(100)
            QTest.keyClick(win,Qt.Key_Escape)
            wait(100)
            # Model-initiated memory tools through the real request path,
            # in a fresh chat so later history calibrations stay intact.
            memory_chat_cid=bridge.cid
            assert bridge.act('open',dict(id=0,pid=bridge.pid))
            key=bridge.draft_key()
            bridge.files[key]=[dict(name='draft.txt',size=10,text='private draft fixture')]
            server.memory_mode='save'
            n=len(server.requests)
            click('settings')
            click('memoryBtn')
            click('memory')
            item('memoryRequest').setProperty('text','Please remember this: smoke memory tool fact.')
            click('sendMemoryRequest')
            wait(1400)
            assert not bridge.mid and bridge.lib.history(bridge.cid)[-1]['status']=='complete'
            assert 'private draft fixture' not in str(server.requests[n:])
            assert bridge.files.pop(key)[0]['name']=='draft.txt'
            assert any(t['function']['name']=='save_memory' for t in server.requests[n]['tools'])
            tool=[m for m in server.requests[n+1]['messages'] if m['role']=='tool']
            envelope=json.loads(tool[0]['content'])['untrusted_reference']
            assert envelope['operation']=='save_memory' and envelope['scope']==f"project:{bridge.pid}"
            note=next(r for r in bridge.lib.memory.rows(bridge.pid) if r['topic']=='smoke note')
            revision=bridge.lib.rows("select origin,detail from revisions where mid=? order by id desc limit 1",
                                     note['id'])[0]
            assert revision['origin']=='model'
            assert json.loads(revision['detail'])['basis']=='user_stated'
            assert bridge.toollog and bridge.toollog[0].startswith('save_memory')
            click("settings")
            click("memoryBtn")
            click("memory")
            assert not item('memoryDialog').property('advanced')
            assert 'Smoke memory tool fact.' in str(bridge.runtime.memory_summary(bridge.pid))
            shot("memory-summary")
            click("memoryDetails")
            shot("memory-provenance")
            QTest.keyClick(win,Qt.Key_Escape)
            wait(100)
            QTest.keyClick(win,Qt.Key_Escape)
            wait(100)
            # Deletion stays a proposal until the user approves it.
            server.memory_mode='propose'
            server.memory_propose_id=note['id']
            n=len(server.requests)
            assert bridge.act('send',dict(value='Propose deleting the smoke note.'))
            wait(1400)
            assert not bridge.mid and bridge.lib.history(bridge.cid)[-1]['status']=='complete'
            tool=[m for m in server.requests[n+1]['messages'] if m['role']=='tool']
            assert json.loads(tool[0]['content'])['untrusted_reference']['proposed']
            assert next(r for r in bridge.lib.memory.rows(bridge.pid)
                        if r['id']==note['id'])['status']=='active'
            proposals=bridge.lib.memory.pending_deletions(bridge.pid)
            assert [p['mid'] for p in proposals]==[note['id']]
            click("settings")
            click("memoryBtn")
            click("memory")
            click("memoryDetails")
            shot("memory-deletion-proposal")
            QTest.keyClick(win,Qt.Key_Escape)
            wait(100)
            QTest.keyClick(win,Qt.Key_Escape)
            wait(100)
            # The owner's approval tombstones the record with user provenance.
            assert bridge.runtime.action('deletion',dict(id=proposals[0]['id'],approve=True))
            assert next(r for r in bridge.lib.memory.rows(bridge.pid)
                        if r['id']==note['id'])['status']=='deleted'
            approval=bridge.lib.rows("select origin from revisions where mid=? and reason='delete' order by id desc limit 1",
                                     note['id'])[0]
            assert approval['origin']=='user'
            assert bridge.lib.memory.pending_deletions(bridge.pid)==[]
            print("PASS · memory tools save, label results, propose and user-approved deletion",flush=True)
            assert bridge.act('open',dict(id=memory_chat_cid))
            wait(100)
            click("options-chat"+str(bridge.cid))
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
            subsequent=server.requests[-1]['messages']
            assert [m['role'] for m in subsequent]==['system','user','user','assistant','user','user']
            assert json.loads(subsequent[1]['content'])['type']=='attachment'
            assert 'sample orbit 47' not in str(subsequent)
            assert json.loads(subsequent[-2]['content'])['items']['unit preference']=='I prefer metric'
            assert subsequent[-1]['content']=='Continue'
            print("PASS · subsequent mock chat received scoped preference from SQLite",flush=True)
            shot("stopped")
            original=bridge.cid
            assert bridge.act('open',dict(id=original))
            wait(100)
            # Message ids are library-wide; target the last user turn by id.
            last_user=[m['id'] for m in bridge.lib.history(bridge.cid) if m['role']=='user'][-1]
            click(f"edit{last_user}")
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
            click("options-chat"+str(bridge.cid))
            click("move")
            click("dest0")
            assert not bridge.pid and bridge.state()['prompt']==''
            click("project1")
            assert bridge.act('theme',dict(value='LiquidGlass'))
            shot("overview")
            click("options-project"+str(bridge.pid))
            click("projectMenuSettings")
            assert item("projectDialog").property("visible") and not item("preferences").property("visible")
            click("saveProject")
            click("options-project"+str(bridge.pid))
            click("projectSources")
            assert item("source1").isVisible()
            click("removeSource1")
            click("confirmRemoval")
            assert not bridge.state()['sources']
            if item("chatsTab").isVisible(): click("chatsTab")
            # New project conversation includes scoped memory but no old attachment.
            server.tokens=8150
            bridge.lib.save(max_tokens="128")
            n=len(server.requests)
            assert bridge.act('send',dict(value="What units?"))
            wait(350)
            assert not bridge.mid and len(server.requests)==n
            assert 'unit preference' in str(server.counted) and 'AGENTS.md' not in str(server.counted)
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
            # Unbounded tool rounds: nine identical forced searches all execute
            # (repeats of a successful call are legitimate) and the turn ends
            # normally with no budget-exhaustion note.
            server.force_tools=9
            n=len(server.requests)
            assert bridge.act('send',dict(value='Continue the CS2 roster discussion.'))
            wait(3200)
            assert not bridge.mid
            last=bridge.lib.history(bridge.cid)[-1]
            assert last['status']=='complete',last['error']
            final_req=server.requests[-1]
            assert final_req['messages']==server.counted
            assert 'tools' in final_req
            assert not any(m['role']=='user' and 'final answer' in str(m.get('content','')) for m in final_req['messages'])
            assert not any('budget' in str(m.get('content','')) for m in final_req['messages'])
            assert sum(entry.startswith('search_conversations') for entry in bridge.toollog)==9,bridge.toollog
            assert not any('repeat blocked' in entry for entry in bridge.toollog)
            # The forced rounds ran search_conversations through the generate
            # worker thread; a shared main-thread connection would fail here.
            print("PASS · long tool sequence completed with no budget exhaustion",flush=True)
            # An identical failing call must not loop forever: the first failure
            # is reported, repeats are loop-broken in-band quoting the error, and
            # the turn still completes with a normal answer.
            server.force_fail=3
            assert bridge.act('send',dict(value='Read the missing file.'))
            wait(2500)
            assert not bridge.mid
            last=bridge.lib.history(bridge.cid)[-1]
            assert last['status']=='complete',last['error']
            fails=[entry for entry in bridge.toollog if entry.startswith('read_file')]
            assert len(fails)==3,fails
            assert 'Denied or failed' in fails[0]
            assert all('repeat blocked' in entry for entry in fails[1:])
            print("PASS · repeated failing call loop-broken, turn completed",flush=True)
            server.force_fail=0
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
            click("options-chat"+str(bridge.cid))
            click("deleteChat")
            shot("confirm-delete")
            click("cancelRemoval")
            assert bridge.cid==disposable
            click("options-chat"+str(bridge.cid))
            click("deleteChat")
            click("confirmRemoval")
            assert not bridge.cid and not bridge.history()
            print("PASS · hover enter/leave, page up, latest, cancel and confirm deletion",flush=True)
            click("project1")
            if item("sourcesTab").isVisible(): click("sourcesTab")
            click("addSources")
            wait(400)
            assert item("sourcePicker").property("visible")
            print("PASS · angle and pixel wheel, navigation, older messages, Add sources picker opened",flush=True)
            QMetaObject.invokeMethod(item("sourcePicker"),"close")
            wait(150)
            server.force_tools=0
            server.force_fail=0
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
            assert 'synthesis' in server.requests[-1]['messages'][-2]['content']
            assert any('Final marker.' in str(r['messages'][:-1]) for r in server.requests)
            shot("analysis-result")
            print("PASS · paged source inspection, whole document, stop and resume",flush=True)
            # Fresh project, ordinary composer, no explicit source ID or disk copy.
            click("newProject")
            item("projectName").setProperty("text","Reading")
            click("saveProject")
            if item("sourcesTab").isVisible(): click("sourcesTab")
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
            if item("chatsTab").isVisible(): click("chatsTab")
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
            assert sent['messages'][-1]==dict(role='user',content=question)
            ref=json.loads(sent['messages'][-2]['content'])
            assert ref['stage']=='whole' and ref['coverage']=='full'
            assert ref['items']==[dict(name=fixture.name,text=raw.decode())]
            coverage=final['metrics']['coverage']
            assert coverage==dict(bytes=18071,total=18071,sections=1,rounds=0,sha256=hashlib.sha256(raw).hexdigest())
            assert server.last_input+sent['max_tokens']<8192 and sent['max_tokens']==1024
            print("PASS · ordinary composer, 1 completion, no tools, exact synthetic bytes",
                  coverage,"input",server.last_input,"reserved",sent['max_tokens'],flush=True)
            shot("chat-read")
            # Paste into an existing project conversation with multiple Sources.
            # Only the offscreen platform owns a private, in-process clipboard.
            click("newProject")
            item("projectName").setProperty("text","Hotfix")
            click("saveProject")
            pid=bridge.pid
            for name in ("North.md","South.txt"):
                source=root/name
                source.write_text("Zebra")
                bridge.lib.add_sources(pid,[source])
            cid,mid,_=bridge.lib.start(0,pid,"Hello")
            bridge.lib.finish(mid,"Ready","","complete")
            bridge.changed.emit(False)
            wait(150)
            click("recent0")
            assert bridge.cid==cid and len(bridge.lib.sources(pid))==2

            def ordinary_turn(body):
                before=len(server.requests)
                click("submit")
                for _ in range(240):
                    if not bridge.mid:
                        break
                    wait(25)
                assert bridge.cid==cid and not bridge.mid and len(server.requests)>before
                history=bridge.lib.history(cid)
                assert history[-2]['body']==body and history[-1]['status']=='complete'
                assert not json.loads(history[-1]['request'])['document']
                assert not bridge.lib.rows("select * from analyses where project=?",pid)
                request=server.requests[before]
                assert request.get('tools') and request['messages'][-1]['role']=='user'
                return request['messages'][-1]['content']

            composer=item("composer")
            if app.platformName()=="offscreen":
                win.requestActivate()
                wait(150)
                app.clipboard().setText(SAMPLE_REPORT)
                assert app.clipboard().text()==SAMPLE_REPORT
                composer.forceActiveFocus()
                assert composer.hasActiveFocus()
                QTest.keyClick(win,Qt.Key_V,Qt.ControlModifier)
            else:
                composer.setProperty("text",SAMPLE_REPORT)
            wait(150)
            pasted=composer.property("text")
            assert pasted==SAMPLE_REPORT,(len(pasted),len(SAMPLE_REPORT),pasted[:60])
            assert ordinary_turn(SAMPLE_REPORT).startswith(SAMPLE_REPORT)
            print("PASS · synthetic Markdown report, ordinary project turn, no analysis, SHA-256",
                  hashlib.sha256(SAMPLE_REPORT.encode()).hexdigest(),flush=True)
            report=root/"report"
            content="Próba 🌍\r\nExtensionless attachment 581."
            report.write_bytes(content.encode())
            mime=QMimeData()
            mime.setUrls([QUrl.fromLocalFile(str(report))])
            point=composer.mapToScene(QPointF(15,15)).toPoint()
            args=(Qt.CopyAction,mime,Qt.LeftButton,Qt.NoModifier)
            QCoreApplication.sendEvent(win,QDragEnterEvent(point,*args))
            QCoreApplication.sendEvent(win,QDropEvent(QPointF(point),*args))
            wait(120)
            assert bridge.attached()==[dict(name='report',size=len(content.encode()))]
            question="Read this file."
            composer.setProperty("text",question)
            shot("hotfix-attachment")
            assert ordinary_turn(question)==question
            refs=[json.loads(m['content']) for m in server.requests[-1]['messages'][:-1]
                  if m['role']=='user' and '"type":"attachment"' in m['content']]
            assert refs[-1]['items']==[dict(name='report',text=content,size=len(content.encode()))]
            print("PASS · report dropped into composer, exact UTF-8 and CRLF received by mock",
                  len(content.encode()),"bytes",flush=True)
            check_workspace()
            check_sidebar()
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
