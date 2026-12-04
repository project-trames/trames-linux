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
