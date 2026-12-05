# amd64 后端的原始 syscall 身份

2026-12-04，`research/amd64-kvm`，基于 `b3fe8ce`，Runtime 精确 pin 为
`518d825c`。仍限于 amd64 on amd64 / AArch64 on AArch64，未加入 amd64 解释器。

真实 `x86_64::Cpu` 现在满足 `X86_64Cpu` 的编译期约束，通过 GP bank 借用提供
syscall 编号、六参数和结果访问。编号来自独立的 `orig_rax`，结果来自 RAX；
没有模拟 ARM 的 x0/x8 或复制完整 FP/TLS 状态。

KVM monitor mailbox、保存和恢复同时传递原始编号。返回途中保留，实际用户态
异常或抢占清除。内部修复的 shadow #PF 保持原任务身份和上次 Linux fault 元数据，
不把分页实现细节发布给 task。Runtime 的 staged sigreturn 已同步处理旧编号禁用。

本地交叉编译后上传至 PVE，在原保护配置内串行验证：

- 6 项实际 CPU/engine 回归通过，新增断言覆盖 syscall 结果写入、原始编号、
  UD2 用户异常和实时用户循环抢占；保留 pending hard/hidden soft event 隔离、
  byte lease 恢复、assignment timer 和 canonical Memory/COW/权限测试。
- 实际 ELF 通过，24 次 Linux syscall、2 次 sigreturn，FP/GPR、稀疏映射、
  COW 和 worker 销毁后的内存存续均通过。完整 production Session 尚未连接。
- 服务耗时 414ms，CPU 293ms，峰值 3MiB，测试 swap 0。单 vCPU，沿用 1 核 quota、
  896MiB 上限、60s 时限。结束后宿主 running，memory PSI averages 为 0，
  available 内存约 1241MiB。没有远端构建、安装或修改宿主服务。
- Apple ARM 和 Linux ARM musl 的 `trames-kvm --all-targets` 检查通过；
  Linux amd64 musl 的 `--all-targets` 严格 Clippy 通过，vendor 原有警告保留。
  未改变的原存储/计时器支持测试复用上一批结果。

构建摘要、逐项运行和跨平台日志见 [记录目录](amd64-syscall-roles-20261204/)。
下一步继续拆开共享内核中 ARM 固定的信号续体和 ptrace retained state，再接 Session。
当前提交只更新隔离研究分支和对应 pin。
