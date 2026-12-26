"""Linux process, socket and readiness checks. Never start a model."""
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import models


class LoaderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_portable_discovery(self):
        binary = self.root / 'llama-server'
        binary.touch(mode=0o700)
        with patch.dict(os.environ, {'PATH':str(self.root)}, clear=True):
            self.assertEqual(models.find_server(),str(binary))
            os.environ['OPTIME_LLAMA_SERVER']='/opt/custom'
            with patch('models.SERVER',models.find_server()):
                self.assertEqual(models.executable(),'/opt/custom')
                self.assertEqual(models.executable('/chosen'),'/chosen')
            del os.environ['OPTIME_LLAMA_SERVER']
            os.environ['PATH']='.:'
            self.assertEqual(models.find_server(),'')
            with patch('models.SERVER',''), self.assertRaisesRegex(ValueError,'PATH'):
                models.executable()
            with self.assertRaises(ValueError):
                models.executable('relative')

    def test_real_zombie(self):
        # Expose just our child to the detector, even on a busy machine.
        child = subprocess.Popen([sys.executable, '-I', '-c',
            "import ctypes; assert ctypes.CDLL(None).prctl(15,b'llama-server',0,0,0)==0"])
        try:
            result = os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOWAIT)
            self.assertEqual(result.si_status, 0)
            proc = Path('/proc') / str(child.pid)
            self.assertEqual((proc/'comm').read_text().strip(), 'llama-server')
            self.assertIn('State:\tZ', (proc/'status').read_text())
            (self.root/str(child.pid)).symlink_to(proc)
            with patch('models.Path', return_value=self.root):
                self.assertFalse(models.other_server())
        finally:
            child.wait()

    def test_mixed_processes(self):
        with patch('models.Path', return_value=self.root):
            for pid,state in enumerate(['Z','X','x','S']):
                entry = self.root/str(pid)
                entry.mkdir()
                (entry/'status').write_text(f'Name:\tllama-server\nState:\t{state} (fixture)\n')
                self.assertEqual(bool(models.other_server()), state=='S')

    def test_display_names_hide_backend_details(self):
        self.assertEqual(models.display(str((Path('/models')/models.SWIFT))), 'Qwen 4 Swift')
        self.assertEqual(models.display(str((Path('/models')/models.ORIGINAL))), 'Qwen4 35B')
        self.assertEqual(models.display('ukisai_Swift-Qwen4-35B-A3B-Q4_K_M.gguf'), 'Qwen4 35B')
        self.assertEqual(models.display('/srv/models/random-weight-Q8_0.gguf'), 'Local model')
        self.assertEqual(models.display('Mock chat'), 'Mock chat')
        self.assertEqual(models.display(''), 'No model selected')

    def test_listener_without_server_is_not_owned(self):
        manager = models.Manager(self.root)
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0))
            listener.listen()
            port = listener.getsockname()[1]
            with (patch('inference.check'),patch('models.SERVER',Path(sys.executable)),patch('models.command',return_value=[sys.executable]),
                  patch('models.available'),patch('models.other_server',return_value=False),
                  patch('models.subprocess.Popen') as spawn):
                with self.assertRaisesRegex(ValueError, 'port .*in use'):
                    manager.start(dict(port=port))
                spawn.assert_not_called()
            manager.unload()
            self.assertTrue(listener.getsockopt(socket.SOL_SOCKET,socket.SO_ACCEPTCONN))

    def test_ready_requires_health_and_advertised_model(self):
        manager = models.Manager(self.root)
        manager.endpoint = 'http://127.0.0.1:8082/v1'
        with (patch.object(manager,'owned',return_value=True),
              patch.object(manager.stop,'wait',return_value=False),
              patch('client.request_json',side_effect=[{'status':'loading'},{'status':'ok'},{'status':'ok'}]) as health,
              patch('client.models',side_effect=[[],['fixture']]) as names):
            self.assertEqual(manager.ready(),(manager.endpoint,'fixture'))
            self.assertEqual(health.call_count,3)
            self.assertEqual(names.call_count,2)
