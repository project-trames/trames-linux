# amd64 Intel GPU window presentation

2026-12-04，独立 `research/amd64-kvm`。Runtime pin 保持
`05520a706fd13a3a8a043bdff3f104b85db7b5cf`。本批完成 glibc/musl guest 的
**物理 Intel UHD 600 GPU 呈现与 X11 window pixels 验证**。输出是私有 Weston
headless backend 的虚拟屏幕，不代表物理显示器输出、完整 guest 桌面或长时间负载。

没有修改生产 Runtime、CLI、guest ICD 或原始 WSI fixture。与上一批逐字节比较，
这五个产物保持一致：CLI、ICD、native WSI、guest WSI、X11 pixel probe。
新增代码仅为验收控制器和构建器中的打包项，不增加运行时 ISA 判断。

## 实际路径

Mac 交叉构建 guest/native 测试产物，PVE 只运行预编译文件。私有 Weston 14.0.2
使用 headless backend、GL renderer、普通 desktop shell 和原始 Xwayland 24.1.6。
日志明确核对 `/dev/dri/renderD128` 与 Intel UHD Graphics 600 renderer。
native/Runtime Vulkan ICD 显式选择官方 Debian backports
`mesa-vulkan-drivers 26.1.6-1~bpo13+1` 中的 Intel 驱动，SHA256：

`3eca43f4752e44addc2910fa8519e10bb1608332389b99c7d50a641a60c04c77`

Weston 的 host EGL/GL 仍使用宿主原有 Mesa 25.0.7。guest loader 与 ICD 分别是
glibc 或 musl；native reference 和 host Vulkan driver 均为 GNU。本批不是
musl-host 驱动测试，musl 对照仍为相同 C 源码、不同 ELF。

Weston/Xwayland 和缺失依赖均从 Debian 官方 HTTPS 包下载，archive SHA256 与
Packages 索引核对。仅解压到测试目录，没有安装宿主包或替换系统驱动。
控制器先校验应用 bundle 与 compositor sysroot 的 SHA256SUMS，再启动显示环境。

## 隔离与生命周期

- 整个控制器要求独立 mount namespace，并再次将传播设为 private。临时 compositor
  根目录只读绑定所需 host libraries、sys/proc、字体、私有 SDK 和原始 frame/XKB
  资源；没有在宿主 `/usr` 写文件或覆盖挂载。
- 私有 `/dev` 仅提供基本节点与 renderD128，没有 card/KMS 或输入设备节点。
  测试不接管宿主显示设备或其他服务。
- Xwayland 使用临时 MIT-MAGIC-COOKIE-1，authority 文件权限 0600，禁止 TCP。
  测试结束删除 cookie；没有禁用 X11 访问控制。
- 原始 fixture 使用两个 swapchain、每代 8 帧。原始 XCB probe 逐像素读取
  320×240 window image，确认全绿。host-close 保持 guest stdin 打开直到宿主
  WM_DELETE_WINDOW 使会话退出。
- 正常结束或失败均停止本批子进程、释放本 namespace 的挂载，再移除临时目录。
  卸载失败时保留目录并报错，不递归清除仍挂载的资源。

