# amd64 systemd generators：capabilities 与挂载入口

后续 personality 与 guest halt 接入见 [进程控制验证](amd64-systemd-process-controls-20261204.md)。

2026-12-04，独立 `research/amd64-kvm`，Runtime pin
`fa8e2ca0cc02045670571a97ac502dd7685ca004`。

## 原因与修复

上一轮的 `Protocol error` 是子进程退出失败的上层报告。临时开启 guest systemd
console debug 后确认：`sd-gens` 已成功 fork，随后 capability 查询与根目录
`MS_SLAVE` 挂载传播变更均返回 ENOSYS，子进程退出 1。

[systemd v257 的 generators 调用](https://github.com/systemd/systemd/blob/v257/src/core/manager.c)
与 [safe_fork 的等待逻辑](https://github.com/systemd/systemd/blob/v257/src/basic/process-util.c)
提供了定位入口；具体失败来自本环境保存的原始 debug 日志。

按 [Linux v6.14 amd64 syscall 表](https://github.com/torvalds/linux/blob/v6.14/arch/x86/entry/syscalls/syscall_64.tbl)
补齐四个入口：capget 125 → 90、capset 126 → 91、mount 165 → 40、umount2 166 → 39。
前两者复用原有版本化 u32 capability 数据与 credential 所有权；后两者复用 guest VFS
的原挂载、传播和命名空间实现。umount2 的 int flags 截断到低 32 位。

原 amd64 syscall 身份仍交给入口 policy；架构选择在编译期，没有新解释器、运行时
ISA 选择、新协调线程或额外权限层。未关闭 systemd 沙箱或改写 guest systemd。

## 验证

- Runtime 两种 guest profile 各 35 项 ABI 测试与严格 clippy 通过。新增用例验证
  capability 数据 canary、实际权限修改、非法高位地址以及挂载/卸载的真实状态。
- Apple host / amd64 product 与 Linux/ARM product 的定向构建检查、Linux/amd64
  CLI 与 Session example 严格 clippy、C/Python 语法、Rust 格式与 pin boundary 检查通过。
- 新增 `amd64-session-sandbox.c`；同一静态 ELF 在原生 Linux 和真实 amd64 KVM
  Session 运行，检查 capget 版本协商、数据边界、EFAULT、fork 后权限独立、
  unshare mount namespace、MS_SLAVE、tmpfs 隐藏原目录、移除 CAP_SYS_ADMIN 后
  mount/umount2 返回 EPERM、恢复 effective 权限后可卸载、父进程不见子挂载。
  原生子进程先成功 unshare 再改挂载，未更改 PVE 原命名空间。
- 两端均精确输出 `sandbox-amd64 ok\n`，KVM stderr 空、退出 0、39 次 syscall。
  整组 304ms、CPU 286ms、peak 5.2M、测试 swap 0B。

所有 Rust 与 ELF 在 Mac 构建，PVE 只执行。测试使用独立 registry 与限额 cgroup；
初次诊断后 guest stopped / shell，临时 debug 配置已删除；宿主 running，available
1235 MiB，memory PSI 三档均为 0。第一次诊断脚本因服务环境缺少 HOME 在启动 guest
前退出，补充基于账户信息的默认值后成功运行；fixture 首次启动因相对入口路径在
systemd-run 端解析失败，改用绝对路径后原生/KVM 验收通过。

## 原版 systemd 重试

修复后原始日志明确记录 `(sd-exec-strv) succeeded` 和 `(sd-gens) succeeded`。
systemd 已越过 generators，加载 unit、创建启动事务并开始运行服务。

**systemd 完整启动、服务生命周期与优雅关机尚未通过。** journald 在
`LockPersonality` 阶段返回 ENOSYS，状态为 `228/SECCOMP`，随后重复重启；
`systemd-service` 命令 240s 超时，尚未输出 SYSTEM_STATE 或执行自定义 service
生命周期断言。下一步需要补齐并验证原生 personality 入口，不能关闭该安全设置。

清理时 systemd 已到达 shutdown.target，但最终 reboot() 仍 ENOSYS，导致
`env stop` 返回 2；这是另一处明确的后续接入缺口。驱动随后确认 guest 已停止、
恢复 shell 配置；外层诊断脚本重新启动 shell 删除临时 debug 配置，再停止成功。
外层脚本退出 0 只表示诊断及清理完成，**不是 systemd 验收成功**。

整组 279.021s、CPU 278.076s、peak 140M、测试 swap 0B。最终独立 inspect
确认 stopped / shell；宿主 running、available 1245 MiB，memory PSI 三档平均值
均为 0。启动诊断 cgroup CPUQuota=100%、MemoryMax=896M、MemorySwapMax=0、
TasksMax=128、RuntimeMaxSec=420s、Nice=15，guest 1 CPU / 512MiB。
旧 append-only env logs 不作为本次失败定位依据；采用本轮独立 boot-console 输出。

Runtime 修复已提交为 `fa8e2ca0`；产品 pin、硬件 fixture 和完整记录配对提交。
CLI SHA-256：`aa43152c3494a3972c50c874a1ef42fc4386ecd2be8b7150f42444eb779085c6`。

[构建、原生/KVM 对照与启动原始记录](amd64-systemd-sandbox-20261204/)。
