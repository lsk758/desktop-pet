# -*- coding: utf-8 -*-
"""桌宠主窗口：透明置顶、状态机（待机 / 散步 / 睡觉 / 开心 / 被拎起 / 下落）、鼠标交互。

动画说明（v0.1.1 流畅化）：
- 逻辑刷新 60 帧/秒（Qt.PreciseTimer），窗口四周预留透明内边距，用于呼吸、挤压、摆动等程序化动效；
- 走路：smoothstep 缓起缓停 + 步态相位由位移驱动（换脚随速度自然变快变慢）+ 身体起伏/前倾/挤压；
- 待机：呼吸缩放 + 轻微摆动 + 三段式眨眼（程序混合半闭眼帧）；
- 开心：下蹲蓄力 → 腾空（窗口整体上移）→ 落地阻尼回弹；
- 状态切换 90ms 交叉淡入；透明区域不再依赖 setMask，直接由 Windows 分层窗口 alpha 穿透点击。
"""
from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import QElapsedTimer, QPoint, QPointF, QRect, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QPainter, QPixmap, QTransform
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from bubble import SpeechBubble

# 状态
IDLE = "idle"
WALK = "walk"
SLEEP = "sleep"
HAPPY = "happy"
DRAG = "drag"
FALL = "fall"

# 站在地面上的状态（会自动贴住任务栏上沿）
GROUNDED = (IDLE, WALK, SLEEP, HAPPY)

TICK_MS = 16              # 约 60 帧/秒的逻辑刷新（PreciseTimer）
TRANSITION_S = 0.09       # 状态切换交叉淡入时长（约 5 帧，够软化硬切又不产生明显叠影）
SETTLE_S = 0.55           # 落地/停步后的阻尼回弹时长
BLINK_STAGES = (          # 眨眼：半闭 → 全闭 → 半闭（半闭帧由 idle 与 blink 各 50% 混合）
    ("blink_half", 0.045),
    ("blink", 0.075),
    ("blink_half", 0.06),
)
WALK_STRIDE_RATIO = 0.145 # 每走 0.145×显示尺寸 换一次脚
HAPPY_ANT_S = 0.10        # 开心：下蹲蓄力
HAPPY_AIR_S = 0.50        # 开心：腾空
HAPPY_LAND_S = 0.30       # 开心：落地缓冲
HAPPY_HOP_S = HAPPY_ANT_S + HAPPY_AIR_S + HAPPY_LAND_S   # 一次大跳 = 0.90s
HAPPY_MINI_AT = 0.92      # 第二下小跳的起始时刻
HAPPY_MINI_ANT_S = 0.06
HAPPY_MINI_AIR_S = 0.30
HAPPY_MINI_LAND_S = 0.22
HAPPY_MINI_HOP_S = HAPPY_MINI_ANT_S + HAPPY_MINI_AIR_S + HAPPY_MINI_LAND_S  # 0.58s

CLICK_LINES = [
    "咔哒！",
    "嘿嘿，我在呢～",
    "今天也要认真画图哦",
    "齿轮转起来啦！",
    "需要我陪你吗？",
]
WAKE_LINES = ["嗯？我没睡着…", "哎呀，被叫醒啦～", "呼啊…几点了？"]
LAND_LINES = ["稳稳落地！", "哎哟～还好我结实", "重力真讨厌…", "安全着陆～"]


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