Weston 的模块路径通过其原有
[WESTON_MODULE_MAP 接口](https://cgit.freedesktop.org/wayland/weston/tree/libweston/compositor.c)
选择，使用官方文档中的 [headless/GL 后端](https://wayland.pages.freedesktop.org/weston/toc/running-weston.html)。
Xwayland 的启动参数机制见 [Weston 14 frontend](https://raw.githubusercontent.com/wayland-mirror/weston/14.0/frontend/xwayland.c)。

## 最终结果

两种 libc 均通过 compositor 启动、GNU native 对照、KVM 1 worker、KVM 4 worker、
KVM 4 worker host-close 五项检查。四个渲染用例均完成 16 帧，窗口像素与 native
一致；正常退出完成资源销毁，host-close 返回零。最终两个批次没有开启 tracing。

| guest | 批次时长 | CPU 时间 | 峰值内存 | 测试 swap |
| --- | --- | --- | --- | --- |
| glibc | 3.889s | 3.441s | 145.8M | 0B |
| musl | 3.986s | 3.336s | 262.2M | 0B |

这是验收批次用量，不是性能比较。保持 CPUQuota=100%、CPUWeight=1、Nice=15、
MemoryMax=512M、MemorySwapMax=0、TasksMax=96、RuntimeMaxSec=120s，顺序执行。
最终宿主 running、零 failed 服务、可用内存 1253 MiB、memory PSI 均值均为零。
自 10:50:56 UTC 起没有新增匹配 i915/DRM/GPU/OOM 的内核日志。仅清除本批已确认
失败的九个临时 test unit 状态，诊断日志保留。宿主既有 swap 与测试 swap 分开。

## 旧 Mesa 的零超时 acquire 失败

原有 Mesa 25.0.7-2+deb13u1 ICD 的阻塞 native reference 通过，但 Runtime 的
零超时 acquire 模式在若干成功帧后返回 `VK_ERROR_OUT_OF_DEVICE_MEMORY`。
当时 Runtime budget 仅用 1228800/1073741824，服务内存峰值约 192 MiB，
没有 OOM。加 strace 后一次矩阵通过，说明不能用改变时序的一次成功覆盖原失败。

为隔离 KVM，另在 Mac 编译一个 native 诊断：仅将 acquire 改为 timeout=0，
对 NOT_READY/TIMEOUT 休眠重试，保持图形操作和像素条件不变。它在 25.0.7 上
同样返回 -2，证明这个失败无需 KVM 即可复现。源码与失败 stderr 随附。

源码核对显示 [Mesa 25.0.7 X11 acquire](https://raw.githubusercontent.com/chaotic-cx/mesa-mirror/mesa-25.0.7/src/vulkan/wsi/wsi_common_x11.c)
仅单独处理 TIMEOUT，而 [DRM explicit-sync 等待](https://raw.githubusercontent.com/chaotic-cx/mesa-mirror/mesa-25.0.7/src/vulkan/wsi/wsi_common_drm.c)
在零超时下可返回 NOT_READY。前者继续覆盖状态并使用未成功取得的 image index，
与这里观察到的同步失败相符。后续使用官方 backports 26.1.6 私有 ICD：相同 native
零超时诊断通过，随后上述 glibc/musl KVM 矩阵均通过。没有把 -2 改写成 NOT_READY、
给原生调用添加阻塞超时、放宽资源限额或对 guest 指令打补丁。这里不宣称确认了
上游修复的最早版本，也不宣称旧驱动已兼容。

## 复现和剩余范围

先按 [WSI 交叉构建](amd64-wsi-20261204.md) 准备各 libc 的 bundle。准备包含来源
清单所列 Weston/Xwayland 依赖、原始 `usr/libexec`、`usr/share/weston` 资源、
新 Intel ICD 的独立 sysroot，并生成对应 SHA256SUMS。然后在上述限额内运行：

```sh
unshare --mount --propagation private python3 validate-amd64-weston.py \
  --weston-sysroot /path/to/private-weston-sysroot \
  --intel-icd /path/to/private-weston-sysroot/libvulkan_intel-backports.so
```

ICD 必须在该 sysroot 中并列入 checksum manifest。结果目录不覆盖旧记录。
控制器限定这台已验证的 Intel GPU，不能冒充其他硬件的验收结果。
Rust 生产源码与产物没有变化，因此复用已有 Apple/Linux 构建和 Runtime 检查；
此次重新交叉构建核对字节一致性，Python 语法与 diff 检查通过。

输入、剪贴板、Wayland/Xwayland guest 桌面、resize 恢复、长期 GPU 负载、video 和
原生 compute/allocator 接入仍有后续工作。日志中的私有 shell cursor/关闭阶段提示
不构成这些能力的通过证据；本批只验收上述窗口呈现路径。

[来源、哈希、构建记录、原生复现、KVM 输出与宿主状态](amd64-weston-intel-20261204/)。
