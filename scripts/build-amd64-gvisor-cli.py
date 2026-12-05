#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the production GNU amd64 CLI for the gVisor reference/guest pair."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--sysroot',type=Path,required=True)
p.add_argument('--llvm-ar',type=Path,required=True)
p.add_argument('--out',type=Path,required=True)
p.add_argument('--profile',choices=['dev','release'],default='dev')
a=p.parse_args()
root=Path(__file__).resolve().parents[1]
pin=subprocess.check_output(['git','-C',str(root/'runtime'),'rev-parse','HEAD'],text=True).strip()
if subprocess.check_output(['git','-C',str(root/'runtime'),'status','--porcelain'],text=True).strip():p.error('Runtime must be committed and clean')
if json.loads((root/'runtime-version.json').read_text())['commit']!=pin:p.error('Product Runtime pin differs')
sdk=a.sysroot.resolve();libs=sdk/'usr/lib/x86_64-linux-gnu';ar=a.llvm_ar.resolve()
rust=Path(subprocess.check_output(['rustc','--print','sysroot'],text=True).strip())
host=next(x[6:] for x in subprocess.check_output(['rustc','-vV'],text=True).splitlines() if x.startswith('host: '))
linker=rust/f'lib/rustlib/{host}/bin/rust-lld'
flags=['-Zunstable-options','-Clinker-flavor=gnu-lld','-Clink-arg=--sysroot='+str(sdk),'-Lnative='+str(libs),*['-Clink-arg='+str(libs/name) for name in ['Scrt1.o','crti.o','crtn.o']],'-Clink-arg=--dynamic-linker=/lib64/ld-linux-x86-64.so.2']
env=os.environ|dict(CARGO_PROFILE_DEV_DEBUG='0',CARGO_INCREMENTAL='0',CC_x86_64_unknown_linux_gnu='clang',CFLAGS_x86_64_unknown_linux_gnu=shlex.join(['--target=x86_64-linux-gnu','--sysroot='+str(sdk)]),AR_x86_64_unknown_linux_gnu=str(ar),RANLIB_x86_64_unknown_linux_gnu=str(ar.with_name('llvm-ranlib')),CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER=str(linker),CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS=shlex.join(flags))
cmd=['cargo','build','-p','trames-linux-app','--features','guest-amd64','--target','x86_64-unknown-linux-gnu','--locked','--offline','--message-format=json-render-diagnostics']
cmd += ['--profile',a.profile]
output=subprocess.check_output(cmd,cwd=root,env=env,text=True)
artifacts=[Path(j['executable']) for line in output.splitlines() if (j:=json.loads(line)).get('reason')=='compiler-artifact' and j.get('executable') and j['target']['name']=='trames']
assert len(artifacts)==1
a.out.mkdir(parents=True,exist_ok=True);shutil.copy2(artifacts[0],a.out/'trames')
record=dict(runtime=pin,product_revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),host=host,command=cmd,rustflags=flags,sha256=hashlib.sha256((a.out/'trames').read_bytes()).hexdigest())
(a.out/'cli-build.json').write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps(record,indent=2))
