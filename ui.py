from datetime import datetime
from time import monotonic

import keyring
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QThread, QTimer, Signal, Slot
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QColorDialog, QComboBox, QFrame, QHBoxLayout, QLabel,
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QMenu, QMessageBox, QSpinBox, QSystemTrayIcon,
    QInputDialog, QLineEdit, QMainWindow, QPushButton, QSlider, QStackedWidget,
    QVBoxLayout, QWidget,
)

from circadian import PROFILE, POLL_INTERVAL, UPDATE_INTERVAL, get_target_temperature, needs_update
from settings import SCENES, load_settings, save_settings
from startup import startup_enabled, set_startup
from yandex_api import YandexAPI, YandexAPIError

STYLE = """
QWidget { background: #17191f; color: #e8eaf0; font-family: 'Segoe UI'; font-size: 13px; }
QFrame#panel { background: #20232c; border: 1px solid #303440; border-radius: 13px; }
QFrame#panel QLabel, QFrame#panel QWidget#transparent { background: transparent; }
QLabel#heading { font-size: 25px; font-weight: 650; }
QLabel#muted { color: #a4acbb; }
QLabel#value { color: #e4c39b; font-size: 16px; font-weight: 600; }
QPushButton { background: #292e39; border: 1px solid #3b414f; border-radius: 8px; padding: 9px 12px; }
QPushButton:hover { background: #353c49; }
QPushButton:checked { background: #c6a37b; color: #181b22; border-color: #e0be94; font-weight: 600; }
QPushButton:disabled, QComboBox:disabled { color: #697180; background: #222630; border-color: #303440; }
QPushButton#power:checked { background: #225746; color: #b7f4d6; border-color: #3a8b6a; }
QSlider { background: transparent; min-height: 27px; }
QSlider::groove:horizontal { height: 7px; background: #383d4b; border-radius: 3px; }
QSlider::sub-page:horizontal { background: #c6a37b; border-radius: 3px; }
QSlider::handle:horizontal { background: #f0dfc9; width: 17px; margin: -5px 0; border-radius: 8px; }
QSlider::handle:horizontal:disabled { background: #697180; }
QComboBox, QLineEdit { background: #292e39; border: 1px solid #3b414f; border-radius: 7px; padding: 8px; }
QComboBox QAbstractItemView { background: #292e39; selection-background-color: #555b68; }
"""


class ApiWorker(QObject):
    finished = Signal(object)
    stopped = Signal()

    def __init__(self):
        super().__init__()
        self.api = None
        self.device_id = None
        self.previous_on = None
        self.last_auto = None

    def _auto(self, state, profile, force=False):
        now = monotonic()
        if not state.get("online") or state.get("on") is not True:
            self.previous_on = False
            return state
        due = (self.last_auto is None or now - self.last_auto >= UPDATE_INTERVAL)
        if force or self.previous_on is not True or due:
            target = get_target_temperature(profile=profile)
            if needs_update(state, target):
                self.api.set_temperature(self.device_id, target)
                self.last_auto = now
                self.previous_on = True
                return self.api.get_state(self.device_id)
            self.last_auto = now
        self.previous_on = True
        return state

    @Slot(object)
    def run(self, task):
        kind, value, mode, profile = task
        result = {"kind": kind, "state": None, "error": None, "warning": None}
        try:
            if kind == "connect":
                candidate = YandexAPI(value)
                try:
                    lamp = candidate.find_lamp()
                    state = candidate.get_state(lamp["id"])
                except Exception:
                    candidate.close()
                    raise
                if self.api is not None:
                    self.api.close()
                self.api = candidate
                self.device_id = lamp["id"]
                self.previous_on = None
                self.last_auto = None
                try:
                    keyring.set_password("AmbiControl", "yandex_oauth_token", value)
                except Exception:
                    result["warning"] = "Токен не удалось сохранить в Windows."
                if mode == "auto":
                    state = self._auto(state, profile, True)
            else:
                if self.api is None:
                    raise YandexAPIError("Сначала подключи лампу")
                if kind == "power":
                    self.api.set_power(self.device_id, value)
                    self.previous_on = None
                    if value and mode == "auto":
                        # Power command has been acknowledged. Do not wait for the next poll.
                        self.api.set_temperature(self.device_id, get_target_temperature(profile=profile))
                        self.last_auto = monotonic()
                elif kind == "brightness":
                    self.api.set_brightness(self.device_id, value)
                elif kind == "white":
                    self.api.set_temperature(self.device_id, value)
                elif kind == "rgb":
                    self.api.set_color(self.device_id, *value)
                elif kind == "scene":
                    self.api.set_scene(self.device_id, value)
                state = self.api.get_state(self.device_id)
                if mode == "auto" and kind != "power":
                    state = self._auto(state, profile, kind == "auto")
            result["state"] = state
        except Exception as exc:
            result["error"] = str(exc)
        result["connected"] = self.api is not None
        self.finished.emit(result)

    @Slot()
    def shutdown(self):
        try:
            if self.api is not None:
                self.api.close()
        finally:
            self.stopped.emit()


