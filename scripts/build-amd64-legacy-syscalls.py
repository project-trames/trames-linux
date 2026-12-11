#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cross-build the shared syscall resource acceptance, without a host-side compiler."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--out',type=Path,required=True)
p.add_argument('--llvm-ar',type=Path,required=True)
p.add_argument('--musl-include',type=Path,required=True)
p.add_argument('--musl-lib',type=Path,required=True)
a=p.parse_args()
root=Path(__file__).resolve().parents[1]
if subprocess.check_output(['git','-C',str(root/'runtime'),'status','--porcelain'],text=True).strip():
    p.error('build from a clean, committed Runtime pin')
out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
bundle=out/'bundle';bundle.mkdir(exist_ok=True)
host=next(line[6:] for line in subprocess.check_output(['rustc','-vV'],text=True).splitlines() if line.startswith('host: '))
sysroot=Path(subprocess.check_output(['rustc','--print','sysroot'],text=True).strip())
linker=sysroot/f'lib/rustlib/{host}/bin/rust-lld'
env=os.environ.copy()
env.setdefault('CARGO_TARGET_DIR',str(out/'build'))
env['CARGO_PROFILE_DEV_DEBUG']='0';env['CARGO_INCREMENTAL']='0'
env['CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER']=str(linker)
env['CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_RUSTFLAGS']=shlex.join(['-Zunstable-options','-Clinker-flavor=gnu-lld','-Lnative='+str(a.musl_lib.resolve())])
env['CC_x86_64_unknown_linux_musl']='clang'
env['CFLAGS_x86_64_unknown_linux_musl']=shlex.join(['--target=x86_64-unknown-linux-musl','-isystem',str(a.musl_include.resolve())])
env['AR_x86_64_unknown_linux_musl']=str(a.llvm_ar.resolve())
env['RANLIB_x86_64_unknown_linux_musl']=str(a.llvm_ar.resolve().with_name('llvm-ranlib'))
command=['cargo','build', '--manifest-path', str(root / 'runtime/Cargo.toml'),'-p','trames-kvm','--example','amd64-legacy-syscalls','--features','guest-amd64,trames-session/guest-amd64,trames-distro/guest-amd64','--locked','--offline','--target','x86_64-unknown-linux-musl','--message-format=json-render-diagnostics']
result=subprocess.check_output(command,cwd=root,env=env,text=True)
executables=[Path(item['executable']) for line in result.splitlines() if
             (item:=json.loads(line)).get('reason')=='compiler-artifact' and item.get('executable') and item['target']['name']=='amd64-legacy-syscalls']
assert len(executables)==1
shutil.copy2(executables[0],bundle/'amd64-legacy-syscalls')
fixture=root/'runtime/crates/trames-kvm/tests/amd64-legacy-syscalls.c'
obj=out/'legacy.o'
subprocess.run(['clang','--target=x86_64-unknown-linux-musl','-isystem',str(a.musl_include.resolve()),'-O2','-Wall','-Wextra','-Werror','-fno-pie','-c',str(fixture),'-o',str(obj)],check=True)
musl=sysroot/'lib/rustlib/x86_64-unknown-linux-musl/lib/self-contained'
subprocess.run([str(linker),'-flavor','gnu','-m','elf_x86_64','-static',str(musl/'crt1.o'),str(musl/'crti.o'),str(obj),'-L'+str(musl),'-lc',str(musl/'crtn.o'),'-o',str(bundle/'legacy.elf')],check=True)
sha=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()
record=dict(runtime=subprocess.check_output(['git','-C',str(root/'runtime'),'rev-parse','HEAD'],text=True).strip(),
            cargo_command=command, sources={str(path.relative_to(root)):sha(path) for path in [fixture,root/'runtime/crates/trames-kvm/examples/amd64-legacy-syscalls.rs',Path(__file__).resolve()]},
            binaries={path.name:sha(path) for path in bundle.iterdir() if path.is_file()})
(out/'build.json').write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps(record,indent=2))
