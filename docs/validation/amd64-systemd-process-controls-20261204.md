# amd64 personality 与 guest 关机入口

后续已接通预分配并通过服务生命周期，见 [文件分配验收](amd64-systemd-allocation-20261204.md)。

2026-12-04，独立 `research/amd64-kvm`，Runtime
`f44f0d4b87da1073960d252536fbaf1dae044e77`。

## 接入范围

上一轮 systemd generators 已成功，但 journald 的 LockPersonality 返回 ENOSYS；
关机到达 shutdown.target 后，最终 reboot() 也返回 ENOSYS。

本轮接通 amd64 personality 135 → 共享任务状态 92，reboot 169 → Session 142。
编号依据 [Linux amd64 表](https://github.com/torvalds/linux/blob/v6.14/arch/x86/entry/syscalls/syscall_64.tbl)。
[systemd v257 的 personality 限制](https://github.com/systemd/systemd/blob/v257/src/shared/seccomp-util.c)
仍由原程序安装；没有删除安全设置、修改 unit 或伪造服务成功。

personality 复用原每任务状态与 uname 兼容标志，不切换执行 ISA。现有不支持的
32-bit 执行域和需要另一种访存/信号 ABI 的标志仍返回 EINVAL。reboot 复用原
CAP_SYS_BOOT、magic/command 检查、guest 生命周期清理；支持 guest halt/poweroff，
现有不支持的 restart 等命令仍返回 EOPNOTSUPP。没有调用宿主 reboot 或电源 API。

## 定向验收设计

- 两种 guest profile 的 ABI 测试检查实际 personality 状态、u32 参数、拒绝后状态
  不变及 reboot 原始入口身份。原始 policy 仍看到 amd64 编号和未截断参数。
- personality 同一 ELF 在原生 Linux 和真实 KVM Session 中检查 fork 后状态独立、
  UNAME26 及恢复，再安装锁定 personality 的 seccomp 过滤器：允许设为 0，拒绝
  改值、查询和仅高 32 位非零的原始参数，验证 syscall policy 先于参数导入。
- power ELF **从不在宿主原生执行**，测试入口另有 PID 1 与 argv 防误用检查。
  仅在 KVM guest 中测试权限不足 EPERM、错误 magic/command EINVAL、不支持的
  restart EOPNOTSUPP，以及仍有子进程时 halt/poweroff 结束原 Runtime；成功调用
  不得返回，Session 退出码必须为 0。1、2 worker 各执行两种关机。

上述硬件用例全部通过：personality 精确输出 `personality-amd64 ok\n`、29 次
syscall；四次 guest halt/poweroff 各 33 次 syscall，均返回 Session exit 0，
stderr 为空，成功关机 syscall 后的失败断言未执行。整组 549ms、CPU 499ms、
peak 5.6M、测试 swap 0B。Rust 和 ELF 在 Mac 交叉编译，PVE 只运行。

两种 guest profile 各 36 项 ABI 测试与严格 Runtime clippy 通过，Apple host 的
amd64 产品检查与 Linux/ARM 产品检查通过。未重跑不受影响的完整图形/CPU 验收。

## 原版 systemd 验收

**完整启动和自定义服务生命周期仍未通过；原版 systemd 的 halt 清理路径已通过。**

journal 服务已越过原来的 `228/SECCOMP` 失败，执行到 journald 主程序，报告
ERRNO=38 后退出 1。为了获取自己的错误日志，在同一限额 guest 内另起了独立
`trames-amd64-diagnostic` 日志 namespace，以 `SYSTEMD_LOG_TARGET=console` 输出；
该进程正常返回失败 1，明确报告 `Failed to map main seqnum file: Function not implemented`。
没有重启或修改原 unit，也没有解除其沙箱；独立 namespace 的 /run 数据随关机清理。

[原版 seqnum 初始化](https://github.com/systemd/systemd/blob/v257/src/journal/journald-server.c)
先调用 posix_fallocate_loop，再 mmap。共享 mmap 已接通；本轮另外在 guest 的
临时 memfd 上调用原始 amd64 fallocate 285，实测 `-1 errno 38`，并确认当前
amd64 路由缺少该入口。下一步接通原共享文件分配实现并验证文件/映射语义。

`systemd-service` 在 240s 超时，没有运行到服务 start/restart/stop/ExecStop 标记
断言。驱动清理中的 `env stop` 本次返回 0，原版 PID 1 到达 halt.target，发出
`EXIT_STATUS=0`、`X_SYSTEMD_SHUTDOWN=halt` 并结束；紧接着 inspect（仍为
systemd 模式）确认 stopped、last_exit code 0 / error null。之前 reboot ENOSYS
和 Critical error 已消失。这验证了失败启动后的 systemd 关机，不替代尚未完成的
成功启动后的服务持久化 ExecStop 验收。

外层诊断脚本恢复 shell、删除临时 debug 配置、再次停止。最终独立 inspect 确认
stopped / shell / exit 0；外层退出 0 表示诊断和清理成功，不是启动验收成功。
整组 268.492s、CPU 267.585s、peak 153.4M、测试 swap 0B。PVE 宿主仍 running、
available 1254 MiB，memory PSI 三档平均值均为 0。

本轮仍用私有 registry、guest 1 CPU / 512MiB，启动 cgroup CPUQuota=100%、
MemoryMax=896M、MemorySwapMax=0、TasksMax=128、RuntimeMaxSec=420s、Nice=15。
独立诊断 exec 的 guest 工作也在该 owner 的同一限额内运行。

Linux/amd64 CLI 与 Session example 严格 clippy、C/Python 语法、Rust 格式与 pin
boundary 检查通过。CLI SHA-256：
`733eab7e603f9fd66e17e4f673fcf1bff39d8bb5b445398a3cf4e60f76aafa48`。

[构建、原生/KVM、systemd 启停及宿主健康记录](amd64-systemd-process-controls-20261204/)。
