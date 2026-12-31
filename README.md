# 我的小熊虫社畜 · Windows Vision MCP (`v1.6.0`)

> 专为 Windows 桌面高频协作（**微信接单回复 ↔ 可画 Canva 改图导出 ↔ 秀米浏览器排版同步**等）打造的零落盘、低延迟、高安全视觉自动化 MCP 服务器。

## 核心工具（4 合 1）

| MCP 工具 | 核心作用 | 关键提速与防翻车设计 |
| :--- | :--- | :--- |
| **`Peek`** | 零落盘看屏 + 文字坐标扫描 | `mss` 显存级抓屏（~45ms）+ 智能缩放 RapidOCR（较 1.0 提速 **21×**）+ 6 秒感知哈希缓存（命中仅 **23ms**）；`return_image=False` 纯文本直出坐标零落盘 |
| **`BatchAct`** | 1–8 步原子可见桌面连招 | Win32 `TOPMOST→NOTOPMOST` 强切主窗；支持 `click`/`click_text`/`shortcut` 内联 `wait`（网页画布连点不丢事件）；裁剪区 `mss` 直抓；`wait`/`after_wait` 上限扩至 `5s`；每步前台校验 + 8ms 像素差分熔断 |
| **`WeChatSend`** | ~1s 极速微信文字 + 12 系列原生态小熊虫表情包 | **支持紧凑头像栏（~178px）与展开/拖拽侧栏自适应分界检测** + 点击前后双重 `expected_chat` 锁定；输入框左锚定避开右侧「搜一搜」/公众号文章分屏；紧凑模式表情弹窗边缘夹紧自校准；可选 `clear_draft=True` 清空残留草稿；跨 12 套安全系列自动防重轮换 |
| **`CanvaExportLongscroll`** | 可画一键时间戳 ZIP 无损导出 + 竖向长图直拼 | 先校验紫色下载按钮可见防盲点，通过 `#32770` `Alt+N` 落盘带时间戳唯一 ZIP（绝不覆盖历史终版），严格按数字页序 `1..N` 无损拼接竖版 PNG |

## 安装与测试

```powershell
# 本地开发模式安装
uv pip install --python .venv\Scripts\python.exe --no-deps -e .

# 运行单元测试（含 MCP stdio 握手、轮换与安全拦截、无损拼图测试）
.venv\Scripts\python.exe tests\test_vision_core.py
```

## 本地热重载与预热环境变量

- `WINDOWS_VISION_HOT_RELOAD=1`（默认开启）：修改 `win32_io.py` / `vision.py` / `core.py` / `wechat_fast.py` / `canva_export.py` 自动热重载，免重启 MCP。
- `WINDOWS_VISION_PREWARM=1`（默认开启）：MCP 启动后后台预热 RapidOCR ONNX 引擎，消除首次调用冷启动延迟。

## v1.6.0 实战升级亮点

- **WeChatSend 紧凑栏 + 右分屏全免疫**：实测校准紧凑头像侧栏（`~178px`）与展开侧栏（`240–900px`）双通道分界检测（含输入框区兜底），左锚定输入点彻底避开右侧分屏窗口，紧凑模式下自动夹紧表情弹窗中心 `popup_cx` 防偏离屏幕左边缘，新增 `clear_draft` 防残留字符拼串。
- **BatchAct 网页画布提速**：`click`/`click_text`/`shortcut` 支持内联 `wait`（AngularJS/React 图库连插吞吐翻倍），裁剪区 OCR 走 `mss` 区域直抓，等待上限提升至 `5s`，支持 `keys` 列表与 `scroll` `clicks` 别名。
- **热重载全覆盖**：补齐 `win32_io`、`wechat_fast`、`canva_export` 联动热重载与 8 项离线单元测试。
