import collections,ctypes,json,os,re,selectors,signal,subprocess,sys,time
from pathlib import Path
out=Path(sys.argv[1]);out.mkdir(exist_ok=False)
libc=ctypes.CDLL(None,use_errno=True)
libc.ptrace.argtypes=[ctypes.c_uint,ctypes.c_uint,ctypes.c_void_p,ctypes.c_void_p]
libc.ptrace.restype=ctypes.c_long
def registers(pid,tid):
 if libc.ptrace(16,tid,None,None)!=0:return {'error':ctypes.get_errno()}
 try:
  limit=time.monotonic()+1
  while time.monotonic()<limit:
   stopped,status=os.waitpid(tid,os.WNOHANG|0x40000000)
   if stopped:
    registers=(ctypes.c_ulonglong*27)()
    if libc.ptrace(12,tid,None,ctypes.byref(registers))!=0:return {'error':ctypes.get_errno()}
    return {'rip':hex(registers[16]),'rsp':hex(registers[19]),'rbp':hex(registers[4]),'rax':hex(registers[10]),'orig_rax':hex(registers[15])}
   time.sleep(.005)
  return {'error':'attach timeout'}
 finally:
  libc.ptrace(17,tid,None,None)
  os.kill(pid,signal.SIGCONT)
command=sys.argv[2:]
counts=collections.Counter();tail=collections.deque(maxlen=200);errors=set();lines=0
pattern=re.compile(r'trames pid (\d+) syscall (\d+)\(.*\) = (.*)$')
started=time.monotonic();deadline=started+25;timed_out=False
next_sample=started+3;samples=[]
with (out/'stdout').open('wb') as stdout, (out/'sample.stderr').open('w') as sample:
 p=subprocess.Popen(command,env=dict(os.environ,TRAMES_SYSCALL_TRACE='1'),stdin=subprocess.DEVNULL,stdout=stdout,stderr=subprocess.PIPE)
 selector=selectors.DefaultSelector();selector.register(p.stderr,selectors.EVENT_READ);buffer=b''
 def line(raw):
  global lines
  text=raw.decode(errors='replace');lines+=1;tail.append(text)
  match=pattern.match(text)
  fresh=False
  if match:
   pid,number,result=match.groups();result=result.strip()
   category=result if result.startswith('-') or not result.isdigit() else 'ok'
   counts[f'{pid}:{number}:{category}']+=1
   if result.startswith('-') and (number,result) not in errors:
    errors.add((number,result));fresh=True
  if lines<=300 or fresh:sample.write(text+'\n');sample.flush()
 while selector.get_map():
  if time.monotonic()>=next_sample:
   row={'elapsed':time.monotonic()-started,'tasks':{}}
   for task in Path(f'/proc/{p.pid}/task').glob('*'):
    values={}
    for name in ['comm','stat','wchan','syscall','stack']:
     try:values[name]=(task/name).read_text()
     except OSError as error:values[name]=str(error)
    if values.get('comm','').startswith('trames-cpu'):
     values['registers']=registers(p.pid,int(task.name))
    row['tasks'][task.name]=values
   (out/'host-maps').write_text(Path(f'/proc/{p.pid}/maps').read_text())
   samples.append(row);next_sample=time.monotonic()+5
  if time.monotonic()>=deadline and p.poll() is None:
   timed_out=True;p.kill()
  for key,_ in selector.select(0.2):
   chunk=os.read(key.fileobj.fileno(),65536)
   if not chunk:
    selector.unregister(key.fileobj)
    if buffer:line(buffer);buffer=b''
   else:
    buffer+=chunk
    while b'\n' in buffer:
     raw,buffer=buffer.split(b'\n',1);line(raw)
 p.wait()
(out/'host-samples.json').write_text(json.dumps(samples,indent=2)+'\n')
(out/'tail.stderr').write_text('\n'.join(tail)+'\n')
(out/'summary.json').write_text(json.dumps({'argv':command,'exit':p.returncode,'timeout':timed_out,'elapsed':time.monotonic()-started,'lines':lines,'syscalls':dict(counts)},indent=2)+'\n')
print(json.dumps({'exit':p.returncode,'timeout':timed_out,'lines':lines,'output':str(out)}))
