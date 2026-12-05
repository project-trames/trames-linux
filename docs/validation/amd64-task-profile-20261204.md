# 真实 KVM 连接原生 IoTask 信号与 ptrace 状态

2026-12-04，`research/amd64-kvm`，基于 `985d946`，Runtime 精确 pin 为
`f5f4aa22800d169195f5abb2d9395f264150f357`。

`trames-kvm/guest-amd64` 转发 Runtime 的编译期 task profile。实际 ELF 例程要求此
feature，构建脚本明确启用它；不会把 amd64 CPU 交给 ARM 的 retained task state。
目标仍是同 ISA 硬件执行，amd64 没有解释器或软件 fallback。

ELF 验收现通过原 `Signals` / `IoTask::start_frame` / staged return 进入 handler 和
恢复用户现场。新增的 debugger setup 也使用同一个 IoTask：原 tracer 调用 GETREGSET/
SETREGSET 改 RBP 与 XMM15，DETACH 将 override 返回原 tracee，再交给真实 KVM CPU。
这些值继续经过 syscall、异常、signal/sigreturn、COW 和 worker 回收验证。

例程增加编译期 `IoTask: Send + Sync` 断言。递归资源图使用与 kernel 一致的
`recursion_limit=512`；解决了默认推导深度导致的 Clippy 假阳性。断言只引用函数项，
不产生执行调用，也未新增 unsafe Send/Sync 实现、锁或服务线程。

验证：

- PVE：所选 amd64 task profile 下 6 项实际 CPU/engine 回归通过；真实 ELF 的
  24 次 Linux syscall、2 次 sigreturn 通过，确认 ptrace GP/FP 修改由硬件执行、
  IoTask 信号进入/恢复、稀疏 mmap/remap、COW 和 worker 销毁后的 Memory 存续。
- 完成编译期断言后只复测受影响 ELF，结果同上。最终 213ms、CPU 197ms、峰值
  3.2MiB、测试 swap 0。原 6 项 CPU、storage retirement 和 deadline 结果直接复用。
- Apple ARM（显式 feature）和 Linux ARM musl（默认 ARM）的 `trames-kvm --all-targets`
  检查通过；Linux amd64 musl 的显式 feature/all-targets 严格 Clippy 通过。
  vendor 原有警告保留。
- 仍用本地编译产物上传，远端串行单 vCPU、1 核 quota、896MiB、60s 上限。
  最终宿主 running、memory PSI averages 为 0、available 约 1217MiB。

运行、构建摘要和平台检查见 [记录目录](amd64-task-profile-20261204/)。
Runtime 的默认 ARM 229 项 + 3 项集成、amd64 206 项及新增 rseq 边界，以及两个
真实 Linux ptrace/sigreturn oracle 的证据在对应 Runtime 提交中。

本批已把真实 CPU 与原 task 信号/ptrace 状态连通，完整 production Session 仍为
ARM 路径。它不能替代多任务 Session、阻塞 syscall、clone/exec 和 debugger 端到端验收。
主产品分支保持原状，继续在独立研究分支完成共享 Session 的编译期 ABI 接入。
