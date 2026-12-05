# amd64 命名环境音频组件

2026-12-04，独立 `research/amd64-kvm`，Runtime
`20abebe9f93eb5981b8be870b7669fcda6b0ef7f`。

正常 CLI 的命名环境现在在音频启用时准备匹配 guest ABI/libc 的 ALSA 插件。
PVE 上从无插件开始创建私有环境，安装后播放、切换为仅输入、重新启动和关闭
音频均通过。沿用上一批已验证的宿主 ALSA 软件 PCM，不宣称物理声卡或时延验收。

## 实现

- 既有 `components.audio` / `components.audio_input` 已经传递 Runtime 授权；
  本批补齐启动前资源准备，没有改变配置 schema 或扩大权限。
- Runtime `audio::prepare` 按编译期 ISA 选择 bundle 子目录，按 guest loader
  选择 glibc/musl。未知或同时存在两种 loader 的根目录明确报错。
- 插件从可执行程序旁的 `guest/<ISA>/<libc>` 目录取得；产品支持
  `TRAMES_GUEST_ASSETS` 指定另一 bundle 根目录。只在命名环境音频开启时调用。
- 使用原安装器校验架构、执行原子替换并保留已有 asound.conf。若没有 bundle
  替换文件，读取并校验已安装的插件，保持相同内容的 inode；读取有 4MiB 上限，
  VFS 描述符在成功或失败时均关闭。缺失、无效 ELF 头或错误架构不会被静默忽略。
- 关闭两种音频组件时不查找或修改音频文件；能力按现有 RuntimeOptions 撤销。
  没有新增运行时 ISA 分派、执行线程或资源服务线程。

## 验证

ARM/amd64 两种 Runtime profile 的三项资源准备测试各自通过，覆盖两种 libc
目录、已安装文件复用、用户配置保留、错误 ISA、资源缺失及不明确的 loader。
Runtime distro 严格 clippy、Linux/amd64 GNU product 严格 clippy、Apple product
和 Linux/ARM product check 均通过。编译全部在 Mac 完成。

PVE 的正常 `env create/start/stop`、`config set`、`exec` 路径使用独立临时 registry
和 XDG 配置目录，未操作既有环境或用户服务：

1. 默认关闭音频：从不含插件和 asound.conf 的根目录启动，guest 验证两者仍不存在。
2. 开启输出但资源缺失或提供 ARM 插件：启动明确失败，错误信息符合预期；缺失
   资源失败后环境无运行 owner。错误资源由隔离 override 提供，不改写正常 bundle。
3. 开启输出：自动安装插件和系统 ALSA 配置，原版客户端播放 960 帧，与 native
   软件 PCM 的 3840 字节逐字节相同；capture 返回 EACCES。
4. guest 写入自定义 asound.conf，停止后切换为仅输入，以空资源目录重启；已安装
   插件和配置逐字节保留，录音 960 帧且每字节为 0x5a，播放返回 EACCES。
5. 再次关闭音频并重启：播放返回 ENODEV；插件和自定义配置没有被删除或覆盖。

文件检查通过一个本机预编译的小型 libc 客户端，在 guest 内执行普通 fopen/read，
再由正常 exec 协议取回字节，没有从宿主解析磁盘存储内部格式。测试结束停止
所有临时环境并删除临时 registry。

最终五组用例全部通过：8.190s、CPU 7.383s、峰值 41.9M、测试 swap 0B。
CPUQuota=100%、CPUWeight=1、MemoryMax=512M、MemorySwapMax=0、TasksMax=64、
RuntimeMaxSec=90s、Nice=15；宿主既有 swap 不算作测试 swap。

前两次验收脚本失败分别是临时 systemd 服务没有 HOME/XDG 配置目录，以及
错误地用普通 read-file --store 检查命名存储。修正为隔离 XDG_CONFIG_HOME 和
正常 guest 文件读取后通过，生产音频实现未因此改动。首次失败单元留下的
systemd failed 标记使宿主短暂报告 degraded；确认只有本批两个测试单元后，
仅对它们 reset-failed，最终宿主 running、零 failed 单元，memory PSI 均值为零。
完整失败和最终记录均保留，不把测试脚本错误写成 Runtime 故障。

## 复现与剩余范围

沿用 `scripts/build-amd64-audio-tests.py` 的 sysroot/out/llvm-ar 参数，增加
`--shell /path/to/amd64-glibc-sh`。本次 shell 来自已校验的 Debian amd64 rootfs
内 usr/bin/dash；源归档及 ELF 摘要附在记录中。构建器打包匹配 ALSA 数据、资源
目录和 guest 文件读取客户端。上传后在受限服务内执行
`python3 /absolute/bundle/validate-amd64-audio-environment.py`，首先验证 SHA256SUMS。

普通前台音频调用和上一批样本验收结果保持有效，本批只增加命名环境的冷启动
安装行为。musl 的准备/安装已有单元覆盖，实际 Alpine/musl PCM 还需验证；
物理设备、长时负载、延迟与 GPU/video/pure-native 接入仍待完成。

[源码/产物摘要、平台检查、失败与最终硬件日志](amd64-managed-audio-20261204/)。
