# amd64 Alpine/musl Vulkan

2026-12-04，独立 `research/amd64-kvm`。Runtime pin 保持
`e0acbc4cc33726010c32d9d32676a7bee1b33208`。本批只扩展交叉构建/验证脚本，
没有修改 Runtime、KVM 或生产 CLI 执行逻辑。

Alpine musl loader + 原始 musl Vulkan loader + 完整 musl guest ICD 在 PVE 的
amd64 KVM 中完成真实 Intel UHD 600 计算。1/4 worker 的计算输出与原生对照一致，
冷安装、重复安装/复用及禁用路径通过。

## 构建与 ABI

- `build-amd64-vulkan-tests.py` 新增 `--musl-sysroot`，编译相同的完整 ICD C
  前端和 compute 客户端，继续链接已验证的规范 amd64 native-call stub。
- guest 客户端解释器是 `/lib/ld-musl-x86_64.so.1`，NEEDED 为 libvulkan.so.1
  与 libc.musl-x86_64.so.1；ICD 仅依赖 libc.musl-x86_64.so.1。ELF 链接记录随附。
- loader 为 Alpine v3.22 main/x86_64 的 `vulkan-loader 1.4.313.0-r0`，只依赖
  musl。musl/musl-dev 1.2.5-r13 沿用 [musl 音频](amd64-musl-audio-20261204.md)
  的来源验证。新增 loader 包的控制流 SHA1 与官方 HTTPS 索引匹配，数据流
  SHA256 与 .PKGINFO 匹配，完整 archive SHA256 另记；没有声称验证 APK 签名。
- host Runtime、私有 Intel Mesa 驱动、**native reference 均保持 GNU/glibc**。
  对照使用同一份原始 C 源码，musl guest 与 GNU native 是不同 ELF；本次不是
  musl-host Vulkan 驱动或相同 ELF 的 native/musl 对照验收。
- `vulkan-profile.json` 记录 guest/native libc，进入 SHA256SUMS；每个结果也
  标明二者。构建器拒绝混用另一种 libc 的已有输出目录。
- guest 是包含 loader/ICD/客户端的最小测试根目录，不是一次完整 Alpine 桌面测试。

## 结果

沿用 [glibc GPU 验收](amd64-vulkan-compute-20261204.md) 的原客户端和 shader，
每次执行检查三个普通 round、两个 specialization/semaphore round，每轮逐个
核对 4096 个 uint32 值，并验证并发 pipeline 编译及其活跃 CPU peer。

七组全部通过：显式 flush/invalidate 与 coherent 两模式各有 native、KVM
1 worker、KVM 4 worker 三组，另有禁用能力检查。包括部分/偏移映射、remap 数据
保留、信号量复用及空提交、资源销毁。一次性根目录最初没有 ICD，第一组启动
通过 `--vulkan-icd` 安装；随后 `--vulkan` 复用，重复安装保持相同 inode，并逐
字节核对已安装库。结束后临时根目录被清理。

批次耗时 **2.506s**，CPU 2.449s，内存峰值 22.8M，测试 swap 0B。是验收批次
用量，不是性能比较。仍在 Mac 编译，PVE 只运行校验后的产物，使用独立低优先级
单元：CPUQuota=100%、MemoryMax=512M、MemorySwapMax=0、TasksMax=64、90s 截止。
没有安装或替换宿主包。结束宿主 running、零 failed 服务，memory PSI 各均值
为零，测试期间没有新增匹配 i915/DRM/GPU/OOM 的内核日志。

更新后的构建器也重新生成 glibc 包。与上一批已通过的硬件产物相比，CLI、ICD、
native/guest 客户端、shader、driver 和 rootfs 全部逐字节相同，仅 validator
增加 libc 标签、bundle 增加 profile 元数据。复用既有 glibc 硬件与 Apple/ARM/
Linux 构建检查，没有重复源码和产物未变的完整矩阵。

## 复现与后续

在上一批构建命令上增加 `--musl-sysroot /path/to/alpine-amd64-sysroot`，并使用
独立 `--out ../vulkan-musl-acceptance`。该 sysroot 需包含上述 musl/dev 和原始
vulkan-loader。上传后仍执行 `validate-amd64-vulkan.py`，硬件/限额条件与 glibc 相同。

glibc/musl 前台 Vulkan compute 均有真实 GPU 证据。命名环境组件和自动资源准备、
窗口呈现、桌面及长期负载仍待接入/验证，没有宣称全 Vulkan 一致性或零拷贝。

[来源、ELF 依赖、构建摘要、glibc 字节对照和硬件结果](amd64-vulkan-musl-20261204/)。
