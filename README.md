# 咕咕嘎嘎视频桌宠 (GogaPet)

默认桌宠是蓝金渐层小猫妞妞。你敲键盘，它也跟着疯狂打字；你晃鼠标，它扭手帮你挪鼠标；你用力敲下回车，它直接拍桌庆祝；下班倒计时一到，它还会举爪庆祝，然后趴在键盘上睡觉。

完全本地运行、免费开源。**不联网，也不记录或上传你输入的任何内容**——只感知按键按下与鼠标移动状态来驱动动画。

<p align="center">
  <img src="assets/skins/niuniu/typing.webp" alt="蓝金渐层妞妞" width="180" />
  <img src="assets/skins/niuniu_berry/typing.webp" alt="妞妞 · 草莓披肩" width="180" />
  <img src="assets/skins/niuniu_frog/typing.webp" alt="妞妞 · 青蛙雨衣" width="180" />
  <img src="assets/skins/niuniu_magic/typing.webp" alt="妞妞 · 星月魔法师" width="180" />
</p>
<p align="center">
  <img src="assets/skins/piggy/typing.webp" alt="粉色小猪装预览" width="180" />
  <img src="assets/skins/bear/typing.webp" alt="小熊家居服预览" width="180" />
  <img src="assets/skins/christmas/typing.webp" alt="圣诞红绒连帽预览" width="180" />
  <img src="assets/skins/christmas_sweater/typing.webp" alt="圣诞毛衣装预览" width="150" />
  <img src="assets/skins/suit/typing.webp" alt="精英小西装预览" width="130" />
  <img src="assets/skins/goga_king/typing.webp" alt="咕嘎大王T恤预览" width="130" />
</p>

