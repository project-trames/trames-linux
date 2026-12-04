# amd64 systemd 启动接入：统计、UTS、inotify 与控制台

后续已定位并修复 generators 缺口，见 [capabilities 与挂载接入](amd64-systemd-sandbox-20261204.md)。

2026-12-04，独立 `research/amd64-kvm`，最终 Runtime pin
`af34d37e0a782ef9afefa474a5f772e885a35a42`。**systemd 尚未完整启动，服务管理及
优雅关机尚未通过**；本轮把启动从物理内存断言推进到 generators 沙箱创建阶段。

## 软件包与实际缺口

在原私有 Debian guest 中通过原版 apt 安装 systemd、systemd-sysv、dbus 及依赖，
共十包、下载 5951 kB、增加 18.7 MB。安装、dpkg audit、包状态及版本查询全部通过，
九条 CLI 记录退出 0。systemd 为 `257.13-1~deb13u1`，D-Bus 为 `1.16.2-2`。
整组 302.667s、CPU 301.132s、peak 336.2M、测试 swap 0B；没有在 PVE 宿主安装包。

首次启动提前退出 255。systemd 准备流程创建了 VFS 控制台，但产品未启用 Runtime
的 PTY Adapter，导致控制台输出无法排出。现在 systemd 路径也启用原有适配器；
修复后真实 CLI 附着可见原始 systemd 日志。没有改写 guest 应用或替换完整 Linux 内核。

随后逐项确认并修复：

- Runtime `cb2cf430`：amd64 sysinfo 99 → 原 Session 179，读取原实时统计提供者，
  使用原 112-byte LP64 记录；sethostname 170 / setdomainname 171 → 原 UTS 操作
  161 / 162，复用权限、int 长度与复制错误规则；unshare 272 → 原命名空间操作 97。
- Runtime `af34d37e`：inotify_init 253 清除不存在的参数后接原 26；init1 294 → 26、
  add_watch 254 → 27、rm_watch 255 → 28。复用原描述符、事件队列及 watch 生命周期。
- 入口 policy 仍看到原 amd64 syscall 身份；架构选择保持编译期，没有新解释器、
  ISA 热路径分派、全局锁、协调线程或设备模拟层。

## 定向验证

两种 guest profile 各 33 项 Linux ABI 测试、两种 profile 的严格 Runtime clippy
通过。新增用例将原生入口与真实共享统计、UTS、inotify 资源连接后检查输出和错误，
而非只检查编号表。Apple/ARM host 的 amd64 product 检查、Linux/ARM product 检查、
Linux/amd64 CLI 与 Session example 严格 clippy、Rust 格式、Python/SH/C 语法、pin
boundary 和 diff 检查通过。Rust 及 ELF 全部在 Mac 编译，PVE 只执行。

同一静态 ELF 在原生 Linux 和真实 KVM Session 分别运行：

- system-info：sysinfo 输出 canary、内存单位/容量、libc 物理页数、非法高地址 EFAULT；
  fork 子进程 unshare UTS 后修改 hostname/domainname，检查高位长度截断、错误后内容
  不变及父进程身份未变。原生测试也先隔离 UTS，未修改 PVE 主机名。两端精确输出
  `system-info-amd64 ok\n`，KVM stderr 空、退出 0、27 次 syscall；整组 292ms、
  peak 5.1M、测试 swap 0B。
- inotify：legacy/init1 标志、无效参数/指针、CREATE/MODIFY/CLOSE_WRITE/DELETE、
  短读 EINVAL 后事件保留、空队列 EAGAIN、移除 watch 的 IN_IGNORED。两端精确输出
  `inotify-amd64 ok\n`，KVM stderr 空、退出 0、27 次 syscall；整组 297ms、
  peak 4.6M、测试 swap 0B。

## 最新启动结果与边界

原 systemd 已识别 x86-64、正确设置 hostname，物理页数断言与 inotify 创建失败均
消失。最新失败为：`Failed to fork off sandboxing environment for executing generators:
Protocol error`，随后 PID 1 退出 255。日志仍有非致命 netlink ENOPROTOOPT 与
ctrl-alt-del/reboot ENOSYS 提示；这些以及 generator 子进程的真正退出原因待后续定位。
没有禁用沙箱、屏蔽失败服务或降低断言来宣称启动成功。

服务脚本准备了 PID 1、服务启动/重启/停止及关机 ExecStop 持久化标记的验收，
目前尚未执行到这些断言，不能算通过。驱动保留失败命令记录、捕获启动控制台，
在 owner 提前退出时也检查 stopped 并恢复原 shell 模式。旧 append-only env logs
包含更早的 mapping panic；本次失败依据是各轮独立 boot-console 输出。

最后一次启动尝试 7.217s、CPU 6.876s、peak 65.5M、测试 swap 0B，最终 stopped 并
恢复 shell 配置；宿主 running、available 1214 MiB，memory PSI 三档平均值均为 0。
测试使用私有 registry、guest 1 CPU / 512MiB；启动测试 cgroup CPUQuota=100%、
MemoryMax=896M、MemorySwapMax=0、TasksMax=128、RuntimeMaxSec=420s、Nice=15。

[安装、失败推进、原生/KVM 对照、产物散列和构建原始记录](amd64-systemd-bootstrap-20261204/)。
