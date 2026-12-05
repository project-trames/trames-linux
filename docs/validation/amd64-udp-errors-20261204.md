# amd64 Debian DNS 与 Linux 原生 UDP 错误队列

2026-12-04，独立 `research/amd64-kvm`，Runtime
`6f0896ab57d0ac234ac97413220901cf0998887d`。此修复属于共享 Linux 宿主网络层，
amd64 与 ARM 均由 target cfg 使用；没有运行时 ISA 分派或新增 amd64 解释器。

实际 Debian apt-get update 在文件锁修复后退出 100，三组源均解析失败。常规
命名环境的 getent ahostsv4 同样退出 2，resolver 保留官方镜像 1.1.1.1/1.0.0.1。
宿主两台公网 resolver 及系统 getaddrinfo 都成功；原始 guest glibc trace 显示
setsockopt(IP_RECVERR)=0，随后 connect=-92。共享 native UDP 之前仅支持内部 DNS
的真实空 ICMP error queue，显式拒绝对外连接。

修复将 Linux IPv4 UDP IP_RECVERR/MSG_ERRQUEUE 接到真实 host socket；仍通过
原共享 ReceivedIp/cmsg copyout 导出 guest 记录。内部 DNS 和 Apple 的原行为保留。
没有修改 guest resolver、sources 或绕过 apt 签名校验。实现范围/unsafe 边界见
Runtime `docs/validation/linux-native-udp-errors-20261204.md`。

`amd64-session-udp-errors.c` 同一原始 ELF 在原生 Linux 和 KVM/生产 Session 对照：

- option 在 connect 前启用，get_option 回读；真实 UDP request/reply 与 poll。
- MSG_ERRQUEUE 返回 EAGAIN 时保留正常 reply，随后普通 recv 内容完全一致。
- 关闭目的端口后收到 POLLERR、ECONNREFUSED、ICMP origin/type/code，原目的地址
  与 offender 均正确；短 iovec 返回 3 字节并设置 MSG_TRUNC/MSG_ERRQUEUE。
- 禁用 option 并回读 0，正常关闭资源。

旧 Runtime 69b4dfcf 的基线在 connect/errno=92 处失败，原生 oracle 已通过。
基线 fixture 末尾 write 长度少算换行；最终修正为 20 字节后重新运行原生 oracle。
最终 ELF SHA256 `c22d349b99d8c38439685e0673a27d9c7810bece38d193c3f3db1756b363ee80`。
最终两边都退出 0，KVM **25 次 syscall**、精确 `udp-errors-amd64 ok\n`、stderr 空。
合计 **286 ms**、CPU **261 ms**、peak **4.5M**、swap **0B**。

另外 Mac 交叉编译的 Rust 原生 net 定向测试在 PVE **3 项**通过，覆盖 connect 后
启用、零容量、短 buffer 和内部 DNS 回归；34 ms、peak 1.7M、swap 0B。Apple 原
DNS/error-option 两项通过（先前 socket EPERM 在授权网络环境重跑），Apple/Linux
amd64 net 严格 clippy、Linux/ARM musl check 通过。初版 Linux musl 编译暴露 native
msghdr/cmsghdr 长度字段为 u32，已改成显式 host-width 转换并重新构建验证。

所有产物在 Mac 编译，PVE 仅运行，测试单组由私有低优先级 cgroup 管理，
CPUQuota=100%、CPUWeight=1、Nice=15、MemorySwapMax=0、KillMode=control-group、
LimitCORE=0。原生/KVM 用例 MemoryMax=256M、TasksMax=64、60s/55s 超时。修复组
之后宿主 running、available 1223 MiB、memory PSI 三项平均值 0。

首次尝试以 `trames run --store` 打开命名环境底层 store，被独立 store 的 import
格式校验拒绝，未运行 guest；没有伪造 marker。随后新增 `amd64-store` 诊断 example
通过 Vfs::open_disk 的单写租约读取已停止的私有 store，执行原始 glibc，记录真实
syscall。常规命名环境仍走产品原生命周期。

[记录目录](amd64-udp-errors-20261204/) 保存基线、修复、构建身份与原始追踪。

修复后的常规 CLI 命名环境 DNS 复测全部通过：原 resolver 内容未变，glibc
`getent ahostsv4 deb.debian.org` 退出 0，随后 stop/inspect 确认停止；共 7 条命令。
耗时 29.091 s、CPU 28.911 s、peak 31.6M、swap 0B，宿主 running，available
1206 MiB。产品 Linux/amd64 两个诊断 example 与常规 CLI 严格 clippy、定向格式、
Python/Node 语法和 boundary gate 通过。

`validate-amd64-apps.py` 通过原生命周期逐步执行 DNS、apt update、apt install 与
Python/Node 工作负载；每次保存 argv/退出码/stdout/stderr，finally 停止环境。
`--apt-timeout` 默认 300 秒，可按弱机器性能调整；外层仍需有界 cgroup。Python/Node
fixture 覆盖线程、子进程、文件、mmap/SQLite 或异步 I/O、loopback TCP。
当前 DNS/错误队列已验证；在线包索引、实际安装与这些应用 fixture 另记后续结果，
不能从本页的通过结果推断它们已经通过。

后续常规 CLI 的 apt update 不再报 DNS 错误，输出开始获取 trixie InRelease
（140 kB），但在 300 秒内未结束。记录为 **timeout**，并非通过；stop/inspect
都成功，service 5min 1.836s、CPU 5min 1.332s、peak 63.8M、swap 0B，宿主 running、
available 1222 MiB、PSI 平均值 0。尚未证明索引下载/签名校验完成，未启动软件包
安装。驱动后续改为直接写 stdout/stderr 文件，保留运行中与外层超时的部分输出；
仅调整观察方式不重复已通过的整套验收。

进一步诊断均只运行私有 store 中的 apt，未安装宿主工具：首次 40 秒保存 1681
条 syscall 的有限样本/尾部/计数，helper 已读出 65536+65536+9348 字节，随后
utimensat/lchown/chmod 等完成，但未结束。诊断驱动按期限杀掉自己的进程；外层
服务退出 0 只表示记录成功，guest exit=-9/timeout=true，**不是验收通过**。

后续各 25 秒采样同一测试进程的 /proc 线程状态，第三次短暂停止自己创建的 CPU
线程读取寄存器后立即恢复。本机 ELF 符号表定位样本，未附加其他服务。第二次
3.00→23.33 秒，trames-cpu-0 的 user ticks 220→1937、system ticks 28→330，
guest ticks 3→37；主线程停在 epoll，disk 线程主要停在 futex。第三次 5 个 PC
样本落在 page-table 枚举/BTree 查找、FP 状态清零及 Session snapshot 等位置。
这些采样支持宿主准备/上下文处理占主导，但样本少，尚不能证明唯一根因。

下一项：验证 amd64 大程序、多 mm 切换时 shadow mapping 清理/重建与 2 ms 时间片
的关系，排除准备工作反复耗尽量子造成无进展。保持已有显式 deadline、外部 kick
和跨短 syscall 复用预算契约；不以无限延长 apt 超时替代修复。该诊断节点尚未修改 CPU
调度实现；后续修复与验收见 [amd64 地址空间记录](amd64-address-spaces-20261204.md)。
