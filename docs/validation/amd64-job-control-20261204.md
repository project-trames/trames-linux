# amd64 终端作业控制

2026-12-04，独立 `research/amd64-kvm`。复用 Linux `f3800d2` 的 Mac 交叉编译 CLI，
Runtime pin `4c15efc3737591046d495eee033adbca670b0fd7`。本轮仅扩展真实宿主 PTY
验收脚本，未修改产品或 Runtime，未新增架构分派或编译产物。

在 PVE amd64 KVM、已有 Debian 原始 bash/dash/coreutils 中验证：

- Ctrl-Z 暂停前台任务，shell 返回 148（128+SIGTSTP）；/proc 状态为 T，终端前台组
  回到 shell，`jobs -sp` 返回同一任务 PID。
- `bg` 返回 0，原任务恢复到 S/R，前台组仍属于 shell。
- `fg` 将原任务组恢复为终端前台组；Ctrl-C 后 shell 返回 130，任务被回收。
- 后台 `cat` 读取终端时进入 T，`wait` 返回 149（128+SIGTTIN），不是仅检查任意停止。
- 将同一个 cat 切回前台，验证终端输入的行规程回显和 cat 输出；Ctrl-D 后退出 0、
  PID 消失。恢复与暂停通过真实 /proc 状态确认，等待有上限，不依赖固定启动延时。

原窗口尺寸、SIGWINCH、信号继承、Ctrl-C、分离/重连、shell 状态保留、host termios
恢复和最终 shell 退出检查仍通过。共 **12 项**检查、六条生命周期记录全部成功，
最终会话列表为空、环境 stopped / last_exit=0。

最终整组 **10.178s**，CPU **9.823s**，内存峰值 **46.3M**，测试 swap **0B**。
宿主 running、available **1219 MiB**，memory PSI 三档平均值均为 0。guest 为
1 CPU / 512MiB；宿主私有 cgroup CPUQuota=100%、MemoryMax=896M、MemorySwapMax=0、
TasksMax=128、RuntimeMaxSec=240s、Nice=15。没有修改其他宿主服务。

Python 语法、runtime pin boundary 和 diff 检查通过；复用源码未变的上一轮
Apple/Linux 构建、clippy 和服务验收。该结果不覆盖多进程 pipeline 作业、孤儿组、
systemd guest 启动、长期稳定性或图形/媒体。

[原始 transcript、/proc 状态、结果与产物散列](amd64-job-control-20261204/)。
