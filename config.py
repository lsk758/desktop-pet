# -*- coding: utf-8 -*-
"""配置与路径工具：配置文件固定在程序同目录的 config.json，素材目录自动兼容源码运行与 PyInstaller 打包。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

APP_NAME = "小卡尺机器人"
APP_VERSION = "0.1.1"

DEFAULT_CONFIG = {
    "size": 128,                      # 桌宠显示尺寸（逻辑像素），可选 96 / 128 / 160 / 192
    "always_on_top": True,            # 始终置顶
    "walk_enabled": True,             # 自由散步
    "sleep_after_seconds": 60,        # 无互动多少秒后自动睡觉
    "reminders_enabled": True,        # 提醒总开关
    "water_reminder_minutes": 45,     # 喝水提醒间隔（分钟），0 表示关闭
    "sit_reminder_minutes": 60,       # 久坐提醒间隔（分钟），0 表示关闭
}


def app_dir() -> Path:
    """程序所在目录（打包后是 exe 所在目录，源码运行时是脚本目录）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_path(*parts: str) -> Path:
    """素材路径：优先从 PyInstaller 解包目录取，其次从程序目录取。"""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        p = Path(base).joinpath(*parts)
        if p.exists():
            return p
    return app_dir().joinpath(*parts)


def frame_path(name: str) -> Path:
    """动作帧查找顺序（实现“外置素材优先”）：

    1. 程序同目录下 assets/frames/<name>：外置素材，换皮改图放这里即可，无需重新打包
    2. 打包内置的 assets/frames/<name>（PyInstaller 的 _MEIPASS 目录）
    3. 源码运行时的 assets/frames/<name>
    外置目录缺某一张时会自动回退到内置的那张。
    """
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        candidates.append(app_dir() / "assets" / "frames" / name)
        base = getattr(sys, "_MEIPASS", None)
        if base:
            candidates.append(Path(base) / "assets" / "frames" / name)
    else:
        candidates.append(app_dir() / "assets" / "frames" / name)
    for p in candidates:
        if p.exists():
            return p
    return candidates[0]


FRAME_NAMES = ("idle", "blink", "walk1", "walk2", "sleep", "happy", "drag")


def restore_missing_frames() -> list[Path]:
    """仓库里的动作帧以 base64 文本存放在 assets/encoded/<name>.png.b64。

    从 GitHub 克隆后 assets/frames/ 下没有 PNG，首次运行时自动解码恢复，
    这样纯文本仓库也能直接跑起来（不需要 git LFS 或二进制上传）。
    """
    import base64

    restored: list[Path] = []
    out_dir = app_dir() / "assets" / "frames"
    bases: list[Path] = [app_dir()]
    base = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and base:
        bases.append(Path(base))

    for name in FRAME_NAMES:
        if frame_path(f"{name}.png").exists():
            continue
        for b in bases:
            enc = b / "assets" / "encoded" / f"{name}.png.b64"
            if enc.exists():
                out_dir.mkdir(parents=True, exist_ok=True)
                target = out_dir / f"{name}.png"
                target.write_bytes(base64.b64decode(enc.read_text(encoding="ascii")))
                restored.append(target)
                break
    return restored


class Config:
    """简单的 JSON 配置读写，读写失败时静默回退到默认值。"""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else app_dir() / "config.json"
        self.data = dict(DEFAULT_CONFIG)
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for key in DEFAULT_CONFIG:
                    if key in raw:
                        self.data[key] = raw[key]
        except (OSError, ValueError):
            pass

    def save(self) -> None:
        try:
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass

    def get(self, key: str, default=None):
        if key in self.data:
            return self.data[key]
        if key in DEFAULT_CONFIG:
            return DEFAULT_CONFIG[key]
        return default

    def set(self, key: str, value) -> None:
        self.data[key] = value
