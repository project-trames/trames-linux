# amd64 Session 音频桥接入

2026-12-04，独立 `research/amd64-kvm`，Runtime
`9697286aef1847ed82705ddda048e90407a97abe`。

本轮把已验证的 KVM 媒体入口接到生产 Session 的音频资源路径。真实 guest
调用、权限拒绝、线程和 fork/exec 已通过；没有打开宿主 PCM 设备，尚不能将此
结果视为 ALSA 插件安装或播放/录音验收。GPU/video/pure-native 配置继续拒绝。

## 实现

- 原生调用独立读取 SysV RDI/RSI/RDX，不再经过 Linux syscall 参数角色解码。
  返回 RAX、fallback RDX，推进四字节私有陷入槽，再由硬件执行 RET。
  ARM 保持原参数/返回约定，选择完全由编译期 profile 决定。
- Registry 复用原可执行内存接口、页身份/版本和授权缓存，检查完整 17 字节 stub，
  包括 RET。缓存区分 ARM/amd64 契约，防止另一种指令形态命中既有授权。
- x86 指令允许未对齐、跨页。使用原对齐 executable fetch 接口逐段核对实际字节；
  页身份查询对齐到对应指令字，不放宽执行权限，也不更改普通访存同步模型。
- Session 根据显式音频选项宣告 auxv profile/caps；音频记录及内部指针通过编译期
  amd64 user-memory view。音频资源仍由原 Context 和事件接口管理。
- `trames-audio/guest/calls-amd64.S` 提供规范 SysV stub，硬件验收 ELF 直接链接
  该文件。尚未改动 ALSA 插件打包流程或命名环境组件开关。

## 验证

Runtime x86 wire/paging 5 项、amd64 Registry native 17 项、原 ARM native 15 项、
Session devices 2 项通过。两种 Session profile 严格 clippy 通过，Apple 和
Linux/ARM product check、Linux/amd64 product 与 Session example 严格 clippy 通过。

原 Registry 测试首次发现页身份查询也要求四字节对齐，修复后重跑通过。产品构建
首次因 Cargo.lock 改动触发 guest CLI 源摘要失效，使用原构建脚本重新生成两种
架构的 manifest/产物后通过，未绕过摘要检查。原始失败日志保留。

PVE 的 amd64-on-amd64 KVM **生产 Session**：

- 分别以 1、2、4 worker 运行：能力查询、未对齐入口、UD2 跨页、参数大小错误、
  不存在的 stream、未授权 capture、非法输出参数全部通过。
- 伪造完整 stub 产生 SIGILL；带高位标签的记录指针产生 SIGSEGV，信号返回后
  正常调用继续成功。关闭音频时没有 auxv 能力，直接调用产生 SIGILL。
- 两个 pthread 并发查询通过；fork 子进程查询及 exec 后再次查询和能力读取通过。
- 三次启用用例分别 51/52/52 次 syscall，禁用用例 8 次；全部退出 0、stderr 空。
  整批 555ms，CPU 518ms，内存峰值 6M，测试 swap 0B。

同一 pin 的四项 CPU 硬件回归也通过：上下文和原 trap 身份、任务权限隔离、
硬件 RET、错误标记拒绝、canonical memory/COW/权限和死循环抢占。
耗时 186ms，CPU 120ms，峰值 1.7M，swap 0B。

全部在 Mac 交叉编译；PVE 仅运行已校验 SHA256 的产物，使用 CPUQuota=100%、
CPUWeight=1、MemoryMax=384M、MemorySwapMax=0、TasksMax=64、RuntimeMaxSec=90s、
Nice=15 的独立 systemd 服务。结束后宿主 running，可用内存 1248MiB，memory PSI
10/60/300 秒均值为零；未启动命名环境，未安装宿主包或变更宿主媒体配置。

构建入口为 `scripts/build-amd64-session-tests.py --audio-only`，沿用该脚本的
out/llvm-ar/musl-include/musl-lib 参数。验收 ELF 含私有 UD2/TR 指令，**仅在 guest
中执行**；run-tests.sh 没有 native-host 对照执行。底层回归使用
`scripts/build-amd64-kvm-tests.py --media-entry-only`。

[构建日志、硬件结果、产物摘要与宿主状态](amd64-audio-session-20261204/)。

## 后续

继续将 amd64 stub 接入 ALSA 插件构建和发行资产，再验证实际 PCM 后端的
open/configure/write/read/poll/close 生命周期。完成这些验证后再开放相应产品组件，
不能把本轮能力查询和拒绝路径测试当作播放/录音已完成。
