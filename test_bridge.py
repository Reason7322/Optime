import os
import tempfile
import unittest
from pathlib import Path

os.environ['QT_QPA_PLATFORM']='offscreen'
from PySide6.QtGui import QGuiApplication
from PySide6.QtCore import QEvent, Qt
from library import Library
from bridge import Bridge
import appearance


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.lib=Library(self.root)
        self.addCleanup(lambda:self.lib.close())
        self.api=Bridge(self.lib,self.root/'themes')

    def test_summary_is_scoped_read_only_and_preserves_evidence(self):
        import memory
        runtime=self.api.runtime
        pid=self.lib.project(0,'Test','')
        self.lib.memory.manual(0,'language','I prefer English','protect')
        self.lib.memory.manual(pid,'desktop','Fedora 45','release')
        self.lib.memory.manual(pid,'retired','old','delete')
        with self.lib.db:
            memory.write_record(self.lib,pid,'maybe','unconfirmed','uncertain',False,None,'set')
            mid=memory.write_record(self.lib,pid,'game','May enjoy strategy games','active',
                                    False,None,'set','model',dict(basis='inferred'))
        memory.MemoryTools(self.lib,pid).execute('rename_memory',dict(id=mid,topic='games'),[])
        fixture=self.root/'profile.md'
        fixture.write_text('# Identity\nEnjoys music\n# Operations\nprivate instructions')
        self.api.context.data['instructions']=[dict(identity=True,path=str(fixture))]
        changes=self.lib.db.total_changes
        summary=runtime.memory_summary(pid)
        self.assertEqual(summary['sections'],[
            dict(title='Linux & hardware',body='desktop — Fedora 45'),
            dict(title='Assistant interpretations',body='May enjoy strategy games')])
        self.assertGreater(summary['updated'],0)
        self.assertEqual(runtime.memory_summary(0)['sections'],[
            dict(title='Preferences & communication',body='I prefer English'),
            dict(title='From your profile',body='Identity\nEnjoys music')])
        self.assertEqual(runtime.memory_summary(pid),summary)
        self.assertEqual(self.lib.db.total_changes,changes)
        before=runtime.memory_revision(pid)
        self.lib.memory.manual(pid,'desktop','Fedora 46','protect')
        self.assertGreater(runtime.memory_revision(pid),before)
        self.assertIn('Fedora 46',str(runtime.memory_summary(pid)))
        self.assertEqual(runtime.facts(pid)[0]['origin'],'user')

    def test_sidebar(self):
        l=self.lib
        a=self.api
        p=l.project(0,'Test','')
        for n in range(24):
            c,m,_=l.start(0,p,str(n))
            l.finish(m,'buried' if n==0 else 'ok','','complete')
        a.act('open',dict(id=c))
        count=lambda:sum(r['kind']=='chat' for r in a.state()['nav'])
        self.assertEqual(count(),10)
        for action,want in [('more',20),('more',24),('less',10),('expand',0)]:
            self.assertTrue(a.act(action,dict(id=p,value=False)))
            self.assertEqual(count(),want)
            self.assertEqual(a.cid,c)
        a.act('search',dict(value='buried'))
        self.assertEqual(count(),1)
        self.assertEqual(a.state()['nav'][0]['id'],1)
        self.assertEqual(a.state()['nav'][0]['title'],'New chat')
        self.assertEqual(a.cid,c)

    def test_long_restart(self):
        l=self.lib
        p=l.project(0,'Personal','Original')
        c=0
        for n in range(100):
            c,m,_=l.start(c,p,str(n))
            l.finish(m,'ok','','complete')
        l.change('expand',p,False)
        l.save(theme='Light',model='chosen')
        l.close()
        self.lib=Library(self.root)
        a=Bridge(self.lib,self.root/'themes')
        a.act('open',dict(id=c))
        self.assertEqual(len(a.history()),60)
        a.act('older',{})
        self.assertEqual(len(a.history()),120)
        self.assertFalse(a.state()['project']['expanded'])
        self.assertEqual(a.state()['cfg']['theme'],'Light')
        _,_,payload=self.lib.start(c,0,'again')
        self.assertEqual(payload['model'],'chosen')
        self.assertEqual(payload['messages'][0]['content'],'Original')
        self.assertEqual(len(payload['messages']),202)

    def test_partial_save_error(self):
        a=self.api
        a.cid,a.mid,_=self.lib.start(0,0,'hello')
        self.lib.run('pragma query_only=on')
        a.receive('unsaved','thinking','DONE')
        self.assertTrue(a.pending)
        self.assertEqual(a.body,'unsaved')
        self.lib.run('pragma query_only=off')
        self.assertTrue(a.act('retry',{}))
        self.assertFalse(a.pending)
        self.assertEqual(a.history()[-1]['body'],'unsaved')

    def test_theme_and_passive_markdown(self):
        a=self.api
        (a.theme_dir/'bad.json').write_text('{"size":2000}')
        a.act('theme',dict(value='bad'))
        self.assertEqual(a.state()['cfg']['theme'],'Dark')
        self.assertIn('bad.json',a.state()['themeErrors'])
        blocks=appearance.blocks('![remote](https://example.invalid/x) [link](file:///a)\n\n'
            '<img src="file:///x">\n```py\nprint(32)\n```',appearance.DARK)
        self.assertNotIn('<img',blocks[0]['markup'])
        self.assertNotIn('href=',blocks[0]['markup'])
        self.assertEqual(blocks[1]['raw'],'print(32)\n')
        self.assertIn(appearance.DARK['keyword'],blocks[1]['markup'])
        self.assertTrue(a.act('copy',dict(value=blocks[1]['raw'])))
        self.assertEqual(self.app.clipboard().text(),'print(32)\n')

    def test_ctrl_wheel_zoom_filter(self):
        a=self.api
        seen=[]
        a.zoomRequested.connect(seen.append)
        class Wheel:
            def __init__(self,delta,ctrl): self.d=delta; self.c=ctrl
            def type(self): return QEvent.Type.Wheel
            def angleDelta(self):
                class P:
                    def y(inner): return self.d
                return P()
            def modifiers(self): return self.c
        # Ctrl+wheel up/down zoom; plain wheel is left to normal scrolling.
        self.assertTrue(a.eventFilter(None,Wheel(120,Qt.ControlModifier)))
        self.assertTrue(a.eventFilter(None,Wheel(-120,Qt.ControlModifier)))
        self.assertFalse(a.eventFilter(None,Wheel(120,Qt.NoModifier)))
        self.assertEqual(seen,[1,-1])

    def test_zoom_persisted_and_bounded(self):
        a=self.api
        self.assertTrue(a.act('zoom',dict(value='1.25')))
        self.assertEqual(self.lib.settings()['zoom'],'1.250')
        self.assertTrue(a.act('zoom',dict(value='0.75')))
        self.assertEqual(self.lib.settings()['zoom'],'0.750')
        self.assertFalse(a.act('zoom',dict(value='0.5')))
        self.assertFalse(a.act('zoom',dict(value='2.5')))
        self.assertFalse(a.act('zoom',dict(value='abc')))
        self.assertEqual(self.lib.settings()['zoom'],'0.750')

    def test_font_order_theme_overrides_and_glass_fallback(self):
        from unittest.mock import patch
        # Bundled Plex wins when present; otherwise the first installed
        # sans/mono family; empty database falls back to generic monospace.
        with patch.object(appearance.QFontDatabase,'families',
                          return_value=['IBM Plex Mono','DejaVu Sans','IBM Plex Sans']):
            self.assertEqual(appearance.preferred_font().families(),['IBM Plex Sans'])
            self.assertEqual(appearance.preferred_mono().families(),['IBM Plex Mono'])
        with patch.object(appearance.QFontDatabase,'families',
                          return_value=['Cantarell','JetBrains Mono']):
            self.assertEqual(appearance.preferred_font().families(),['Cantarell'])
            self.assertEqual(appearance.preferred_mono().families(),['JetBrains Mono'])
        with patch.object(appearance.QFontDatabase,'families',return_value=[]):
            self.assertEqual(appearance.preferred_font().families(),['monospace'])
            self.assertEqual(appearance.preferred_mono().families(),['monospace'])
        a=self.api
        (a.theme_dir/'Type.json').write_text('{"font":"Sans Serif","mono":"Consolas"}')
        self.assertTrue(a.act('theme',dict(value='Type')))
        self.assertEqual(a.state()['palette']['font'],'Sans Serif')
        self.assertEqual(a.state()['palette']['mono'],'Consolas')
        self.assertTrue(a.act('theme',dict(value='LiquidGlass')))
        self.lib.close()
        self.lib=Library(self.root)
        b=Bridge(self.lib,a.theme_dir)
        self.assertEqual(b.state()['cfg']['theme'],'LiquidGlass')
        self.assertFalse(b.state()['glass'])
        self.assertEqual(b.state()['palette'],b.palettes['Dark'])

    def test_activity_signal_tracks_real_stages(self):
        import time
        import contextfiles
        from unittest.mock import patch
        a=self.api
        p=self.lib.project(0,'Activity','')
        a.context=contextfiles.ContextFiles(self.root,home=self.root)
        a.context.data=dict(roots=[],instructions=[])
        self.lib.save(endpoint='http://127.0.0.1:9/v1',model='Mock')
        seen=[]
        a.activity.connect(lambda phase,detail: seen.append((phase,detail)))
        def stream(url,payload,cancel,observe,calls=None):
            yield '','planning'
            yield 'hello',''
        stats=dict(capacity=1000,source='manual',input=10,exact=True,reserve=5,warnings='75,90,95')
        with patch('metrics.preflight',return_value=stats):
            with patch('client.stream',stream):
                self.assertTrue(a.act('send',dict(value='hi')))
                for _ in range(600):
                    QGuiApplication.processEvents()
                    if not a.mid:
                        break
                    time.sleep(.005)
        self.assertEqual(a.mid,0)
        self.assertEqual([phase for phase,_ in seen],
                         ['preparing','processing','generating','generating',''])
        self.assertEqual(seen[2],('generating','Thinking'))
        self.assertEqual(seen[3],('generating','Generating response'))
        self.assertEqual(seen[-1],('',''))

    def test_delete_while_open_or_busy(self):
        a=self.api
        p=self.lib.project(0,'Test','')
        a.cid,a.mid,_=self.lib.start(0,p,'keep until stopped')
        a.pid=p
        cid=a.cid
        self.assertFalse(a.act('deleteChat',dict(id=cid)))
        a.receive('partial','','DONE')
        other,mid,_=self.lib.start(0,0,'other')
        self.lib.finish(mid,'reply','','complete')
        self.assertTrue(a.act('deleteChat',dict(id=other)))
        self.assertEqual(a.cid,cid)
        self.assertTrue(a.act('deleteChat',dict(id=cid)))
        self.assertEqual((a.cid,a.pid,a.history()),(0,p,[]))
