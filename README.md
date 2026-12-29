# 小卡尺机器人 · 桌面宠物

一只住在 Windows 桌面上的工业风小宠物：圆滚滚的游标卡尺方脑袋、头顶橙色小齿轮天线，会在任务栏上方散步、打盹、被拎起来，还会提醒你喝水和起身活动。

- 仓库：<https://github.com/lsk758/desktop-pet>
- 下载：到 [Releases](https://github.com/lsk758/desktop-pet/releases) 页面下载 `xiaokachi-pet-v0.1.1.exe`，双击即用（无需安装 Python）

## 功能（v0.1.1）

- 透明无边框窗口、始终置顶，不占任务栏，透明区域鼠标可穿透（由分层窗口 alpha 直接判断，不依赖窗口遮罩）
- 流畅程序化动效（60 帧/秒）：
  - 待机：呼吸起伏 + 头部轻摆 + 三段式眨眼（半闭→全闭→半闭）
  - 自由散步：缓起缓停、步态相位随位移驱动（换脚自动随速度变快变慢）、身体随步起伏前倾；自动翻转朝向
  - 自动睡觉：深呼吸
  - 开心跳跃：下蹲蓄力 → 腾空 → 落地阻尼回弹；连续点击会追加一次小跳
  - 被拎起：像钟摆一样随拖动速度摆动；松手受重力下落、边缘反弹、落地压扁回弹
  - 状态切换带交叉淡入，眨眼与换脚步帧保持利落
- 左键点击：互动（睡觉时会被叫醒）；双击：双倍开心
- 按住左键拖动：拎起，松手后会落到任务栏上沿
- 右键菜单 / 系统托盘：喂颗能量螺丝、摸摸头、去睡觉/叫醒、自由散步开关、大小切换（96 / 128 / 160 / 192）、始终置顶、健康提醒（喝水 45 分钟 / 久坐 60 分钟、现在提醒一次）、回到右下角、关于、退出
- 对话气泡：跟随桌宠头顶，自动消失，不抢焦点、不挡鼠标
- `config.json` 持久化所有设置；单实例运行

## 目录结构

```
desktop-pet/
├─ main.py                  # 入口：装配各模块、单实例、启动问候
├─ config.py                # 默认配置、路径工具（兼容 PyInstaller）
├─ pet_window.py            # 桌宠窗口：状态机、物理、拖拽、程序化动效（60fps）
├─ bubble.py                # 对话气泡
├─ reminders.py             # 喝水 / 久坐提醒调度
├─ tray.py                  # 右键菜单与系统托盘
├─ config.json              # 默认配置（运行时修改会保存到同目录）
├─ requirements.txt
├─ RELEASE_NOTES.md         # Release 说明
├─ .github/workflows/
│  └─ build-release.yml     # 云端构建：生成素材 → 打包 exe → 发布 Release
├─ assets/
│  ├─ source/               # 1536×1536 原图母版（7 张）
│  ├─ frames/               # 256×256 透明底序列帧 + frames.json
│  └─ icon.ico              # exe 图标
└─ tools/
   ├─ prepare_assets.py     # 原图 → 统一体型透明底序列帧
   ├─ make_icon.py          # 从 idle 帧生成多尺寸 icon.ico
   ├─ build_exe.ps1         # 一键打包 exe
   └─ smoke_interaction.py  # 23 项自动交互与动效测试
```

## 运行

```powershell
# 1) 安装依赖（建议虚拟环境）
pip install -r requirements.txt

# 2) 启动
python main.py
```

退出：右键桌宠或托盘图标 → 退出。

## 交互说明

| 操作 | 效果 |
|---|---|
| 左键单击 | 开心跳跃 + 随机短句；睡觉时会被叫醒 |
| 左键双击 | 双倍开心 |
| 按住左键拖动 | 切换“被拎起”姿势，松手后受重力下落、落地回弹到任务栏上沿 |
| 右键 | 打开功能菜单 |
| 托盘图标左键 | 叫它出来互动 |
| 托盘图标右键 | 打开同一份菜单 |

## 配置项（config.json）

| 字段 | 默认 | 说明 |
|---|---|---|
| `size` | 128 | 显示尺寸（逻辑像素），支持 96 / 128 / 160 / 192 |
| `always_on_top` | true | 是否始终置顶 |
| `walk_enabled` | true | 是否允许自由散步 |
| `sleep_after_seconds` | 60 | 无互动多少秒后自动睡觉（0 = 不睡） |
| `reminders_enabled` | true | 健康提醒总开关 |
| `water_reminder_minutes` | 45 | 喝水提醒间隔（0 = 关） |
| `sit_reminder_minutes` | 60 | 久坐提醒间隔（0 = 关） |

## 重新生成素材

`assets/source/` 放 1536px 原图母版，执行（需要 `pillow`、`numpy`）：

```powershell
python tools/prepare_assets.py
```

脚本会从四边泛洪识别纯白背景（不会误伤角色身上的白色外壳）、边缘内缩去白边，并以“头部宽度”为基准统一各帧体型、按脚底基线对齐到 256×256 画布。

## 自动化测试

先退出正在运行的桌宠，再执行：

```powershell
python tools/smoke_interaction.py
```

覆盖待机呼吸 / 走路加速与步态帧交替 / 睡觉 / 点击唤醒 / 开心跳跃与落地回弹 / 菜单喂食 / 菜单弹出 / 改大小 / 两类提醒触发 / 拖拽→下落→落地 / 透明区域点击穿透 / 托盘创建。

## 打包成 exe

```powershell
# 安装打包工具（只需一次）
pip install pyinstaller
# 一键打包 → dist\小卡尺机器人.exe
pwsh -File tools\build_exe.ps1
```

- 产物在 `dist\`：`小卡尺机器人.exe`（约 39 MB，单文件、双击即用，内置 7 张动作帧与图标）+ `config.json` + `使用说明.md`
- exe 没有数字签名，首次运行 Windows 可能提示“未知开发者”，点“更多信息 → 仍要运行”即可
- 单文件 exe 启动时会先解压到临时目录，首次出现桌宠约需 3–4 秒

## 外置素材优先（换皮不用重新打包）

程序加载动作帧的查找顺序：

1. **exe 同目录**下的 `assets\frames\*.png`（外置素材，优先使用）
2. exe 内置的 `assets\frames\*.png`（打包时带上的，兜底）
3. 源码运行时用项目里的 `assets\frames\*.png`

想改形象/换动作图，只需在 exe 旁边建一个文件夹：

```
dist\
├─ 小卡尺机器人.exe
└─ assets\
   └─ frames\
      ├─ idle.png     ← 必须同名：idle / blink / walk1 / walk2 / sleep / happy / drag
      ├─ blink.png
      └─ ...
```

放进去重启桌宠就生效；外置目录里缺某张图会自动回退用 exe 内置的那张，不会报错。图片建议用 256×256 或更大的透明底 PNG，角色脚底对齐画布底部。

## 持续集成与发布（GitHub Actions）

推送到 `main` 分支后，`.github/workflows/build-release.yml` 会在 Windows 云端自动完成：

1. 安装依赖（pillow / numpy / PySide6-Essentials / pyinstaller）
2. 若仓库里缺少动作帧素材，则下载原图母版 → `prepare_assets.py` 生成动作帧 → `make_icon.py` 生成图标（正常情况直接用已提交的素材，跳过下载）
3. `build_exe.ps1` 打包 `小卡尺机器人.exe`
4. 用 `softprops/action-gh-release` 发布 Release 并上传 `xiaokachi-pet-v0.1.1.exe`、`config.json`、`README.md`（GitHub 附件名不支持中文，上传前自动复制为英文名；已存在则覆盖更新）
5. 把生成的原图、动作帧、图标自动提交回仓库（`[skip ci]` 不触发循环）

也就是：改完代码 push 一次，云端自动出最新 exe 和 Release。

## 后续计划

- 开机自启开关
- 更多互动动作与气泡台词
