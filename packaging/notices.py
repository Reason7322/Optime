"""Record Fedora packages contributing files to the AppDir and copy their notices."""
from pathlib import Path
import shutil
import subprocess
import sys

app = Path(sys.argv[1])
licenses = app / 'usr/share/licenses'
sources = [Path(p) for p in sys.argv[2:]]
for subdir, prefix in [('lib64','/usr/lib64'), ('qml','/usr/lib64/qt6/qml'),
                       ('plugins','/usr/lib64/qt6/plugins')]:
    directory = app / 'usr' / subdir
    for p in directory.rglob('*'):
        if p.is_file():
            host = Path(prefix) / p.relative_to(directory)
            if host.is_file():
                sources.append(host)
sources.extend([Path('/usr/bin/python3.15'),Path('/usr/lib/python3.15/site-packages/PySide6/__init__.py'),
                Path('/usr/lib/python3.15/site-packages/shiboken6/__init__.py')])
paths = sorted({str(p.resolve()) for p in sources})
packages = set()
for i in range(0,len(paths),300):
    raw = subprocess.check_output(['rpm','-qf','--qf','%{NAME}\\t%{EVR}\\t%{LICENSE}\\t%{SOURCERPM}\\n',
                                   *paths[i:i+300]],text=True)
    packages.update(raw.splitlines())
(licenses/'packages.tsv').write_text('Package\tVersion\tLicense\tSource RPM\n'+'\n'.join(sorted(packages))+'\n')
for package in sorted(packages):
    name = package.split('\t')[0]
    for path in subprocess.check_output(['rpm','-qL',name],text=True).splitlines():
        p=Path(path)
        if p.is_file():
            dst=licenses/name/p.name
            dst.parent.mkdir(exist_ok=True)
            shutil.copyfile(p,dst)
