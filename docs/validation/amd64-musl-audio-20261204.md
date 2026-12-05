# amd64 Alpine/musl 音频

2026-12-04，独立 `research/amd64-kvm`。Runtime pin 保持已验证的
`20abebe9f93eb5981b8be870b7669fcda6b0ef7f`，本批不修改 Runtime 执行逻辑。

Alpine/musl 的同一份 ALSA 客户端分别原生运行和在 amd64 KVM guest 中运行，
播放样本逐字节相同，录音、授权拒绝和命名环境安装/重启均通过。此次根目录由
官方 Alpine 包构造，是音频所需的最小根目录，不是一次完整 Alpine 桌面验收。

## 构建与来源

- Alpine v3.22 main/x86_64：musl/musl-dev 1.2.5-r13、alsa-lib/alsa-lib-dev
  1.2.14-r0、busybox 1.37.0-r21。通过官方 HTTPS 索引下载，校验 APK 控制流
  SHA1 与索引一致，再校验数据流 SHA256 与控制元数据一致；另记录整个包的
  SHA256。没有执行包安装脚本，也没有在 PVE 安装或替换软件。
- 构建器增加 `--musl-sysroot`，在 Mac 上编译 musl 客户端、规范 amd64 guest
  stub/ioplug、文件读取测试工具及 native reference 的 musl clock PCM。
- guest ELF 的解释器是 `/lib/ld-musl-x86_64.so.1`，依赖 libasound.so.2 和
  libc.musl-x86_64.so.1。插件位于 `/usr/lib/alsa-lib`，资源包使用
  `guest/amd64/musl`；依旧由编译期 ISA 的原安装器处理。
- PVE 上的 Runtime CLI 仍是 GNU 动态链接，宿主音频后端使用已有 glibc ALSA
  及预编译 GNU clock PCM。musl 原生对照通过包内 loader 启动，使用包内 musl
  ALSA 和单独的 musl clock PCM，不混用 libc 的插件。
- 验收参数记录在有 SHA256 校验的 audio-profile.json。这里只参数化构建和
  验收脚本，没有给生产执行路径添加 ISA 标签、动态分派或额外检查。
  构建器拒绝在已有另一种 guest loader 的输出目录中混合两套 libc。

首次 native 对照失败是因为测试 loader 使用相对库搜索路径，ALSA 获取到
相对的自身模块路径后错误拼入 ALSA_PLUGIN_DIR。改为包内库的绝对搜索路径后
native 和 KVM 都通过。失败日志保留，没有把此测试启动问题归因于 Runtime。

## PVE 实测

普通 CLI 的八项 PCM 对照/拒绝检查全部通过：

- native、KVM 1 worker、KVM 4 worker 各播放 960 帧，S16_LE、48kHz、双声道。
  每次 guest 执行前删除旧输出，实际 3840 字节同时与 native 和明确样本序列
  比较，SHA256 为 `fbda3880735221a64bb3503bdfebb3bf8af25a37afb6214a76722ebf0360d1cc`。
- native 与 KVM 1/4 worker 各录音 960 帧，客户端逐字节检查 0x5a。clock PCM
  使用真实 timerfd 并配置首次通知过滤；客户端完成阻塞读取，不将此短样本
  视为时序或延迟测量。
- 默认关闭时 ENODEV、仅授权输出时录音 EACCES；检查具体错误文本和退出码。
- 1.567s，CPU 1.478s，内存峰值 13.2M，测试 swap 0B。

musl 命名环境五组生命周期检查全部通过：

- 关闭音频时不安装插件或配置。
- 开启但资源缺失/提供 ARM 插件时，启动明确失败。
- 开启输出后自动安装 musl 插件，播放数据与 native 相同，录音被拒绝。
- 写入自定义配置，停止并切换到仅输入，在没有 bundle 的条件下重启，复用
  已安装插件；录音正确，播放被拒绝，插件/配置字节保持一致。
- 关闭音频后撤销能力，保留插件和用户配置。
- 6.018s，CPU 5.259s，内存峰值 40.4M，测试 swap 0B。

同一最终脚本的 glibc PCM 八项与命名环境五组回归也全部通过：10.643s，
CPU 9.812s，峰值 42.1M，swap 0B。Runtime 源码没有改动，复用此前通过的
Apple/ARM/Rust 单元与静态检查结果，没有重复完整 syscall、CPU 或系统服务矩阵。

各批顺序运行，CPUQuota=100%、CPUWeight=1、MemoryMax=512M、MemorySwapMax=0、
TasksMax=64、RuntimeMaxSec=90s、Nice=15。只使用 file/null 和测试 clock PCM，
不打开物理声卡。命名环境使用一次性 registry/XDG 目录，完成后停止并删除。
确认首次失败只遗留本批临时 systemd 单元标记后，仅对该单元 reset-failed；
结束宿主 running、零 failed 单元，内存 PSI 均值为零。

## 复现与边界

在原 GNU host sysroot 外准备上述 Alpine musl/ALSA sysroot，然后：

```sh
CARGO_TARGET_DIR=../alsa-gnu-build python3 scripts/build-amd64-audio-tests.py \
  --sysroot ../alsa-sysroot --musl-sysroot ../alsa-alpine-sysroot \
  --out ../musl-audio-acceptance --shell ../alsa-alpine-sysroot/bin/busybox \
  --llvm-ar /path/to/llvm-ar
```

上传 bundle 后，在受限服务内依次执行 `validate-amd64-audio.py` 和
`validate-amd64-audio-environment.py`。两者均首先校验包内 SHA256SUMS；guest
私有指令只在 KVM 中运行，native reference 选择宿主软件 PCM。

glibc/musl 的软件音频 API 和命名环境路径已具备实测证据。物理声卡、长时负载、
延迟与 A/V 同步仍未验收；Vulkan/video/pure-native 仍属于后续 amd64 接入范围。

[包来源/摘要、构建记录、首次失败、最终双 libc 硬件结果和宿主状态](amd64-musl-audio-20261204/)。
