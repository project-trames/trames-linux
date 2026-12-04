# amd64 持久环境控制终端与 Ctrl-C

2026-12-04，独立 `research/amd64-kvm`。Runtime pin 保持
`4c15efc3737591046d495eee033adbca670b0fd7`；改动位于 Linux 产品持久环境启动路径。

## 原始失败与修复

常规 `trames -e native shell` 能读写 PTY、显示初始尺寸，但前台 sleep 忽略 Ctrl-C。
确认 `/proc/<child>/comm` 已是 sleep 后仍复现。诊断显示 sleep 的 SID=2、PGID=7、
终端前台组=7，SigBlk=0、SigIgn=6，既没有错误的前台组，也没有屏蔽 SIGINT；
它继承了忽略 SIGINT/SIGQUIT 的设置。启动日志同时出现 dash 的
`can't access tty; job control turned off`。

持久环境 owner 没有宿主 TTY，原 `command.request.tty` 条件跳过了私有控制台。
guest 终端启动器中的 `set -m` 因此失败，异步启动链带入了被忽略的信号。
现在对于具有 NativeTerminals 的 shell 启动模式也启用已有 Runtime 私有终端。
systemd 配置原本已提供控制台，保留其路径；普通无终端 exec 仍使用原请求描述符。
没有修改 guest shell、exec 的信号继承语义、syscall/CPU 后端或引入运行时 ISA 分派。

最初窗口信号用例还存在测试时序问题：在 trap 安装命令打印确认后立即 resize，
信号可在 shell 回到空闲 read 之前到达，trap 到下一次输入才执行。读取诊断证明
尺寸已更新、信号可执行；把空闲场景明确安排在命令返回之后，未修复产物也通过
SIGWINCH 用例。该现象没有被当作本次产品修复的成果。

## 真实 KVM 验证

Mac 交叉编译，PVE amd64 宿主只执行。使用已安装 Debian 的原始 bash、dash、
coreutils，真实宿主 PTY 驱动常规 CLI、console transport 和 guest PTY：

- 初始窗口 31×99；调整为 43×117，验证 guest SIGWINCH trap 及 stty 返回尺寸。
- 先从 /proc 确认前台程序完成 exec，再断言不忽略 SIGINT/SIGQUIT；输入真实 Ctrl-C
  字节，验证 shell 返回状态 130、前台子进程 PID 消失、shell 继续执行命令。
- Ctrl+] 分离，检查会话仍存在且未附着；重新附着同一 ID，验证 shell 环境变量保留。
- shell exit 后会话列表为空。分离与退出均精确核对宿主全部 termios 属性恢复。
- 最终环境 running=false、last_exit=0；没有删掉失败断言或强制把 guest 信号设为默认。

七项检查通过，整组 **6.747s**、CPU **6.387s**、peak **44.4M**、测试 swap **0B**。
宿主 running、available **1212 MiB**、memory PSI 三档平均值 0。测试单元单核额度、
低优先级、MemoryMax=896M、MemorySwapMax=0、TasksMax=128、RuntimeMaxSec=180s；
guest 1 CPU / 512MiB，私有 registry，最终停止。

Apple/ARM host 的 amd64 product 编译检查、Linux/ARM product 编译检查通过。
本轮不以交叉编译代替 ARM 硬件验收，也不声称 systemd、长期运行或图形/媒体完成。
Linux/amd64 严格 clippy、改动 Rust 格式、Python 语法、boundary gate 和 diff 检查通过。

修复后同一 CLI 重新运行 Python/Node 服务生命周期，四轮及六条 CLI 命令全部通过，
精确 stdout `services-amd64 ok\n`，最终 stopped。整组 **100.360s**、CPU **99.107s**、
peak **224.9M**、测试 swap **0B**；宿主 running、available **1213 MiB**，memory PSI
三档平均值均为 0。此回归针对改变的持久环境启动路径；未重复无关包安装、CPU、
图形或媒体全套验收。

[原始失败、修复后 transcript、进程信号状态与构建记录](amd64-terminal-20261204/)。