class DayGraph(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(116)
        self.profile = PROFILE

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        left, right, top, bottom = 38, w - 13, 10, h - 24
        if right <= left or bottom <= top:
            return
        def pos(hour, temp):
            return QPointF(left + (right-left)*hour/24, bottom-(bottom-top)*(temp-2700)/3800)
        p.setFont(QFont("Segoe UI", 8))
        for temp in (2700, 4500, 6500):
            y = pos(0, temp).y()
            p.setPen(QPen(QColor("#343946"), 1))
            p.drawLine(QPointF(left, y), QPointF(right, y))
            p.setPen(QColor("#a4acbb"))
            p.drawText(QRectF(0, y-8, left-5, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(temp))
        gradient = QLinearGradient(left, 0, right, 0)
        gradient.setColorAt(0, QColor("#ebaf70")); gradient.setColorAt(.5, QColor("#9ec9fc")); gradient.setColorAt(1, QColor("#ebaf70"))
        path = QPainterPath(pos(*self.profile[0]))
        for point in self.profile[1:]:
            path.lineTo(pos(*point))
        p.setPen(QPen(QBrush(gradient), 2.5))
        p.drawPath(path)
        now = datetime.now()
        hour = now.hour + now.minute/60 + now.second/3600
        dot = pos(hour, get_target_temperature(now, self.profile))
        p.setPen(QPen(QColor("#ece7dc"), 1)); p.setBrush(QColor("#e9b77f"))
        p.drawEllipse(dot, 4.5, 4.5)
        p.setPen(QColor("#a4acbb"))
        for hour in (0, 6, 12, 18, 24):
            x = pos(hour, 2700).x()
            p.drawText(QRectF(x-13, bottom+5, 26, 16), Qt.AlignmentFlag.AlignCenter, f"{hour:02d}")


class LampPreview(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(112)
        self.tint = QColor("#ffe5c3")
        self.power = False
        self.brightness = 0

    def set_state(self, state):
        self.power = state.get("online") and state.get("on") is True
        self.brightness = state.get("brightness") or 1
        hsv = state.get("hsv")
        temp = state.get("temperature_k")
        if isinstance(hsv, dict):
            self.tint = QColor.fromHsv(int(hsv.get("h", 0)) % 360, round(hsv.get("s", 0)*2.55), round(hsv.get("v", 100)*2.55))
        elif temp is not None:
            ratio = max(0, min(1, (temp-2700)/3800))
            self.tint = QColor(round(255-40*ratio), round(172+59*ratio), round(95+160*ratio))
        else:
            self.tint = QColor("#b5a8e8")
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.width()/2, self.height()/2
        tint = QColor(self.tint if self.power else QColor("#454a56"))
        if self.power:
            glow = QRadialGradient(QPointF(cx, cy), 75)
            center = QColor(tint); center.setAlpha(round(40 + self.brightness*1.35))
            edge = QColor(tint); edge.setAlpha(0)
            glow.setColorAt(0, center); glow.setColorAt(1, edge)
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(glow))
            p.drawEllipse(QPointF(cx, cy), 75, 58)
        body = QRectF(cx-26, 6, 52, self.height()-17)
        p.setPen(Qt.PenStyle.NoPen)
        shade = QLinearGradient(body.left(), 0, body.right(), 0)
        shade.setColorAt(0, tint.darker(125)); shade.setColorAt(.5, tint.lighter(115)); shade.setColorAt(1, tint.darker(115))
        p.setBrush(QBrush(shade)); p.drawRoundedRect(body, 19, 19)
        p.setBrush(QColor("#646977")); p.drawRoundedRect(QRectF(cx-26, body.bottom()-9, 52, 14), 5, 5)


def muted(text):
    label = QLabel(text); label.setObjectName("muted"); return label


def panel():
    frame = QFrame(); frame.setObjectName("panel")
    layout = QVBoxLayout(frame); layout.setContentsMargins(15, 12, 15, 12); layout.setSpacing(7)
    return frame, layout


class MainWindow(QMainWindow):
    request = Signal(object)
    stop_worker = Signal()

    def __init__(self, token):
        super().__init__()
        self.setWindowTitle("AmbiControl")
        self.setMinimumWidth(420)
        self.settings = load_settings()
        self.mode = self.settings["mode"]
        self.state = {}
        self.connected = False
        self.busy = False
        self.active_kind = None
        self.pending = None
        self.closing = False
        self.quit_requested = False
        self.retry_token = token
        self.last_connect = None
        self._build()
        self._build_tray()
        self.thread = QThread(self)
        self.worker = ApiWorker()
        self.worker.moveToThread(self.thread)
        self.request.connect(self.worker.run)
        self.worker.finished.connect(self._finished)
        self.stop_worker.connect(self.worker.shutdown, Qt.ConnectionType.QueuedConnection)
        self.worker.stopped.connect(self.thread.quit)
        self.thread.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.close)
        self.thread.start()
        self.timer = QTimer(self)
        self.timer.setInterval(POLL_INTERVAL * 1000)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        self._refresh_controls()
        self._submit("connect", token)

    def _build(self):
        root = QWidget(); self.setCentralWidget(root)
        layout = QVBoxLayout(root); layout.setContentsMargins(17, 15, 17, 15); layout.setSpacing(11)
        heading = QHBoxLayout()
        title = QLabel("AmbiControl"); title.setObjectName("heading")
        heading.addWidget(title); heading.addStretch()
        self.settings_button = QPushButton("Настройки"); self.settings_button.clicked.connect(self._open_settings); heading.addWidget(self.settings_button)
        self.token_button = QPushButton("Токен"); self.token_button.clicked.connect(self._change_token); heading.addWidget(self.token_button)
        layout.addLayout(heading)
        card, card_layout = panel(); layout.addWidget(card)
        row = QHBoxLayout(); self.connection = muted("Подключение…"); row.addWidget(self.connection); row.addStretch()
        self.power = QPushButton("Выключена"); self.power.setObjectName("power"); self.power.setCheckable(True); self.power.clicked.connect(self._power); row.addWidget(self.power)
        card_layout.addLayout(row)
        self.preview = LampPreview(); card_layout.addWidget(self.preview)
        self.actual = QLabel("—"); self.actual.setAlignment(Qt.AlignmentFlag.AlignCenter); self.actual.setObjectName("value"); card_layout.addWidget(self.actual)
        mode_row = QHBoxLayout(); self.group = QButtonGroup(self); self.buttons = {}
        for name, title in (("auto", "Авто"), ("white", "Белый"), ("rgb", "RGB"), ("scene", "Эффекты")):
            button = QPushButton(title); button.setCheckable(True); self.group.addButton(button); mode_row.addWidget(button); self.buttons[name] = button
            button.clicked.connect(lambda checked, m=name: self._select_mode(m))
        self.buttons[self.mode].setChecked(True); layout.addLayout(mode_row)
        brightness_card, bl = panel(); layout.addWidget(brightness_card)
        row = QHBoxLayout(); row.addWidget(QLabel("Яркость")); row.addStretch(); self.brightness_text = QLabel("—"); self.brightness_text.setObjectName("value"); row.addWidget(self.brightness_text); bl.addLayout(row)
        self.brightness = QSlider(Qt.Orientation.Horizontal); self.brightness.setRange(1, 100); self.brightness.setValue(50); bl.addWidget(self.brightness)
        self.brightness.valueChanged.connect(lambda value: self.brightness_text.setText(f"{value}%"))
        self._wire_slider(self.brightness, "brightness")
        self.stack = QStackedWidget(); layout.addWidget(self.stack)
        auto, al = panel(); self.stack.addWidget(auto)
        row = QHBoxLayout(); row.addWidget(QLabel("Целевая температура")); row.addStretch(); self.target = QLabel(); self.target.setObjectName("value"); row.addWidget(self.target); al.addLayout(row)
        self.graph = DayGraph(); al.addWidget(self.graph)
        al.addWidget(muted("Состояние: 10 с · коррекция: 30 с"))
        self.profile_button = QPushButton("Изменить суточный профиль"); self.profile_button.clicked.connect(self._open_settings); al.addWidget(self.profile_button)
        white, wl = panel(); self.stack.addWidget(white)
        row = QHBoxLayout(); row.addWidget(QLabel("Температура")); row.addStretch(); self.temperature_text = QLabel(); self.temperature_text.setObjectName("value"); row.addWidget(self.temperature_text); wl.addLayout(row)
        self.temperature = QSlider(Qt.Orientation.Horizontal); self.temperature.setRange(27,65); self.temperature.setValue(round(self.settings["temperature"]/100)); wl.addWidget(self.temperature)
        self.temperature.valueChanged.connect(lambda value: self.temperature_text.setText(f"{value*100} K")); self.temperature_text.setText(f"{self.temperature.value()*100} K")
        self._wire_slider(self.temperature, "white")
        row = QHBoxLayout(); row.addWidget(muted("2700 K · тёплый")); row.addStretch(); row.addWidget(muted("6500 K · холодный")); wl.addLayout(row); wl.addStretch()
        rgb, rl = panel(); self.stack.addWidget(rgb); rl.addWidget(QLabel("Произвольный цвет"))
        self.color_button = QPushButton(); self.color_button.clicked.connect(self._choose_color); rl.addWidget(self.color_button); self._color_label(); rl.addWidget(muted("Выбери оттенок в палитре Windows/Qt.")); rl.addStretch()
        scene, sl = panel(); self.stack.addWidget(scene); sl.addWidget(QLabel("Заводские эффекты"))
        self.scene = QComboBox(); [self.scene.addItem(name, key) for key, name in SCENES.items()]; self.scene.setCurrentIndex(self.scene.findData(self.settings["scene"])); self.scene.activated.connect(self._scene_changed); sl.addWidget(self.scene); sl.addWidget(muted("Эффекты воспроизводятся самой лампой.")); sl.addStretch()
        footer = QHBoxLayout(); self.status = muted("Ожидание ответа API"); self.status.setWordWrap(True); footer.addWidget(self.status, 1); self.refresh = QPushButton("Обновить"); self.refresh.clicked.connect(self._tick); footer.addWidget(self.refresh); layout.addLayout(footer)
        self._show_mode(); self._update_target()

    def _wire_slider(self, slider, kind):
        # Dragging sends only on release; keyboard input is debounced.
        timer = QTimer(self); timer.setSingleShot(True); timer.setInterval(350)
        timer.timeout.connect(lambda: self._slider_command(slider, kind))
        slider.valueChanged.connect(lambda _: timer.start() if not slider.isSliderDown() and slider.isEnabled() else None)
        slider.sliderPressed.connect(timer.stop)
        slider.sliderReleased.connect(lambda: (timer.stop(), self._slider_command(slider, kind)))
        slider._send_timer = timer

    def _slider_command(self, slider, kind):
        if not slider.isEnabled() or slider.isSliderDown():
            return
        value = slider.value()
        if kind == "white":
            value *= 100
            self.settings["temperature"] = value
            self._save()
        self._submit(kind, value)

    def _save(self):
        try:
            save_settings(self.settings)
        except OSError as exc:
            self.status.setText(f"Не удалось сохранить настройки: {exc}")

    def _show_mode(self):
        self.stack.setCurrentIndex(("auto", "white", "rgb", "scene").index(self.mode))
        self.buttons[self.mode].setChecked(True)

    def _select_mode(self, mode):
        if mode == self.mode:
            return
        self.mode = mode; self.settings["mode"] = mode; self._save(); self._show_mode()
        if mode == "auto":
            self._submit("auto", None)
        elif self.state.get("on") is True and self.state.get("online"):
            value = {"white": self.settings["temperature"], "rgb": self.settings["hsv"], "scene": self.settings["scene"]}[mode]
            self._submit(mode, value)
        else:
            self._refresh_controls()

    def _power(self, checked):
        self._submit("power", bool(checked))

    def _color_label(self):
        h, s, v = self.settings["hsv"]
        color = QColor.fromHsv(h, round(s*2.55), round(v*2.55))
        self.color_button.setText(f"Выбрать цвет  {color.name().upper()}")
        fg = "#17191f" if color.lightness() > 145 else "#ffffff"
        self.color_button.setStyleSheet(f"QPushButton:enabled {{ background: {color.name()}; color: {fg}; }}")

    def _choose_color(self):
        h, s, v = self.settings["hsv"]
        color = QColorDialog.getColor(QColor.fromHsv(h, round(s*2.55), round(v*2.55)), self, "Цвет лампы")
        if color.isValid():
            h, s, v, _ = color.getHsv()
            self.settings["hsv"] = [max(0,h), round(s*100/255), round(v*100/255)]
            self._save(); self._color_label(); self._submit("rgb", self.settings["hsv"])

    def _scene_changed(self, index):
        self.settings["scene"] = self.scene.itemData(index); self._save(); self._submit("scene", self.settings["scene"])

    def _change_token(self):
        token, ok = QInputDialog.getText(self, "OAuth-токен", "Новый OAuth-токен:", QLineEdit.EchoMode.Password)
        if ok and token.strip():
            self._submit("connect", token.strip())

    def _update_target(self):
        self.graph.profile = self.settings["profile"]
        self.target.setText(f"{get_target_temperature(profile=self.graph.profile)} K"); self.graph.update()

    def _tick(self):
        self._update_target()
        if self.busy or self.closing:
            return
        if self.connected:
            self._submit("poll", None)
        elif self.last_connect is None or monotonic() - self.last_connect >= 60:
            self._submit("connect", self.retry_token)

    def _submit(self, kind, value):
        if self.closing:
            return
        if self.busy:
            if kind != "poll":
                self.pending = (kind, value, self.mode, tuple(map(tuple, self.settings["profile"])))
                self._refresh_controls()
            return
        self._start((kind, value, self.mode, tuple(map(tuple, self.settings["profile"]))))

    def _start(self, task):
        self.busy = True; self.active_kind = task[0]
        if task[0] == "connect":
            self.retry_token = task[1]
            self.last_connect = monotonic()
        self.status.setText("Синхронизация…" if task[0] == "poll" else "Выполняю команду…")
        self._refresh_controls(); self.request.emit(task)

    @Slot(object)
    def _finished(self, result):
        self.busy = False; self.active_kind = None; self.connected = result["connected"]
        if result["state"] is not None:
            self.state = result["state"]
        if self.closing:
            return
        if self.pending is not None:
            task, self.pending = self.pending, None
            self._start(task); return
        if result["error"] and result["state"] is None and result["kind"] == "poll":
            self.state = {**self.state, "online": False}
        self._render_state()
        if result["error"]:
            self.status.setText("Ошибка: " + result["error"])
        elif result["warning"]:
            self.status.setText(result["warning"])
        else:
            self.status.setText("Обновлено в " + datetime.now().strftime("%H:%M:%S"))
        self._refresh_controls()

    def _render_state(self):
        state = self.state
        online = bool(state.get("online")); on = state.get("on") is True
        self.connection.setText("●  Эмби лампа · В сети" if online else "○  Лампа недоступна")
        self.power.setChecked(on); self.power.setText("Включена" if on else "Выключена")
        self.preview.set_state(state)
        temp = state.get("temperature_k"); bright = state.get("brightness")
        self.actual.setText("Нет связи" if not online else "Выключена" if not on else (f"{temp} K" if temp is not None else "Цветное освещение / эффект") + (f"  ·  {bright}%" if bright is not None else ""))
        if bright is not None and not self.brightness.isSliderDown() and not self.brightness._send_timer.isActive():
            self.brightness.blockSignals(True); self.brightness.setValue(bright); self.brightness.blockSignals(False); self.brightness_text.setText(f"{bright}%")
        self._update_target()

    def _refresh_controls(self):
        locked = (self.busy and self.active_kind != "poll") or self.pending is not None or self.closing
        available = self.connected and bool(self.state.get("online")) and not locked
        lit = available and self.state.get("on") is True
        self.power.setEnabled(available)
        self.brightness.setEnabled(lit)
        self.temperature.setEnabled(lit and self.mode == "white")
        self.color_button.setEnabled(lit and self.mode == "rgb")
        self.scene.setEnabled(lit and self.mode == "scene")
        for mode, button in self.buttons.items():
            button.setEnabled(available and (lit or mode == "auto"))
        self.token_button.setEnabled(not locked)
        self.refresh.setEnabled(self.connected and not self.busy)
        self.settings_button.setEnabled(not locked)
        self.profile_button.setEnabled(not locked)
        if self.tray is not None:
            self.tray_power.setEnabled(available)
            self.tray_auto.setEnabled(available)
            self.tray_power.setText("Выключить лампу" if self.state.get("on") is True else "Включить лампу")
            self.tray_auto.setChecked(self.mode == "auto")
            self.tray.setToolTip("AmbiControl · " + ("Авто" if self.mode == "auto" else "Ручной режим") + (" · Нет связи" if not self.state.get("online") else ""))

    def _build_tray(self):
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(QApplication.windowIcon(), self)
        self.tray_menu = QMenu(self)
        self.tray_menu.addAction("Открыть AmbiControl", self._restore)
        self.tray_menu.addSeparator()
        self.tray_power = self.tray_menu.addAction("Включить лампу")
        self.tray_power.triggered.connect(lambda: self._power(self.state.get("on") is not True))
        self.tray_auto = self.tray_menu.addAction("Циркадный режим")
        self.tray_auto.setCheckable(True)
        self.tray_auto.triggered.connect(self._toggle_auto)
        self.tray_menu.addSeparator()
        self.tray_menu.addAction("Выход", self._quit)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()

    def _toggle_auto(self, checked):
        if checked:
            self._select_mode("auto")
        else:
            current = self.state.get("temperature_k")
            if current is None:
                current = get_target_temperature(profile=self.settings["profile"])
            self.settings["temperature"] = max(2700, min(6500, round(current/100)*100))
            self.temperature._send_timer.stop()
            self.temperature.blockSignals(True)
            self.temperature.setValue(self.settings["temperature"] // 100)
            self.temperature.blockSignals(False)
            self.temperature_text.setText(f'{self.settings["temperature"]} K')
            self._select_mode("white")

    def _restore(self):
        if not self.closing:
            self.showNormal(); self.raise_(); self.activateWindow()

    def _tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self._restore()

    def _quit(self):
        self.quit_requested = True
        self.close()

    def _open_settings(self):
        dialog = QDialog(self); dialog.setWindowTitle("Настройки AmbiControl")
        layout = QVBoxLayout(dialog)
        startup = QCheckBox("Запускать вместе с Windows (в трее)")
        try:
            startup.setChecked(startup_enabled())
        except OSError:
            startup.setEnabled(False)
        layout.addWidget(startup)
        layout.addWidget(QLabel("Суточный профиль · температура света"))
        form = QFormLayout(); layout.addLayout(form)
        inputs = []
        for hour, temp in self.settings["profile"][:-1]:
            spin = QSpinBox(); spin.setRange(2700, 6500); spin.setSingleStep(100); spin.setSuffix(" K"); spin.setValue(temp)
            form.addRow(f"{hour:02d}:00", spin); inputs.append((hour, spin))
        note = muted("Между точками температура меняется постепенно. 24:00 совпадает с 00:00."); note.setWordWrap(True); layout.addWidget(note)
        reset = QPushButton("Вернуть исходный профиль")
        reset.clicked.connect(lambda: [spin.setValue(temp) for (_, spin), (_, temp) in zip(inputs, PROFILE)])
        layout.addWidget(reset)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject); layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        profile = [[hour, round(spin.value()/100)*100] for hour, spin in inputs]
        profile.append([24, profile[0][1]])
        if startup.isEnabled():
            try:
                set_startup(startup.isChecked())
            except OSError as exc:
                QMessageBox.warning(self, "Автозапуск", str(exc))
        changed = profile != self.settings["profile"]
        self.settings["profile"] = profile; self._save(); self._update_target()
        if changed and self.mode == "auto" and self.connected:
            # Never replace a queued user command; the next poll uses the new profile.
            if self.pending is None:
                self._submit("auto", None)

    def closeEvent(self, event):
        if self.tray is not None and not self.quit_requested:
            event.ignore(); self.hide(); return
        if not self.thread.isRunning():
            if self.tray is not None:
                self.tray.hide()
            event.accept()
            QApplication.instance().quit()
            return
        event.ignore()
        if not self.closing:
            self.closing = True; self.timer.stop(); self.pending = None
            self.status.setText("Завершение сетевого запроса…")
            self._refresh_controls()
            self.stop_worker.emit()
