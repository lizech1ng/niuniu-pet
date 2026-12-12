# 咕咕嘎嘎视频桌宠 (GogaPet)

一只住在你 Windows 桌面上的「咕咕嘎嘎」视频桌宠。你敲键盘，它也跟着疯狂打字；你晃鼠标，它扭手帮你挪鼠标；你用力敲下回车，它直接拍桌庆祝；下班倒计时一到，它还会换上睡衣进入下班庆祝模式。

完全本地运行、免费开源。**不联网，也不记录或上传你输入的任何内容**——只感知按键按下与鼠标移动状态来驱动动画。

<p align="center">
  <img src="assets/skins/piggy/typing.webp" alt="粉色小猪装预览" width="220" />
  <img src="assets/skins/bear/typing.webp" alt="小熊家居服预览" width="220" />
</p>

想先在线逗逗它？访问 **[在线预览与下载页](https://zhx-ic.github.io/goga-pet/)**，直接用键盘和鼠标体验打字、晃鼠标、回车拍桌和换装效果，页面也会提供最新版本下载。

---

## 安装与使用

### 方式一：下载安装包（推荐，Windows 10 / 11）

1. 前往 [Releases](https://github.com/zhx-ic/goga-pet/releases/latest) 或直接下载安装程序：
   - **标准安装包**：[`GogaPet-Windows-Setup.exe`](https://github.com/zhx-ic/goga-pet/releases/latest/download/GogaPet-Windows-Setup.exe)
     - 支持「仅为我安装」（无需管理员权限，公司/实验室电脑也能装）或「为所有用户安装」，可选创建桌面快捷方式与开机自启。
   - **绿色免安装版**：[`GogaPet-Windows-Portable.zip`](https://github.com/zhx-ic/goga-pet/releases/latest/download/GogaPet-Windows-Portable.zip)
     - 解压后双击 `GogaPet.exe` 即可运行，配置保存在同目录 `config/` 文件夹中。
2. 首次运行如果被 Windows SmartScreen 拦截，点击 **「更多信息 → 仍要运行」** 即可。

### 方式二：从源码运行（Python 3.10+，Windows）

```bash
git clone https://github.com/zhx-ic/goga-pet.git
cd goga-pet
pip install -r requirements.txt
python main.py
```

不想显示控制台黑框，可以直接双击 `launch_videopet.vbs`（要求 `pythonw.exe` 已在系统 `PATH` 中）。

---

## 和它相处

桌宠运行后会常驻桌面最顶层（可在菜单中关闭），并在 Windows 系统托盘显示图标。**按住桌宠身体**可拖到屏幕任意位置，**右键桌宠或托盘图标**打开设置菜单。

- **陪你打字和用鼠标**：
  - 敲击任意字符键，桌宠会无缝切换到打字状态并弹出彩色小键帽气泡（支持 `Ctrl+` / `Alt+` / `⇧` 组合键显示，气泡可在菜单中开关）。
  - 移动或点击鼠标时，桌宠会切换为滑动鼠标动作；打字优先级严格高于鼠标，不会互相打架。
  - 按下 **Enter 回车键**，触发高优先级的「拍桌」动作，状态机按轮廓帧自然衔接，不瞬移、无鬼影。
- **双皮肤随时切换**：
  - 内置 **粉色小猪装 (`piggy`)** 与 **小熊家居服 (`bear`)** 两套高精度抠图透明 WebP 动画皮肤，右键「👕 切换皮肤」即时生效。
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
pip install -r requirements.txt pyinstaller
powershell -ExecutionPolicy Bypass -File packaging/build.ps1 -Version 1.0.0
```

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
├── main.py                     # 程序入口与单实例互斥锁
├── launch_videopet.vbs         # Windows 无黑框启动脚本
├── requirements.txt            # Python 依赖
├── src/
│   ├── video_pet.py            # 桌宠主窗口、有限状态机(FSM)、全局输入轮询与托盘菜单
│   ├── work_timer.py           # 奶油风上下班计时 / 下班倒计时悬浮卡片
│   └── todo_dialog.py          # 奶油风今日待办悬浮清单
├── assets/
│   ├── app_icon.ico            # 应用与托盘图标
│   ├── offwork.webp            # 下班庆祝动画
│   ├── offwork_sleep.webp      # 下班睡觉静态图
│   └── skins/
│       ├── piggy/              # 粉色小猪装 (idle/typing/mouse/slam/poster + meta.json)
│       └── bear/               # 小熊家居服 (idle/typing/mouse/slam/poster + meta.json)
├── scripts/                    # 视频精细抠图与透明 WebP 动画生成脚本
├── packaging/
│   ├── build.ps1               # PyInstaller 打包与压缩脚本
│   └── installer.iss           # Inno Setup Windows 安装包脚本
├── docs/                       # GitHub Pages 静态交互式下载展示页
└── .github/workflows/
    ├── release.yml             # Tag 触发自动构建 Windows Release
    └── pages.yml               # 自动部署 GitHub Pages
```

---

## 常见问题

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
