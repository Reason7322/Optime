"""Probe an extracted AppImage with its bundled Python, Qt, QML and main()."""
import os
import re
import subprocess
import json
from pathlib import Path
import sys
import traceback
import tempfile

root = Path(sys.executable).resolve().parents[1]
assert (root/'app/main.py').is_file()
sys.path.insert(0,str(root/'app'))
import main
import models
import socket
from PySide6.QtCore import QObject, QTimer, Qt
from PySide6.QtTest import QTest


def forbidden(*args, **kwargs):
    raise AssertionError('no model or HTTP access during desktop probe')


models.Manager.start = forbidden
socket.create_connection = forbidden
socket.socket.connect = forbidden
home = Path.home()
assert (home/'optime-probe').is_file()
# The wrapper supplies an empty HOME and no inherited XDG data override.
assert 'XDG_DATA_HOME' not in os.environ
profile = home/'.local/share/LlmUi'
assert not profile.exists()
sys.argv = ['Optime']


class Probe(main.Tray):
    def __init__(self, win, bridge):
        super().__init__(win,bridge)
        self.app = main.QApplication.instance()
        QTimer.singleShot(900,self.run)

    def run(self):
        try:
            self.check_window()
        except BaseException:
            traceback.print_exc()
            self.app.exit(1)

    def check_window(self):
        win, api = self.window, self.bridge
        print('platform',self.app.platformName(),'tray',self.available(),'glass',bool(api.glass),flush=True)
        assert api.lib.path.parent == profile
        assert self.app.applicationName() == self.app.applicationDisplayName() == 'Optime'
        assert self.app.desktopFileName() == 'LlmUi'
        from PySide6.QtGui import QIcon
        def pixels(icon):
            image = icon.pixmap(64).toImage()
            assert not image.isNull()
            return image
        expected = pixels(QIcon(str(root.parent/'.DirIcon')))
        assert pixels(self.app.windowIcon()) == pixels(win.icon()) == expected
        assert pixels(self.icon.icon()) != expected
        print('Qt window and AppImage icons match, tray distinct, profile',profile,flush=True)
        lib = api.lib
        lib.save(model='Aster',reasoning='low',endpoint='http://127.0.0.1:1/v1')
        api.caps[lib.settings()['endpoint']] = dict(supports_reasoning_effort=True,
                                                    reasoning_effort_levels=['low','high','xhigh'])
        api.advertised[lib.settings()['endpoint']] = ['Aster','Maple']
        project = lib.project(0,'Field notes','')
        cid, mid, _ = lib.start(0,project,'How do swifts navigate?')
        lib.finish(mid,'They use visual landmarks.','','complete')
        assert api.act('open',dict(id=cid))
        history = lib.history(cid)
        composer = win.findChild(QObject,'composer')
        composer.setProperty('text','Keep this draft')
        for theme in ['Light','Dark'] + (['LiquidGlass'] if api.glass else []):
            assert api.act('theme',dict(value=theme))
            QTest.qWait(120)
            button = win.findChild(QObject,'modelButton')
            QTest.mouseClick(win,Qt.LeftButton,Qt.NoModifier,
                             button.mapToScene(button.boundingRect().center()).toPoint())
            QTest.qWait(220)
            assert win.findChild(QObject,'modelMenu').property('visible')
            assert win.grabWindow().save(str(home/(theme+'.png')))
            QTest.keyClick(win,Qt.Key_Escape)
            QTest.qWait(100)
        if self.app.platformName()=='wayland':
            assert self.available(), 'No Qt tray host'
            file = home/'Test profile.gguf'
            file.touch()
            assert api.runtime.action('save',models.profile(file))
            QTest.qWait(200)
            def report(step):
                env = {k:v for k,v in os.environ.items() if k != 'LD_LIBRARY_PATH'}
                clients = subprocess.check_output(['hyprctl','-j','clients'],env=env)
                clients_for_probe = [{k:c[k] for k in ('fullscreen','size','mapped','hidden','class')}
                        for c in json.loads(clients) if c['pid']==os.getpid()]
                print(step,win.isVisible(),win.windowState(),clients_for_probe,flush=True)
                registered = subprocess.check_output(['busctl','--user','get-property',
                    'org.kde.StatusNotifierWatcher','/StatusNotifierWatcher',
                    'org.kde.StatusNotifierWatcher','RegisteredStatusNotifierItems'],env=env)
                names = subprocess.check_output(['busctl','--user','--no-legend','list'],env=env,text=True)
                ours = [line.split()[0] for line in names.splitlines()
                        if len(line.split())>1 and line.split()[1]==str(os.getpid())]
                items = [v for v in registered.decode().split('"') if v.split('/')[0] in ours]
                print('own services',ours,'tray items',items,flush=True)
                if step=='initial':
                    print('host',next(line.split()[:3] for line in names.splitlines()
                          if line.startswith('org.kde.StatusNotifierWatcher ')),flush=True)
                assert len(items)==1
                assert len(clients_for_probe)==1 and clients_for_probe[0]['mapped']
                assert clients_for_probe[0]['class']=='LlmUi'
                assert clients_for_probe[0]['fullscreen']==(2 if step=='fullscreen' else 0)
                return items[0].split('/')[0],env
            service,env = report('initial')
            def property_value(name):
                # Qt must continue dispatching D-Bus requests while busctl waits.
                with tempfile.TemporaryFile() as output:
                    proc = subprocess.Popen(['busctl','--user','--json=short','get-property',
                        service,'/StatusNotifierItem','org.kde.StatusNotifierItem',name],
                        env=env,stdout=output)
                    while proc.poll() is None:
                        QTest.qWait(20)
                    assert proc.returncode==0
                    output.seek(0)
                    return json.load(output)['data']

            def check_brand():
                title = property_value('Title')
                tip = property_value('ToolTip')
                print('SNI',property_value('Id'),title,tip[-2:],flush=True)
                assert title==property_value('Id')=='Optime'
                assert (tip[-1] or tip[-2])=='Optime · '+api.runtime.status

            check_brand()
            # Only the panel strip on the target 2048 logical pixel desktop.
            if os.environ.get('OPTIME_CHECK_PANEL')=='1':
                subprocess.run(['grim','-g','1350,0 698x40',str(home/'panel.png')],
                               env=env,check=True)
            def dbus(*args):
                process = subprocess.Popen(['gdbus','call','--session','--dest',service,
                    '--object-path',args[0],'--method',*args[1:]],env=env,
                    stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
                while process.poll() is None:
                    QTest.qWait(20)
                output=process.communicate()[0]
                if len(output)>10: print(output[:1200],flush=True)
                assert process.returncode==0
                return output
            menu = dbus('/StatusNotifierItem','org.freedesktop.DBus.Properties.Get',
                        'org.kde.StatusNotifierItem','Menu').split("'")[1]
            layout = dbus(menu,'com.canonical.dbusmenu.GetLayout','0','2',"['label']")
            assert all(t in layout for t in ('Open windowed','Open fullscreen','Load model','Unload model','Quit Optime'))
            assert 'Test profile' in layout
            def activate(label):
                action = re.search(r"<\((\d+), \{[^{}]*'label': <'"+label+"'>",layout)
                assert action, label
                dbus(menu,'com.canonical.dbusmenu.Event',action[1],'clicked','<0>','0')
            from unittest.mock import Mock
            manager = api.runtime.manager = Mock()
            manager.owned.return_value = False
            manager.start.side_effect = lambda _: setattr(manager.owned,'return_value',True)
            manager.unload.side_effect = lambda: setattr(manager.owned,'return_value',False)
            manager.ready.return_value = ('http://127.0.0.1:1/v1','Test profile')
            activate('Test profile')
            QTest.qWait(250)
            check_brand()
            manager.start.assert_called_once_with(models.profile(file))
            layout = dbus(menu,'com.canonical.dbusmenu.GetLayout','0','2',"['label','toggle-state']")
            assert "'toggle-state': <1>" in layout
            activate('Unload model')
            QTest.qWait(250)
            check_brand()
            manager.unload.assert_called_once()
            assert not api.runtime.working and not api.runtime.served
            for i in range(2):
                win.close()
                QTest.qWait(180)
                assert self.hidden and not win.isVisible()
                activate('Open fullscreen')
                QTest.qWait(500)
                report('fullscreen')
                assert win.isVisible() and win.windowState()==Qt.WindowFullScreen
                win.close()
                QTest.qWait(180)
                assert self.hidden
                activate('Open windowed')
                QTest.qWait(420)
                report('normal')
                assert win.isVisible() and win.windowState()!=Qt.WindowFullScreen
                assert len([w for w in self.app.topLevelWindows() if isinstance(w,main.QQuickWindow)])==1
                print('cycle',i+1,win.size(),flush=True)
        assert history==lib.history(cid) and api.cid==cid
        assert composer.property('text')=='Keep this draft' and lib.settings()['reasoning']=='low'
        print('PASS desktop state, quitting via menu',flush=True)
        if self.app.platformName()=='wayland':
            win.close()
            activate('Quit Optime')
        else:
            self.menu.actions()[-1].trigger()
        QTimer.singleShot(2000,lambda:self.app.exit(2))


main.Tray = Probe
sys.exit(main.main())
