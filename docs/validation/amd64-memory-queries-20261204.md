# amd64 映射查询 / msync 与 Python、Node 复测

2026-12-04，独立 `research/amd64-kvm`，Runtime 精确 pin
`4c15efc3737591046d495eee033adbca670b0fd7`。此前 Python mmap.flush() 返回 ENOSYS，
Node 应用触发 `original mapping capability` panic；原始失败记录见
[包安装与应用缺口](amd64-statfs-20261204.md)。

修复 amd64 user memory wrapper 遗漏的原映射观察、结构 custody、锁页、NUMA 和
写回能力；查询保持真实 Memory/View 的能力，结构改动由原地址空间完成，缺失
能力的 embedding 仍在副作用前 defer。msync 26 接到共享 227，solo mincore 27 /
madvise 28 与 Session 共用原操作。flags 截断在 entry policy 之后，不改 raw entry。

共享查询使用原 CpuMemory::user_pointer，amd64 保留完整地址并按已有 47-bit
profile 验证；ARM 仍编译为原 top-byte stripping。DONTNEED 使用既有编译期
mapping_address/fits，避免非法高地址别名低位映射。没有运行时 ISA 分派、amd64
解释器、新锁或协调线程。默认时间片仍 2 ms。

定向验证：

- Memory user ABI 5 项；两种 guest profile 各 30 项 Linux ABI、4 项查询、8 项
  写回资源/取消/错误/关闭测试通过；ARM 原 tagged mapping 回归 1 项通过。
- Runtime 两种 profile 的 memory/linux 严格 clippy 通过，vendor 既有警告保留。
- Mac 交叉编译 `amd64-session-memory-queries.c`，同一 ELF 用于原生/KVM 对照：
  residency 观察、普通/hugepage/dump/fork advice、DONTFORK 子进程
  不继承、DONTNEED 清零、msync flags 截断、锁页 INVALIDATE EBUSY、非法高地址
  ENOMEM、共享文件写回及 private COW 不写回。原生 Linux 已通过，28ms、CPU
  16ms、peak 1.7M、swap 0B。后续实际 KVM 与应用结果另列，不能由原生通过推断。

所有二进制在 Mac 编译，PVE 仅在私有低优先级有界 cgroup 运行。复用已有已安装
Debian Python/Node；不重跑源码未变的包下载与安装，不修改宿主软件包或其他服务。

[原始记录](amd64-memory-queries-20261204/)。

真实 KVM/Session 对照通过：同一 ELF 原生和 guest 都精确输出
`memory-queries-amd64 ok\n`，guest stderr 空、退出 0、50 次 syscall。整组 320ms、
CPU 300ms、peak 5.9M、swap 0B。宿主 running、available 1220 MiB、PSI 平均值 0。
Linux/ARM 的共享 Runtime 检查和 Apple/ARM 的 amd64 product 边界检查通过。

Linux/amd64 example 严格 clippy、改动 Rust 格式、Python 构建脚本语法、boundary
gate 与 diff 检查通过；常规 CLI 从同一 pin 重建后再运行已安装的应用用例。

## 常规 CLI 应用结果

固定 pin 构建通过原 `env start → exec Python → exec Node → env stop → inspect`，
7 条命令全部退出 0；stdout 分别精确为 `python-amd64 ok\n` 和
`node-amd64 ok\n`，stderr 为空，最终 running=false。没有重装/替换原 guest 应用
或禁用失败的断言，使用已安装的 Debian Python 3.13.5 与 Node v20.19.2。

- Python：子 shell、4 个线程 hash、fork/pipe/join、文件 mmap.flush 与内容核对、
  SQLite transaction/select、asyncio loopback TCP。
- Node：V8 执行原脚本、子 shell、crypto SHA256、Worker 线程及退出、异步文件
  创建/重命名/stat/删除、loopback TCP。

整组 **57.055s**、CPU **55.854s**、peak **192M**、swap **0B**；宿主 running、
available **1216 MiB**，memory PSI 平均值 0。产物为 debug/opt-level=0、单核
低优先级功能验收，不能当作原生性能倍率或全部 Python/Node 功能覆盖。其他未变
的包下载/安装、KVM CPU、网络细项和图形/媒体验收没有重复运行。
