# 我的小熊虫社畜 · Windows Vision MCP (`v1.5.0`)

> 专为 Windows 桌面高频协作（**微信接单回复 ↔ 可画 Canva 改图导出**等）打造的零落盘、低延迟、高安全视觉自动化 MCP 服务器。

## 核心工具（4 合 1）

| MCP 工具 | 核心作用 | 关键提速与防翻车设计 |
| :--- | :--- | :--- |
| **`Peek`** | 零落盘看屏 + 文字坐标扫描 | `mss` 显存级抓屏（~45ms）+ 智能缩放 RapidOCR（较 1.0 提速 **21×**）+ 6 秒感知哈希缓存（命中仅 **23ms**）；`return_image=False` 纯文本直出坐标零落盘 |
| **`BatchAct`** | 1–8 步原子可见桌面连招 | Win32 `TOPMOST→NOTOPMOST` 强切主窗（彻底治好微信/可画被压在底层）；`click_text` / `find_icon_near` 实时视觉锚定；Unicode 剪贴板抗输入法粘贴；每步前台校验 + 8ms 像素差分熔断 |
| **`WeChatSend`** | ~1s 极速微信文字 + 12 系列原生态小熊虫表情包 | **强制 `expected_chat` 校验**（~170ms `mss` 直抓左上窄带标题裁剪 + `det_limit_type='max'` 极速校验，严禁命中右侧「搜一搜」分屏防串群）；~3ms Page-0 灰度色度检测确保 `<` 绝不误点搜索；跨 12 套安全系列自动防重轮换，道歉类表情设为 `explicit_only` |
| **`CanvaExportLongscroll`** | 可画一键时间戳 ZIP 无损导出 + 竖向长图直拼 | 先校验紫色下载按钮可见防盲点，通过 `#32770` `Alt+N` 落盘带时间戳唯一 ZIP（绝不覆盖历史终版），严格按数字页序 `1..N` 无损拼接竖版 PNG |

## 安装与测试

```powershell
# 本地开发模式安装
uv pip install --python .venv\Scripts\python.exe --no-deps -e .

# 运行单元测试（含 MCP stdio 握手、轮换与安全拦截、无损拼图测试）
.venv\Scripts\python.exe tests\test_vision_core.py
```

## 本地热重载与预热环境变量

- `WINDOWS_VISION_HOT_RELOAD=1`（默认开启）：修改 `core.py` / `vision.py` 自动热重载，免重启 MCP。
- `WINDOWS_VISION_PREWARM=1`（默认开启）：MCP 启动后后台预热 RapidOCR ONNX 引擎，消除首次调用冷启动延迟。
