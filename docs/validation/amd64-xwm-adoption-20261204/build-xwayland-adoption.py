import hashlib, json, os, shlex, subprocess, sys
from pathlib import Path

base = Path(__file__).resolve().parent
product = base/'linux'
stage = sys.argv[1]
sdk = base/'alsa-sysroot'
libs = sdk/'usr/lib/x86_64-linux-gnu'
rust = Path(subprocess.check_output(['rustc','--print','sysroot'],text=True).strip())
host = next(x[6:] for x in subprocess.check_output(['rustc','-vV'],text=True).splitlines() if x.startswith('host: '))
linker = rust/f'lib/rustlib/{host}/bin/rust-lld'
ar = Path('/Users/main/dev/trames/target/android-host/sdk/ndk/28.2.13676358/toolchains/llvm/prebuilt/darwin-x86_64/bin/llvm-ar')
flags = ['-Zunstable-options','-Clinker-flavor=gnu-lld','-Clink-arg=--sysroot='+str(sdk),
    '-Lnative='+str(libs),*['-Clink-arg='+str(libs/name) for name in ['Scrt1.o','crti.o','crtn.o']],
    '-Clink-arg=--dynamic-linker=/lib64/ld-linux-x86-64.so.2']
env = os.environ | dict(CARGO_TARGET_DIR=str(base/'alsa-gnu-build'),CARGO_PROFILE_DEV_DEBUG='0',
    CARGO_INCREMENTAL='0',CC_x86_64_unknown_linux_gnu='clang',
    CFLAGS_x86_64_unknown_linux_gnu=shlex.join(['--target=x86_64-linux-gnu','--sysroot='+str(sdk)]),
    AR_x86_64_unknown_linux_gnu=str(ar),RANLIB_x86_64_unknown_linux_gnu=str(ar.with_name('llvm-ranlib')),
    CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER=str(linker),
    CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS=shlex.join(flags))
command = ['cargo','build','-p','trames-wayland','--target','x86_64-unknown-linux-gnu','--locked','--offline','--message-format=json-render-diagnostics']
output = subprocess.check_output(command,cwd=product,env=env,text=True)
artifacts = [json.loads(line) for line in output.splitlines() if line.startswith('{')]
selected = {}
for artifact in artifacts:
    if artifact.get('reason') == 'compiler-artifact' and artifact['target']['name'] in ['trames_wayland','libc','x11rb']:
        selected[artifact['target']['name']] = [p for p in artifact['filenames'] if p.endswith(('.rlib','.rmeta'))]
assert set(selected) == {'trames_wayland','libc','x11rb'}
binary = base/('xwayland-adoption-'+stage)
command = ['rustc','--edition=2024','--target=x86_64-unknown-linux-gnu',str(base/'xwayland-adoption.rs'),
    '-o',str(binary),'-Cdebuginfo=0','-Clinker='+str(linker),*flags]
for path in [base/'alsa-gnu-build/debug/build',base/'alsa-gnu-build/x86_64-unknown-linux-gnu/debug/build']:
    command += ['-Ldependency='+str(directory) for directory in path.glob('*/*/out')]
for name,files in selected.items():
    for filename in files: command += ['--extern',name+'='+filename]
subprocess.run(command,check=True)
digest = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
(base/('xwayland-adoption-'+stage+'.json')).write_text(json.dumps(dict(
    runtime_commit=subprocess.check_output(['git','-C',product/'runtime','rev-parse','HEAD'],text=True).strip(),
    source_sha256=digest(base/'xwayland-adoption.rs'),binary_sha256=digest(binary),
    dependencies={p:digest(p) for paths in selected.values() for p in paths},command=command),indent=2)+'\n')
print(binary)
