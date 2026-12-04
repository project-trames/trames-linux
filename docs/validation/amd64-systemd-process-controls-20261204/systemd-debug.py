import os, subprocess, sys, pwd
from pathlib import Path
root=Path('/var/tmp/trames-amd64-apps-20261204')
cli=root/'trames-controls'
registry='/var/tmp/trames-amd64-debian-cli-20261204-001/bundle/cli-work-btbn02j5/registry'
env=dict(os.environ, TRAMES_HOME=registry)
env.setdefault("HOME", pwd.getpwuid(os.getuid()).pw_dir)
def run(*a):
    return subprocess.run([str(cli),*a],env=env,check=True,timeout=75)
conf='/etc/systemd/system.conf.d/99-trames-amd64-debug.conf'
try:
    run('env','start','native')
    run('-e','native','exec','--','/bin/sh','-ec', 'test ! -e '+conf+'; mkdir -p /etc/systemd/system.conf.d; printf "[Manager]\\nLogLevel=debug\\nLogTarget=console\\n" > '+conf)
    run('env','stop','native')
    subprocess.run([sys.executable,str(root/'validate-amd64-apps.py'),'--trames',str(cli),'--registry',registry,'--out',str(root/'systemd-debug'),'--step','systemd'],check=False,timeout=340)
finally:
    run('env','start','native')
    run('-e','native','exec','--','/bin/rm','-f',conf)
    run('env','stop','native')
    run('env','inspect','native')
