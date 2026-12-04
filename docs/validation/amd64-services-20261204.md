# amd64 Python / Node 服务生命周期

2026-12-04，独立 `research/amd64-kvm`。复用上轮 Mac 交叉编译的常规 CLI，
Runtime pin `4c15efc3737591046d495eee033adbca670b0fd7`，二进制 SHA256 与
[映射查询和应用验收](amd64-memory-queries-20261204.md) 一致。此次仅新增测试脚本，
没有修改 Rust、ABI、KVM transport 或时间片，也没有重装 guest 软件包。

在 PVE amd64 宿主上，以真实 KVM 执行 Debian 已安装的 Python 3.13.5 和
Node v20.19.2。原应用和库指令不作改写，原常规 CLI 执行
`env inspect → config → env start → exec → env stop → env inspect`，六条命令
全部退出 0，精确 stdout 为 `services-amd64 ok\n`，最终 running=false、last_exit=0。

`amd64-services.py` 在 guest 内启动 Python HTTP 服务和 Node HTTP 服务，各两轮：

- 四个客户端线程并发请求，核对 HTTP 状态、完整路径和服务端信号计数；每轮流量
  阶段至少八秒，批次间隔至少 250ms。Python 两轮各 64 次，Node 为 80、88 次，
  另有每轮就绪和信号后的请求。不是长时间稳定性或吞吐基准。
- 每轮两次 SIGUSR1，等待精确响应；第二次在请求完成后再发送，覆盖空闲服务唤醒。
- 服务启动独立进程组并带一个 sleep 子进程；向整个进程组发送 SIGTERM，服务
  关闭监听、确认子进程因 SIGTERM 退出并回收，然后自身退出 0。服务 stderr 为空，
  控制器 stderr 仅有四条轮次统计。
- 验证子进程 PID 已不存在、旧端口拒绝连接；第二轮复用上一轮同一监听端口。

整组 **100.616s**，CPU **99.720s**，内存峰值 **200.9M**，测试 cgroup swap **0B**。
宿主保持 running，available **1223 MiB**，memory PSI 三档平均值均为 0；宿主原有
swap 用量不能误写为零。guest 1 CPU / 512MiB，宿主测试 cgroup CPUQuota=100%、
MemoryMax=896M、MemorySwapMax=0、TasksMax=128、RuntimeMaxSec=300s、Nice=15。
仅使用私有测试 registry 和 loopback 监听，没有修改其他宿主服务。

本机 Python 编译检查、Node 语法检查、runtime pin boundary gate、diff 检查通过。
Rust 与原二进制未变，复用上轮 Apple/Linux 构建和定向测试结果，不重复完整验收。
本轮覆盖应用自行管理的服务生命周期；systemd guest 启动、PTY/终端、长期运行、
图形/音视频与 Windows 宿主仍需各自验证，不能由本结果推断完成。

[原始记录、命令、最终状态与产物/脚本散列](amd64-services-20261204/)。
