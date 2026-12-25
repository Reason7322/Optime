"""Disposable profiles and request/launch boundaries. No weights or real servers."""
import json
import os
from PySide6.QtGui import QGuiApplication
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bridge import Bridge
import inference
from library import Library
import models


class AdvancedTests(unittest.TestCase):
    def setUp(self):
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        self.app=QGuiApplication.instance() or QGuiApplication([])
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.file=self.root/'Model with spaces.gguf'
        self.file.touch()
        self.lib=Library(self.root)
        self.addCleanup(lambda:self.lib.close())
        self.runtime=Bridge(self.lib,self.root/'themes').runtime
        self.cfg=dict(models.profile(self.file),reasoning=True,port=8082,context=393216,moe=23)

    def current(self):
        return next(p for p in self.runtime.profiles() if p['path']==str(self.file))

    def test_lazy_migration_and_lifecycle(self):
        old=json.dumps(self.cfg)
        with self.lib.db:
            self.lib.run('insert into profiles values(?,?)',(str(self.file),old))
        original=self.current()
        self.assertEqual(self.lib.one('select config from profiles')[0],old)
        self.assertEqual(original['cache_v'],'q4_0')
        rt=self.runtime
        updated=dict(original,context=8192,generation={'temperature':'0.5','top_k':'12'})
        with patch.object(rt.manager,'start') as start, patch.object(rt.manager,'unload') as stop:
            rt.preset('create',updated,'Chat')
            rt.preset('rename',updated,'Games')
            rt.preset('duplicate',updated,'Copy')
            rt.preset('save',dict(updated,gpu=2))
            self.assertEqual(self.current()['gpu'],2)
            rt.preset('select',updated,'Games')
            self.assertEqual(self.current()['gpu'],99)
            with self.assertRaises(ValueError):
                rt.preset('rename',updated,'Default')
            start.assert_not_called()
            stop.assert_not_called()
        self.lib.close()
        self.lib=Library(self.root)
        self.runtime=Bridge(self.lib,self.root/'themes').runtime
        cfg=self.current()
        self.assertEqual(cfg['active'],'Games')
        self.assertEqual(cfg['generation'],updated['generation'])
        self.runtime.preset('delete',updated)
        self.runtime.preset('select',updated,'Default')
        self.assertEqual(models.command(self.current()),models.command(self.cfg))
        self.assertEqual(set(self.current()['presets']),{'Default','Copy'})

    def test_swift_and_custom(self):
        args=models.command(self.cfg)
        self.assertEqual(args[1:],['-m',str(self.file),'--load-mode','mmap','--lazy-mode','on',
            '-ngl','99','-c','393216','-fa','on','-b','512','-ub','256','-np','1','-t','6',
            '-tb','6','--jinja','--host','127.0.0.1','--port','8082','--n-cpu-moe','23',
            '-ot','per_layer_token_embd=CPU','--cache-type-k','q4_0','--cache-type-v','q4_0',
            '--reasoning','on','--temp','1.0','--top-p','0.95','--top-k','20','--min-p','0.0',
            '--presence-penalty','0.0','--repeat-penalty','1.0'])
        args=models.command(dict(self.cfg,executable='/custom/server',cache_k='f16',cache_v='',
            lazy='',mapping='none',batch=384,micro=64,batch_threads='4',embedding=False,
            sampling={'top_k':'11'},extra='--poll 15 --offline'))
        self.assertEqual(args[0],'/custom/server')
        self.assertEqual(args[-5:],['--top-k','11','--poll','15','--offline'])
        for flag in ('-ot','--temp','--lazy-mode','--cache-type-v'):
            self.assertNotIn(flag,args)
        for flag,value in [('-tb','4'),('-b','384'),('-ub','64'),('--cache-type-k','f16')]:
            self.assertEqual(args[args.index(flag)+1],value)

    def test_reject_invalid(self):
        for bad in [dict(extra='--host 0.0.0.0'),dict(extra='--port 5555'),
                    dict(extra='--poll 4 --poll 8'),dict(extra='--poll 120'),
                    dict(threads=0),dict(batch=40),dict(mapping='none'),dict(flash='off'),
                    dict(cache_v='invalid'),dict(generation={'top_k':'1.2'}),
                    dict(sampling={'top_p':'NaN'})]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                models.command(self.cfg|bad)
        with self.assertRaisesRegex(ValueError,'executable'):
            inference.check([str(self.file)])
        with patch('inference.help_text',return_value='-m, --model FNAME\n--cache-type-v TYPE f16'):
            with self.assertRaisesRegex(ValueError,'--lazy-mode'):
                inference.check(['/bin/true','--lazy-mode','on'])
            with self.assertRaisesRegex(ValueError,'q4_0'):
                inference.check(['/bin/true','--cache-type-v','q4_0'])

    def test_overrides_and_inheritance(self):
        _,mid,payload=self.lib.start(0,0,'test')
        self.assertFalse(set(inference.SAMPLING)&payload.keys())
        self.lib.finish(mid,'ok','','complete')
        self.lib.save(temperature='0.8',top_p='0.9',top_k='12',min_p='0.1',repeat_penalty='1.1',
                      presence_penalty='-0.2',max_tokens='1024')
        _,mid,payload=self.lib.start(0,0,'new')
        self.assertEqual({k:payload[k] for k in inference.SAMPLING},
            dict(temperature=0.8,top_p=0.9,top_k=12,min_p=0.1,repeat_penalty=1.1,
                 presence_penalty=-0.2,max_tokens=1024))
        cfg=self.lib.settings()
        self.lib.local_generation=(cfg['endpoint'],cfg['model'],{'top_k':'','temperature':'0.4'})
        self.assertNotIn('top_k',inference.generation(self.lib.settings()))
        self.lib.save(endpoint='http://127.0.0.1:8089/v1')
        self.assertEqual(self.lib.settings()['temperature'],'0.8')

    def test_external_shutdown(self):
        manager=self.runtime.manager
        self.runtime.connected('http://127.0.0.1:8081/v1','External','')
        self.assertTrue(self.runtime.external)
        self.assertFalse(self.runtime.action('unload',{}))
        with patch('models.subprocess.Popen') as spawn:
            self.runtime.shutdown()
            spawn.assert_not_called()
        self.assertIsNone(manager.child)