想先在线逗逗它？访问 **[在线预览与下载页](https://zhx-ic.github.io/goga-pet/)**，直接用键盘和鼠标体验打字、晃鼠标、回车拍桌和换装效果，页面也会提供最新版本下载。

---

## 安装与使用

### 方式一：下载免依赖成品包（强烈推荐，Windows 10 / 11，双击即玩）

> **⚠️ 重要提醒**：普通用户**请勿**点击 GitHub 页面右上角绿色按钮 `Code → Download ZIP`（那是开发者源码，需要自行安装 Python 和依赖）。
> 请直接下载下方 **Releases** 里的成品包——**已内置 Python 运行时、PyQt6、numpy、Pillow 与 Visual C++ 运行库，目标电脑无需安装任何依赖，解压/安装后双击即用！**

1. 前往 [Releases](https://github.com/zhx-ic/goga-pet/releases/latest) 或直接点击下载：
   - **标准安装包**：[`GogaPet-Windows-Setup.exe`](https://github.com/zhx-ic/goga-pet/releases/latest/download/GogaPet-Windows-Setup.exe)
     - 支持「仅为我安装」（无需管理员权限，公司/实验室电脑也能装）或「为所有用户安装」，可选创建桌面快捷方式与开机自启。
   - **绿色免安装版**：[`GogaPet-Windows-Portable.zip`](https://github.com/zhx-ic/goga-pet/releases/latest/download/GogaPet-Windows-Portable.zip)
     - 请**先完整解压整个压缩包**到一个文件夹，再双击 `GogaPet.exe` 即可运行（不要在压缩包预览窗口里直接双击），配置保存在同目录 `config/` 文件夹中。
2. 首次运行如果被 Windows SmartScreen 拦截，点击 **「更多信息 → 仍要运行」** 即可。

### 方式二：从源码运行（Python 3.10+ 64 位，Windows）

> 需要 **64 位** Python。PyQt6 / numpy 没有 32 位 wheel，32 位解释器装不上，这是最常见的「缺少环境」原因。

**一键脚本（推荐）**：在项目目录右键「使用 PowerShell 运行」，或执行：

```powershell
powershell -ExecutionPolicy Bypass -File setup.ps1
```

脚本会依次完成：挑选 Python（优先 3.12/3.13）→ 创建 `.venv` 虚拟环境 → 安装依赖（失败自动换清华镜像重试）→ 运行环境自检。无需管理员权限，也不会污染系统 Python。

**手动安装**：

```powershell
git clone https://github.com/zhx-ic/goga-pet.git
cd goga-pet
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py --check   # 环境自检，缺什么会直接告诉你
.\.venv\Scripts\python.exe main.py
```

不想显示控制台黑框，可以双击 `launch_videopet.vbs`（它会优先使用 `.venv` 里的 `pythonw.exe`）。

**只缺依赖、程序起不来？** 先跑自检，它会逐项列出 Python 版本、PyQt6、numpy、Pillow、Qt 平台插件、素材目录、配置写入权限等状态，并给出可执行的修复建议：

```powershell
python main.py --check      # 或 python main.py --doctor
```

### 方式三：自行打包

```powershell
python -m pip install -r requirements-dev.txt
powershell -ExecutionPolicy Bypass -File packaging/build.ps1 -Version 1.0.0
```

打包脚本会自检 PyInstaller 与依赖是否齐全，并在打包完成后用 `--check` / `--selftest` 对产物做冒烟测试，缺资源会直接失败而不是发布一个跑不起来的包。

---

## 和它相处

桌宠运行后会常驻桌面最顶层（可在菜单中关闭），并在 Windows 系统托盘显示图标。**按住桌宠身体**可拖到屏幕任意位置，**右键桌宠或托盘图标**打开设置菜单。

- **陪你打字和用鼠标**：
  - 敲击任意字符键，桌宠会无缝切换到打字状态并弹出彩色小键帽气泡（支持 `Ctrl+` / `Alt+` / `⇧` 组合键显示，气泡可在菜单中开关）。
  - 移动或点击鼠标时，桌宠会切换为滑动鼠标动作；打字优先级严格高于鼠标，不会互相打架。
  - 按下 **Enter 回车键**，触发高优先级的「拍桌」动作，状态机按轮廓帧自然衔接，不瞬移、无鬼影。
- **十套皮肤随时切换**：
  - 内置 **小猫妞妞 (`niuniu`)**、**妞妞 · 草莓披肩**、**妞妞 · 青蛙雨衣**、**妞妞 · 星月魔法师**、**粉色小猪装 (`piggy`)**、**小熊家居服 (`bear`)**、**圣诞红绒连帽 (`christmas`)**、**圣诞毛衣装 (`christmas_sweater`)**、**精英小西装 (`suit`)** 与 **咕嘎大王T恤 (`goga_king`)** 十套透明 WebP 动画皮肤，右键「👕 切换皮肤」即时生效。
- **单击桌宠 → 上下班计时卡片**：
  - 支持 **上班计时**（记录今日已专注时长，可暂停/继续/重置）与 **下班倒计时**（点击时间胶囊自定义下班时间，如 `18:00`），点击左上角太阳/月亮图标一键切换模式。
  - 下班倒计时归零时自动播放 **下班庆祝视频**，随后切换为可爱的 **下班摸鱼睡觉态**（带浮动 `Zzz` 动效），也可随时在右键菜单手动开关。
- **双击桌宠 → 今日待办清单**：
  - 奶油风悬浮待办卡片，支持回车添加任务、勾选完成进度条、双击条目原地编辑、悬停删除，数据自动持久化到本地 `config/todos.json`。
- **自由缩放与置顶**：
  - 右键菜单内置滑块，支持 `140 px ~ 520 px` 实时无级缩放，并支持一键重置到右下角。

---

## 本地打包构建

项目已内置一键打包脚本与 Inno Setup 安装程序配置，Windows 下本地打包只需：

```powershell
python -m pip install -r requirements-dev.txt
powershell -ExecutionPolicy Bypass -File packaging/build.ps1 -Version 1.0.0
```

> `requirements.txt` 只装**运行**所需依赖（PyQt6 / numpy / Pillow）；`requirements-dev.txt` 在此基础上追加 PyInstaller 与 opencv（后者只用于 `scripts/` 里重新生成动画素材，运行与打包都不需要它）。

打包完成后会在 `dist/` 下生成：
- `dist/GogaPet/GogaPet.exe`（独立运行目录）
- `dist/GogaPet-Windows-Portable.zip`（绿色免安装压缩包）

如果本机安装了 [Inno Setup 6](https://jrsoftware.org/isinfo.php)，可继续生成安装程序：

```powershell
iscc /DMyAppVersion=1.0.0 packaging/installer.iss
```

---

## 自动化部署说明（参考 KeyCat 发布流程）

本仓库已配置两套 GitHub Actions 工作流：

1. **自动打包发布（`.github/workflows/release.yml`）**：
   - 推送任意 `v*` 标签（例如 `git tag v1.0.0 && git push origin v1.0.0`）或在 Actions 页面手动触发。
   - 自动在 `windows-latest` 上执行 PyInstaller 打包、压缩绿色版 `.zip`、用 Inno Setup 生成 `GogaPet-Windows-Setup.exe`，并自动创建对应版本的 **GitHub Release** 附上两个下载产物。
2. **GitHub Pages 下载展示页（`.github/workflows/pages.yml`）**：
   - 推送到 `main` 分支后自动部署 `docs/` 目录到 GitHub Pages（`https://zhx-ic.github.io/goga-pet/`）。
   - 在仓库 **Settings → Pages → Build and deployment → Source** 中选择 **GitHub Actions** 即可启用。

---

## 项目结构

```text
goga-pet/
├── main.py                     # 程序入口：环境预检 → 单实例互斥锁 → 启动窗口
├── setup.ps1                   # 一键安装：挑 Python、建 .venv、装依赖、跑自检
├── launch_videopet.vbs         # Windows 无黑框启动脚本（优先用 .venv）
├── requirements.txt            # 运行依赖（PyQt6 / numpy / Pillow）
├── requirements-dev.txt        # 开发依赖（+ PyInstaller / opencv）
├── src/
│   ├── env_check.py            # 环境自检：依赖、Qt 插件、资源、配置写入权限
│   ├── video_pet.py            # 桌宠主窗口、有限状态机(FSM)、全局输入轮询与托盘菜单
│   ├── work_timer.py           # 奶油风上下班计时 / 下班倒计时悬浮卡片
│   └── todo_dialog.py          # 奶油风今日待办悬浮清单
├── tests/
│   └── check_blend.py          # 纯 numpy 的帧混合校验（替代原 opencv 实现）
├── assets/
│   ├── app_icon.ico            # 应用与托盘图标
│   ├── offwork.webp            # 下班庆祝动画
│   ├── offwork_sleep.webp      # 下班睡觉静态图
│   └── skins/
│       ├── niuniu/            # 默认蓝金渐层小猫，含专属下班和睡眠动画
│       ├── niuniu_berry/      # 草莓披肩
│       ├── niuniu_frog/       # 青蛙雨衣
│       ├── niuniu_magic/      # 星月魔法师
│       ├── piggy/              # 粉色小猪装 (idle/typing/mouse/slam/poster + meta.json)
│       └── bear/               # 小熊家居服 (idle/typing/mouse/slam/poster + meta.json)
├── scripts/                    # 视频精细抠图与透明 WebP 动画生成脚本（需 opencv）
├── packaging/
│   ├── build.ps1               # PyInstaller 打包 + 产物冒烟测试 + 压缩脚本
│   └── installer.iss           # Inno Setup Windows 安装包脚本
├── docs/                       # GitHub Pages 静态交互式下载展示页
└── .github/workflows/
    ├── release.yml             # Tag 触发：打包 + 安装包 + 发布 Release
    ├── ci.yml                  # 每个 PR：多版本源码自检 + 打包冒烟测试
    └── pages.yml               # 自动部署 GitHub Pages
```

---

## 常见问题

**部署/运行时提示缺少环境（`ModuleNotFoundError: No module named 'PyQt6'`、`numpy` 等）？**  
先确认依赖装进了**你实际使用的那个解释器**，而不是别的 Python：

```powershell
python -m pip install -r requirements.txt   # 注意是 python -m pip，不是裸 pip
python main.py --check                      # 逐项自检
```

用 `setup.ps1` 或 `.venv` 时，命令要换成 `.\.venv\Scripts\python.exe -m pip ...` / `.\.venv\Scripts\python.exe main.py --check`。`--check` 会把缺失的包、Qt 平台插件、素材目录、配置写入权限一次列清并给出修复命令。

**`Could not find a version that satisfies the requirement PyQt6`？**  
两种原因：① 装的是 **32 位** Python（PyQt6 / numpy 没有 32 位 wheel）；② Python 版本不在 wheel 支持范围内。装 64 位的 **Python 3.12** 最稳，然后 `setup.ps1 -Recreate` 重建虚拟环境。

**`qt.qpa.plugin: Could not find the Qt platform plugin "windows"`？**  
打包产物缺 `platforms/qwindows.dll`，或系统设置了 `QT_QPA_PLATFORM`/`QT_PLUGIN_PATH` 指向别处。先清掉这两个环境变量再运行；用官方 Release 包时可用 `GogaPet.exe --check` 定位（打包脚本现在会强制校验该文件存在，CI 也会跑一遍产物冒烟测试）。

**双击后没反应/闪退？**  
程序会把未捕获异常写到 `logs/goga-crash.log`（绿色版在程序目录，安装版在 `%LOCALAPPDATA%\GogaPet\logs\`）。也可以临时用 `python main.py` 或 `GogaPet.exe --selftest` 看输出。

**装到 `Program Files` 后设置不保存？**  
程序目录不可写时会自动把 `settings.json` / `todos.json` 回退到 `%LOCALAPPDATA%\GogaPet\config\`，`--check` 里会显示实际使用的数据目录。安装包默认「仅为我安装」，装到 `%LOCALAPPDATA%\Programs`，一般没有这个问题。

**运行安装包时提示 Windows 已保护你的电脑（SmartScreen）？**  
个人开源项目未购买商业代码签名证书，首次运行可能被 SmartScreen 拦截。点击「更多信息 → 仍要运行」即可；若不放心，可以直接审阅源码并按上方步骤从源码运行或自行打包。

**玩某些游戏时桌宠对按键没反应？**  
部分游戏以管理员身份运行，Windows UIPI 机制会隔离普通权限进程对高权限窗口的全局按键检测。以管理员身份运行 `GogaPet.exe` 即可恢复响应；独占全屏游戏会覆盖置顶窗口，建议将游戏设为「无边框窗口」模式。

**它会记录我打的字或者联网上传数据吗？**  
不会。程序只通过 Windows `GetAsyncKeyState` 和 `GetCursorPos` 在本地轮询按键/鼠标状态来切换动画和绘制瞬时键帽气泡，**不包含任何网络请求代码**，也不会把按键内容写入磁盘。

---

## 致谢与开源许可

- 桌面交互灵感与发布/展示方式参考了优秀的桌面宠物项目 [ElloboDK/KeyCat](https://github.com/ElloboDK/KeyCat)。
- 本项目代码采用 [MIT License](LICENSE) 开源，欢迎 Star、Issue 与 PR！
