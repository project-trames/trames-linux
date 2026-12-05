# amd64 FIFO 创建与 systemd running 验收

2026-12-04，独立 `research/amd64-kvm`，Runtime
`2817fb83a298511061a61e0f3e0f394ae2218621`。

上一轮预分配接通后，原版 systemd 服务生命周期、关机 ExecStop 已通过，但状态
为 degraded，唯一失败项是 systemd-initctl.socket 创建 /run/initctl FIFO 返回 ENOSYS。
本轮接通原生 mknod 133 与 mknodat 259 到原共享 namespace 操作 33；legacy 参数
补 AT_FDCWD，mode/device 按原生 u32 导入。设备模型、FIFO、权限与目录操作继续
使用原实现，架构选择仍在编译期。

验证新增真实 FIFO/虚拟设备 ABI 用例，原生与 KVM 相同 ELF 验证 FIFO、相对 dirfd、
umask、重复创建、非法路径/FD/类型、普通文件创建、fork 写入、unlink 后描述符存活。
原生 fixture 不创建字符设备；/zero 设备号与行为仅在本地虚拟 VFS 单元测试覆盖。

本轮将服务脚本从接受 degraded 收紧为要求 `systemctl is-system-running --wait`
返回 running，且失败单元列表为空，再执行原 start/restart/stop 和关机 ExecStop
持久化验证。上一轮 degraded 的结果保留为历史记录，不重标为 running。

两种 guest profile 各 38 项 ABI 测试与严格 clippy 通过；Apple host 的 amd64
product、Linux/ARM product 构建检查、Linux/amd64 CLI 和 Session example
严格 clippy、Rust/C/Python/SH 与 pin boundary 检查通过。

同一 FIFO ELF 在原生 Linux 与真实 KVM Session 验收通过，精确输出
`nodes-amd64 ok\n`，KVM 退出 0、stderr 空、44 次 syscall。整组 302ms、CPU
281ms、peak 5.4M、测试 swap 0B；全部产物在 Mac 构建，PVE 只运行。

## 默认 systemd 验收

使用正常日志配置，未临时开启上一轮的 manager debug；独立 guest 文件检查证明
临时配置不存在。原版 systemd 启动状态为 **running，失败单元 0**，initctl FIFO
已正常创建。完整 13 步均退出 0。

服务通过 daemon-reload、start、restart、stop、再次 start，精确输出
`systemd-service-amd64 ok\n`。正常关机后 inspect 的 guest exit 为 0 / error null；
恢复 shell 模式并重启读取持久化文件，精确得到三行 `stopped`，证明关机执行了
最后一次 ExecStop。最终 inspect 确认环境已停止且 boot.mode 为 shell。

整组 200.720s、CPU 199.832s、peak 182.6M、测试 swap 0B。guest 1 CPU / 512MiB，
宿主 cgroup CPUQuota=100%、MemoryMax=896M、MemorySwapMax=0、TasksMax=128、
RuntimeMaxSec=420s、Nice=15。结束后 PVE 状态 running，可用内存 1237MiB，
memory PSI 的 10/60/300 秒均值均为 0。

本轮证明原版 systemd 基础服务管理和正常关机成立；到达 graphical.target 仅为
systemd 的目标状态，不代表桌面、GPU、音频或视频产品能力已验收。

CLI SHA-256：`ebaa3f8f7690856547eaa5d617972aac50ffb68fc59859384da1250c0143104d`。
[构建、原生/KVM 对照、完整服务流程与最终宿主状态](amd64-systemd-running-20261204/)。