def _smooth(u: float) -> float:
    u = _clamp(u, 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


def _blend_pix(a: QPixmap, b: QPixmap, t: float = 0.5) -> QPixmap:
    """把两张同尺寸透明 pixmap 按 t 混合（用于生成半闭眼中间帧）。"""
    out = QPixmap(a.size())
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setOpacity(1.0 - t)
    p.drawPixmap(0, 0, a)
    p.setOpacity(t)
    p.drawPixmap(0, 0, b)
    p.end()
    return out


class PetWindow(QWidget):
    def __init__(self, cfg, frames: dict[str, QPixmap]) -> None:
        super().__init__(None)
        self.cfg = cfg
        self._frames = frames
        self._size = int(cfg.get("size", 128))
        self._pad = max(10, int(round(self._size * 0.12)))  # 四周透明内边距（容纳动效，不裁切）
        self.menu: QMenu | None = None

        self.setWindowTitle("小卡尺机器人")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self._apply_window_flags()

        self.bubble = SpeechBubble()
        self._cur_pix: QPixmap | None = None
        self._frame_key: str | None = None
        self._build_scaled()
        self.resize(self._size + 2 * self._pad, self._size + 2 * self._pad)

        # ---- 状态机字段
        self.state = IDLE
        self._t_state = 0.0
        self._next_decide = self._rand_idle_wait()
        self.facing = 1
        self._walk_target_x = 0.0
        self._walk_start_x = 0.0
        self._walk_dist = 0.0
        self._walk_dur = 1.0
        self._walk_stride = max(6.0, WALK_STRIDE_RATIO * self._size)
        self._walk_phase = 0.0
        self._happy_duration = 1.4
        self._happy_mini = False

        # ---- 位置与物理（fx/fy 始终指“角色图片区域”左上角，窗口 = 图片区域外扩 pad）
        self.fx = 0.0
        self.fy = 0.0
        self.vx = 0.0
        self.vy = 0.0
        self._jump_y = 0.0          # 开心跳跃：窗口整体向上偏移（正数=向上）

        # ---- 程序化动效参数
        self._anim_t = 0.0
        self._breath_phase = random.uniform(0.0, math.tau)
        self._breath_period = 2.9
        self._sway_phase = random.uniform(0.0, math.tau)
        self._settle_t = 999.0      # 停步/落地后的阻尼回弹计时
        self._settle_amp = 0.065
        self._drag_angle = 0.0
        self._fall_angle = 0.0
        self._rp = {
            "angle": 0.0, "sx": 1.0, "sy": 1.0, "dx": 0.0, "dy": 0.0,
            "pivot": float(self._size),
        }
        self._prev_pix: QPixmap | None = None
        self._prev_rp: dict | None = None
        self._trans_t = 0.0
        self._trans_dur = TRANSITION_S

        # ---- 鼠标拖拽
        self._pressed = False
        self._dragging = False
        self._press_global = QPoint()
        self._drag_offset = QPoint()
        self._vx_hist: list[tuple[float, float]] = []

        # ---- 互动 / 眨眼计时（单调时钟，不受系统时间调整影响）
        now = time.monotonic()
        self._last_interact = now
        self._next_blink = now + random.uniform(2.2, 5.2)
        self._blink_stage = -1
        self._blink_stage_end = 0.0
        self._last_bubble_rect = QRect()

        self._really_quit = False
        self._clock = QElapsedTimer()
        self._clock.start()
        self._last_t = 0.0

        self._place_initial()

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

        self._compute_pose(0.0)
        self._choose_frame(None)

    # ================================================================ 窗口设置
    def _apply_window_flags(self) -> None:
        flags = Qt.FramelessWindowHint | Qt.Tool
        if self.cfg.get("always_on_top", True):
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)

    def set_context_menu(self, menu: QMenu) -> None:
        self.menu = menu

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        if self.menu is not None:
            self.menu.popup(event.globalPos())
            event.accept()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._really_quit:
            event.accept()
        else:
            event.ignore()

    def quit_app(self) -> None:
        self._really_quit = True
        self._timer.stop()
        self.bubble.hide_now()
        self.bubble.close()
        self.close()
        QApplication.quit()

    def set_always_on_top(self, on: bool) -> None:
        was_visible = self.isVisible()
        flags = self.windowFlags()
        if on:
            flags |= Qt.WindowStaysOnTopHint
        else:
            flags &= ~Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        if was_visible:
            self.move(self._win_target())
            self.show()

    # ================================================================ 素材缩放与混合帧
    def _build_scaled(self) -> None:
        s = self._size
        self._pix: dict[str, QPixmap] = {}
        self._pix_flip: dict[str, QPixmap] = {}
        for name, pm in self._frames.items():
            self._pix[name] = pm.scaled(s, s, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        # 半闭眼中间帧（idle 与 blink 各 50%）
        self._pix["blink_half"] = _blend_pix(self._pix["idle"], self._pix["blink"], 0.5)
        for name in ("walk1", "walk2"):
            if name in self._pix:
                self._pix_flip[name] = self._pix[name].transformed(QTransform().scale(-1.0, 1.0))
        self._frame_key = None
        self._cur_pix = None
        self._prev_pix = None
        self._prev_rp = None

    def set_size(self, size: int) -> None:
        """改变显示尺寸，保持脚底中心位置不动。"""
        size = int(size)
        if size == self._size:
            return
        old = self._size
        cx = self.fx + old / 2
        bottom = self.fy + old
        self._size = size
        self._pad = max(10, int(round(size * 0.12)))
        self._build_scaled()
        self.resize(size + 2 * self._pad, size + 2 * self._pad)
        self.fx = cx - size / 2
        self.fy = bottom - size
        self._walk_stride = max(6.0, WALK_STRIDE_RATIO * size)
        self._compute_pose(0.0)
        self._choose_frame(None)
        self._sync_pos()
        self.updateGeometry()

    # ================================================================ 屏幕与地面
    def _screen_geo(self) -> QRect:
        center = QPoint(int(self.fx + self._size / 2), int(self.fy + self._size / 2))
        screen = QGuiApplication.screenAt(center) or QGuiApplication.primaryScreen()
        return screen.availableGeometry()

    def _ground_y(self) -> float:
        geo = self._screen_geo()
        return float(geo.bottom() + 1 - self._size)

    def _place_initial(self) -> None:
        screen = QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()
        self.fx = float(geo.right() - self._size - 40)
        self.fy = float(geo.bottom() + 1 - self._size)

    def reset_position(self) -> None:
        self.touch()
        self.state = IDLE
        self._t_state = 0.0
        self._settle_t = 999.0
        self._jump_y = 0.0
        self._place_initial()
        self._compute_pose(0.0)
        self._choose_frame(None)
        self._sync_pos()
        self.show_pet()

    def show_pet(self) -> None:
        self.move(self._win_target())
        self.show()
        self.raise_()

    def pet_rect(self) -> QRect:
        """角色图片区域在屏幕上的矩形（不含透明内边距），用于气泡定位等。"""
        return QRect(self.x() + self._pad, self.y() + self._pad, self._size, self._size)

    def _win_target(self) -> QPoint:
        return QPoint(
            int(round(self.fx - self._pad)),
            int(round(self.fy - self._pad - self._jump_y)),
        )

    def _sync_pos(self) -> None:
        st = self.state
        if st in GROUNDED:
            self.fy = self._ground_y()
            geo = self._screen_geo()
            left = geo.left()
            right = geo.right() - self._size + 1
            if right >= left:
                self.fx = max(float(left), min(float(right), self.fx))
        if st != DRAG:
            pos = self._win_target()
            if pos.x() != self.x() or pos.y() != self.y():
                self.move(pos)

    # ================================================================ 状态切换
    def touch(self) -> None:
        """记录一次用户互动，重置自动睡觉倒计时。"""
        self._last_interact = time.monotonic()

    def _rand_idle_wait(self) -> float:
        return random.uniform(3.5, 9.0)

    def _walk_speed(self) -> float:
        return 82.0 * self._size / 128.0    # 平均逻辑像素/秒

    def _reset_blink(self, delay: tuple[float, float] = (1.8, 4.6)) -> None:
        self._blink_stage = -1
        self._next_blink = time.monotonic() + random.uniform(*delay)

    def enter_idle(self, settle_amp: float = 0.06) -> None:
        self.state = IDLE
        self._t_state = 0.0
        self._next_decide = self._rand_idle_wait()
        self._jump_y = 0.0
        self._settle_t = 0.0
        self._settle_amp = settle_amp
        self._breath_period = random.uniform(2.5, 3.3)
        self._reset_blink()

    def enter_sleep(self) -> None:
        self.state = SLEEP
        self._t_state = 0.0
        self._jump_y = 0.0
        self._settle_t = 999.0
        self._breath_period = 4.2
        self._reset_blink((99.0, 99.0))
        self.bubble.hide_now()

    def enter_happy(self, duration: float = 1.4) -> None:
        already = self.state == HAPPY
        self.state = HAPPY
        self._settle_t = 999.0
        self._breath_period = 2.1
        self._reset_blink((99.0, 99.0))
        if already:
            # 开心途中再次点击：不打断当前跳跃（避免瞬移），改为追加一次小跳或延长笑脸
            if self._t_state < HAPPY_MINI_AT:
                self._happy_mini = True
                self._happy_duration = max(self._happy_duration, HAPPY_MINI_AT + HAPPY_MINI_HOP_S + 0.02, float(duration))
            else:
                self._happy_duration = max(self._happy_duration, self._t_state + 0.45)
            return
        self._t_state = 0.0
        self._jump_y = 0.0
        self._happy_mini = float(duration) >= 1.34
        need = HAPPY_MINI_AT + HAPPY_MINI_HOP_S + 0.02 if self._happy_mini else float(duration)
        self._happy_duration = max(float(duration), need)

    def enter_walk(self) -> None:
        geo = self._screen_geo()
        left = float(geo.left())
        right = float(geo.right() - self._size + 1)
        if right - left < 40:
            return
        direction = random.choice((-1, 1))
        dist = random.uniform(110, 360) * self._size / 128.0
        target = self.fx + direction * dist
        if target < left or target > right:
            room_left = self.fx - left
            room_right = right - self.fx
            direction = -1 if room_left >= room_right else 1
            room = room_left if direction < 0 else room_right
            if room < 50:
                return
            dist = min(dist, room - 6)
            target = self.fx + direction * dist
        self.facing = direction
        self._walk_target_x = max(left, min(right, target))
        self._walk_start_x = self.fx
        self._walk_dist = abs(self._walk_target_x - self._walk_start_x)
        self._walk_dur = max(0.25, self._walk_dist / max(1.0, self._walk_speed()))
        self._walk_stride = max(6.0, WALK_STRIDE_RATIO * self._size)
        self._walk_phase = 0.0
        self._jump_y = 0.0
        self._settle_t = 999.0
        self._reset_blink((99.0, 99.0))
        self.state = WALK
        self._t_state = 0.0

    def celebrate(self) -> None:
        """外部触发（提醒、托盘点击）时的开心反馈。"""
        self.touch()
        if self.state != DRAG:
            self.enter_happy(1.6)

    # ================================================================ 主循环
    def _tick(self) -> None:
        now = self._clock.elapsed() / 1000.0
        dt = min(0.1, max(0.0, now - self._last_t))
        self._last_t = now
        self._t_state += dt
        self._anim_t += dt
        self._settle_t += dt

        st = self.state
        if st == IDLE:
            self._tick_idle()
            if self.state == IDLE:
                self._update_blink(time.monotonic())
        elif st == WALK:
            self._tick_walk()
        elif st == HAPPY:
            if self._t_state >= self._happy_duration:
                self.enter_idle(0.05)
        elif st == DRAG:
            self._tick_drag(dt)
        elif st == FALL:
            self._tick_fall(dt)

        old_rp = self._rp
        self._compute_pose(dt)
        self._choose_frame(old_rp)
        if self._prev_pix is not None:
            self._trans_t += dt
            if self._trans_t >= self._trans_dur:
                self._prev_pix = None
                self._prev_rp = None

        self._sync_pos()
        self.update()
        if self.bubble.isVisible():
            rect = self.pet_rect()
            if rect != self._last_bubble_rect:
                self._last_bubble_rect = QRect(rect)
                self.bubble.follow(rect)

    def _update_blink(self, now: float) -> None:
        if self._blink_stage < 0:
            if now >= self._next_blink:
                self._blink_stage = 0
                self._blink_stage_end = now + BLINK_STAGES[0][1]
            return
        while now >= self._blink_stage_end:
            self._blink_stage += 1
            if self._blink_stage >= len(BLINK_STAGES):
                self._blink_stage = -1
                self._next_blink = now + random.uniform(2.4, 5.8)
                break
            self._blink_stage_end = now + BLINK_STAGES[self._blink_stage][1]

    def _tick_idle(self) -> None:
        if self._t_state < self._next_decide:
            return
        idle_for = time.monotonic() - self._last_interact
        sleep_after = float(self.cfg.get("sleep_after_seconds", 60) or 0)
        if sleep_after > 0 and idle_for >= sleep_after:
            self.enter_sleep()
            return
        if self.cfg.get("walk_enabled", True) and random.random() < 0.8:
            self.enter_walk()
        self._t_state = 0.0
        self._next_decide = self._rand_idle_wait()

    def _tick_walk(self) -> None:
        if self._t_state >= self._walk_dur:
            self.fx = self._walk_target_x
            self.enter_idle(0.06)
            # 位置在 _compute_pose 中按 smoothstep 曲线计算

    def _tick_drag(self, dt: float) -> None:
        """被拎起时像钟摆一样随拖动速度摆动。"""
        now = time.monotonic()
        recent = [(t, x) for t, x in self._vx_hist if now - t <= 0.12]
        vx = 0.0
        if len(recent) >= 2:
            (t0, x0), (t1, x1) = recent[0], recent[-1]
            if t1 - t0 > 0.01:
                vx = (x1 - x0) / (t1 - t0)
        target = _clamp(vx * 0.022, -12.0, 12.0)
        self._drag_angle += (target - self._drag_angle) * min(1.0, dt * 10.0)

    def _tick_fall(self, dt: float) -> None:
        g = 3000.0 * self._size / 128.0
        self.vy = min(self.vy + g * dt, 2200.0)
        self.fx += self.vx * dt
        self.fy += self.vy * dt
        self._fall_angle += (0.0 - self._fall_angle) * min(1.0, dt * 5.0)

        geo = self._screen_geo()
        left = float(geo.left() - self._size * 0.25)
        right = float(geo.right() - self._size * 0.75)
        if self.fx < left:
            self.fx, self.vx = left, -self.vx * 0.45
        elif self.fx > right:
            self.fx, self.vx = right, -self.vx * 0.45
        self.vx *= 0.985 ** (dt * 60)

        floor_y = self._ground_y()
        if self.fy >= floor_y:
            self.fy = floor_y
            self.vx = 0.0
            self.vy = 0.0
            self.touch()
            self.enter_idle(0.12)   # 落地压扁回弹更明显
            if random.random() < 0.55:
                self.bubble.say(random.choice(LAND_LINES), 2400, self.pet_rect())

    # ================================================================ 程序化姿态
    def _compute_pose(self, dt: float) -> None:
        """根据状态与时间计算当前绘制姿态：旋转 / 缩放（脚底或握点为锚点）/ 位移 / 跳跃。"""
        st = self.state
        s = float(self._size)
        self._breath_phase += dt * math.tau / max(0.5, self._breath_period)
        self._sway_phase += dt * math.tau / 5.3
        b = math.sin(self._breath_phase)
        sw = math.sin(self._sway_phase)

        rp = {"angle": 0.0, "sx": 1.0, "sy": 1.0, "dx": 0.0, "dy": 0.0, "pivot": s}
        jump = 0.0

        if st == IDLE:
            # 呼吸：以脚底为锚点轻微起伏 + 头部轻摆
            rp["sy"] = 1.0 + 0.018 * b
            rp["sx"] = 1.0 - 0.007 * b
            rp["angle"] = 0.9 * sw
            if self._settle_t < SETTLE_S:
                t = self._settle_t
                osc = math.exp(-6.0 * t) * math.cos(math.tau * 3.2 * t)
                rp["sy"] *= 1.0 - self._settle_amp * osc
                rp["sx"] *= 1.0 + self._settle_amp * 0.45 * osc

        elif st == WALK:
            u = _clamp(self._t_state / max(1e-3, self._walk_dur), 0.0, 1.0)
            e = _smooth(u)
            speed_norm = 4.0 * u * (1.0 - u)          # 速度曲线：0 → 1 → 0
            self.fx = self._walk_start_x + self.facing * self._walk_dist * e
            walked = self._walk_dist * e
            phase = walked / self._walk_stride
            self._walk_phase = phase
            # 身体随步态起伏：迈步中段抬起，换脚瞬间落地
            bob = abs(math.sin(math.pi * phase)) * 0.026 * s * (0.35 + 0.65 * speed_norm)
            rp["dy"] = -bob
            # 前倾 + 换脚时的左右小晃
            rp["angle"] = self.facing * (
                2.4 * speed_norm + 0.9 * math.sin(math.pi * phase) * speed_norm
            )
            c = math.cos(math.tau * phase)
            rp["sy"] = 1.0 - 0.014 * c
            rp["sx"] = 1.0 + 0.007 * c

        elif st == SLEEP:
            rp["sy"] = 1.0 + 0.024 * b
            rp["sx"] = 1.0 - 0.010 * b
            rp["angle"] = 0.8 * sw

        elif st == HAPPY:
            t = self._t_state
            h = 0.26 * s
            hop = None
            if t < HAPPY_HOP_S or not self._happy_mini:
                hop = self._hop_curve(t, HAPPY_ANT_S, HAPPY_AIR_S, HAPPY_LAND_S, h)
            if hop is None and self._happy_mini and t >= HAPPY_MINI_AT:
                hop = self._hop_curve(
                    t - HAPPY_MINI_AT, HAPPY_MINI_ANT_S, HAPPY_MINI_AIR_S, HAPPY_MINI_LAND_S, 0.14 * s
                )
            if hop is not None:
                jump, rp["sy"], rp["sx"] = hop
            else:
                rp["sy"] = 1.0 + 0.016 * b
                rp["sx"] = 1.0 - 0.006 * b
                rp["angle"] = 1.2 * sw

        elif st == DRAG:
            rp["pivot"] = 0.0                      # 以头顶握点为轴摆动
            rp["angle"] = self._drag_angle
            rp["dy"] = 0.8 * math.sin(self._sway_phase * 3.0)

        elif st == FALL:
            rp["pivot"] = s / 2.0                   # 以身体中心为轴
            rp["angle"] = self._fall_angle
            air = _clamp(self.vy / 2200.0, 0.0, 1.0)
            rp["sy"] = 1.0 + 0.055 * air
            rp["sx"] = 1.0 - 0.028 * air

        self._jump_y = jump
        self._rp = rp

    @staticmethod
    def _hop_curve(t: float, ant: float, air: float, land: float, h: float):
        """一次跳跃的姿态曲线：返回 (jump_y, sy, sx)；不在跳跃区间内返回 None。"""
        if t < 0.0 or t >= ant + air + land:
            return None
        if t < ant:                                   # 下蹲蓄力
            k = _smooth(t / ant)
            return 0.0, 1.0 - 0.14 * k, 1.0 + 0.055 * k
        if t < ant + air:                             # 腾空：抛物线 + 起落拉伸
            v = (t - ant) / air
            jump = 4.0 * h * v * (1.0 - v)
            stretch = 0.06 * (1.0 - 4.0 * v * (1.0 - v))
            return jump, 1.0 + stretch, 1.0 - 0.5 * stretch
        lt = t - ant - air                            # 落地：阻尼回弹
        osc = math.exp(-5.0 * lt) * math.cos(math.tau * 3.2 * lt)
        return 0.0, 1.0 - 0.15 * osc, 1.0 + 0.06 * osc

    # ================================================================ 帧选择与切换
    @staticmethod
    def _base_name(key: str) -> str:
        base = key[:-5] if key.endswith("_flip") else key
        return "idle" if base in ("blink", "blink_half") else base

    def _choose_frame(self, old_rp: dict | None) -> None:
        st = self.state
        name = "idle"
        flip = False
        if st == WALK:
            idx = int(self._walk_phase) % 2
            name = "walk1" if idx == 0 else "walk2"
            flip = self.facing < 0
        elif st == SLEEP:
            name = "sleep"
        elif st == HAPPY:
            name = "happy"
        elif st in (DRAG, FALL):
            name = "drag"
        else:
            if self._blink_stage == 0 or self._blink_stage == 2:
                name = "blink_half"
            elif self._blink_stage == 1:
                name = "blink"

        key = name + ("_flip" if flip else "")
        if key == self._frame_key:
            return

        old_key = self._frame_key
        fade = False
        if self._cur_pix is not None and old_key is not None and old_rp is not None:
            old_base = self._base_name(old_key)
            new_base = self._base_name(key)
            old_walk = old_base in ("walk1", "walk2")
            new_walk = new_base in ("walk1", "walk2")
            if old_walk and new_walk:
                fade = False                       # 换脚步帧保持利落，不叠影
            elif old_base != new_base:
                fade = True

        if fade:
            self._prev_pix = self._cur_pix
            self._prev_rp = dict(old_rp)
            self._trans_t = 0.0
            self._trans_dur = TRANSITION_S
        else:
            self._prev_pix = None
            self._prev_rp = None

        self._frame_key = key
        if flip and name in self._pix_flip:
            self._cur_pix = self._pix_flip[name]
        else:
            self._cur_pix = self._pix.get(name, self._pix["idle"])

    # ================================================================ 绘制
    def _draw_pose(self, painter: QPainter, pix: QPixmap, rp: dict, opacity: float) -> None:
        if pix is None or opacity <= 0.001:
            return
        s = float(self._size)
        pivot = float(rp.get("pivot", s))
        painter.save()
        painter.setOpacity(opacity)
        painter.translate(self._pad + s / 2.0 + float(rp.get("dx", 0.0)), self._pad + pivot + float(rp.get("dy", 0.0)))
        if rp.get("angle", 0.0):
            painter.rotate(float(rp["angle"]))
        sx, sy = float(rp.get("sx", 1.0)), float(rp.get("sy", 1.0))
        if sx != 1.0 or sy != 1.0:
            painter.scale(sx, sy)
        painter.drawPixmap(QPointF(-s / 2.0, -pivot), pix)
        painter.restore()

    def paintEvent(self, event) -> None:  # noqa: N802
        if self._cur_pix is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.Antialiasing, True)
        if self._prev_pix is not None and self._prev_rp is not None and self._trans_dur > 0:
            k = _clamp(self._trans_t / self._trans_dur, 0.0, 1.0)
            self._draw_pose(painter, self._prev_pix, self._prev_rp, 1.0 - k)
            self._draw_pose(painter, self._cur_pix, self._rp, k)
        else:
            self._draw_pose(painter, self._cur_pix, self._rp, 1.0)
        painter.end()

    # ================================================================ 鼠标交互
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            gp = event.globalPosition().toPoint()
            self._press_global = gp
            self._drag_offset = gp - self.frameGeometry().topLeft()
            self._pressed = True
            self._dragging = False
            self._vx_hist = [(time.monotonic(), float(gp.x()))]
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._pressed:
            return
        gp = event.globalPosition().toPoint()
        if not self._dragging and (gp - self._press_global).manhattanLength() >= 5:
            self._dragging = True
            self.state = DRAG
            self._t_state = 0.0
            self._jump_y = 0.0
            self._prev_pix = None
            self._prev_rp = None
            self.vx = 0.0
            self.vy = 0.0
            self.touch()
            self.bubble.hide_now()
        if self._dragging:
            pos = gp - self._drag_offset
            self.fx, self.fy = float(pos.x()) + self._pad, float(pos.y()) + self._pad
            self.move(pos)
            now = time.monotonic()
            self._vx_hist.append((now, float(gp.x())))
            while len(self._vx_hist) > 8:
                self._vx_hist.pop(0)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            super().mouseReleaseEvent(event)
            return
        was_drag = self._dragging
        self._pressed = False
        self._dragging = False
        if was_drag:
            now = time.monotonic()
            recent = [(t, x) for t, x in self._vx_hist if now - t <= 0.12]
            vx = 0.0
            if len(recent) >= 2:
                (t0, x0), (t1, x1) = recent[0], recent[-1]
                if t1 - t0 > 0.01:
                    vx = (x1 - x0) / (t1 - t0)
            self.vx = max(-850.0, min(850.0, vx * 0.55))
            self.vy = 0.0
            self._fall_angle = self._drag_angle
            self.state = FALL
            self._t_state = 0.0
        else:
            self._on_click()
        event.accept()

    def _on_click(self) -> None:
        self.touch()
        if self.state == SLEEP:
            self.enter_happy(1.2)
            self.bubble.say(random.choice(WAKE_LINES), 2400, self.pet_rect())
        else:
            self.enter_happy(1.4)
            if random.random() < 0.6:
                self.bubble.say(random.choice(CLICK_LINES), 2200, self.pet_rect())

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        # 双击 = 再来一次开心（避免触发两次点击的怪异感）
        self.touch()
        self.enter_happy(1.6)
        self.bubble.say(random.choice(["嘿嘿嘿～", "双倍开心！"]), 2200, self.pet_rect())
        event.accept()
