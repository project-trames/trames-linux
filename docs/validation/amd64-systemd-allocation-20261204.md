# amd64 文件预分配与 journald 接入

2026-12-04，独立 `research/amd64-kvm`，Runtime
`8d7ac7ab02972b2da5821b00a5e46865b824aeaa`。

## 修复

上一轮 journald 已越过 personality 安全设置，但 seqnum 初始化返回 ENOSYS。
原版 seqnum 路径在 mmap 前调用 posix_fallocate_loop，独立 guest memfd 上的
amd64 fallocate 285 也实测返回 ENOSYS。本轮将其接到原共享文件操作 47；mode
按 int 取低 32 位，offset/length 保留 LP64。原始入口身份仍用于 seccomp 等 policy。

没有新增 ISA 运行时选择、解释器或额外文件分配算法。复用原 inode、存储预算、
权限、映射和错误处理。共享实现目前支持普通分配和 KEEP_SIZE；打洞等其他模式
仍返回 EOPNOTSUPP，本轮不宣称完整 fallocate 模式覆盖。

## 定向验证

两种 guest profile 各 37 项 ABI 测试及严格 Runtime clippy 通过。新增测试检查实际
文件内容和当前位置、u32 mode、KEEP_SIZE、错误范围与不支持的打洞模式不会破坏
原文件。Apple host 的 amd64 product、Linux/ARM product 构建和 Linux/amd64
CLI / Session example 严格 clippy，以及 Rust/C/Python 与 pin boundary 检查通过。

新增 `amd64-session-allocation.c`，同一 ELF 在 PVE 原生 Linux 与真实 amd64 KVM
Session 中验证：

- posix_fallocate 后 MAP_SHARED 可访问原字节和新零区，写回与 pread 一致。
- KEEP_SIZE 在 EOF 后分配不改大小或文件偏移；后续扩展不破坏已有映射。
- EOF 内再次预分配不截断文件或丢掉映射内容。
- mode 高 32 位截断；零长度/负偏移 EINVAL、溢出 EFBIG、未知模式 EOPNOTSUPP、
  只读 FD EBADF、pipe ESPIPE。

两端精确输出 `allocation-amd64 ok\n`，KVM stderr 空、退出 0、36 次 syscall。
整组 314ms、CPU 293ms、peak 5.2M、测试 swap 0B。所有构建在 Mac；PVE 只运行，
原生测试仅创建、删除私有目录中的小文件。

## 原版 systemd 重试

**原版 systemd 的服务生命周期与关机 ExecStop 验收通过；启动状态仍为 degraded。**

journald 已发送 READY=1，D-Bus 已启动。`systemd-service` 退出 0，输出
`SYSTEM_STATE:degraded`，唯一失败单元为 `systemd-initctl.socket`，原因是创建
`/run/initctl` FIFO 返回 ENOSYS。没有屏蔽该单元；下一步接通 mknod/mknodat。

自定义原版 systemd oneshot / RemainAfterExit 单元通过 daemon-reload、start、
restart、stop、再次 start，并逐项检查 active/inactive 和 ExecStart/ExecStop 标记。
之后正常 `env stop` 返回 0，systemd 模式的 inspect 证明 guest exit 0 / error null。
重启 shell 模式后读取持久化文件，得到精确三行 `stopped`，证明最后的活跃服务
在关机期间也执行了 ExecStop。该步骤、最终停止和恢复检查均退出 0。

诊断脚本最后删除临时 debug 配置并停止 guest；独立 inspect 确认 stopped / shell。
整组 229.063s、CPU 227.839s、peak 190.9M、测试 swap 0B。测试仍为私有 registry、
guest 1 CPU / 512MiB；cgroup CPUQuota=100%、MemoryMax=896M、MemorySwapMax=0、
TasksMax=128、RuntimeMaxSec=420s、Nice=15。宿主健康原始输出见附件。

有一条额外只读 list-jobs 诊断与验收收尾并发，返回 Transport endpoint is not
connected；此时主驱动已完成服务验证并进入关闭/恢复流程，不据此判定启动失败。
控制台附着在关机时断开，因此成功关机依据是 CLI 返回、systemd-stopped inspect
和持久化 ExecStop 标记，而非要求控制台捕获最后一行。

CLI SHA-256：`e555f12a4d2a106d9513c9e3dc2fc6260cedfada9887f901b901c5035a37b846`。
[构建、硬件对照、完整服务生命周期与宿主健康记录](amd64-systemd-allocation-20261204/)。

后续 mknod/mknodat 接通后，[正常配置 running、零失败单元和完整生命周期验收](amd64-systemd-running-20261204.md)已通过。
