# узел: meridian/so2_mobile_menu_verified
# deps: kivy==2.3.0, requests==2.32.3, urllib3==2.2.3
# параметры: сохранить как main.py рядом с buildozer.spec

import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path

import requests
from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, Line, RoundedRectangle
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput

DEFAULT_API_URL = os.environ.get("SO2_CHECKER_API_URL", "")
STATE_FILE = Path("so2_scanner_state.json")

COL_BG = (0.043, 0.059, 0.090, 1)       # #0B0F17
COL_CARD = (0.078, 0.106, 0.161, 1)     # #141B29
COL_INPUT = (0.055, 0.075, 0.118, 1)    # #0E131E
COL_BORDER = (0.165, 0.220, 0.310, 1)   # #2A384F
COL_ACCENT = (0.0, 0.898, 1.0, 1)       # #00E5FF
COL_SUCCESS = (0.063, 0.725, 0.506, 1)  # #10B981
COL_DANGER = (0.937, 0.267, 0.267, 1)   # #EF4444
COL_MUTED = (0.580, 0.639, 0.722, 1)    # #94A3B8
COL_TEXT = (0.945, 0.961, 0.976, 1)     # #F1F5F9


def style_card(widget, bg_color=COL_CARD, border_color=COL_BORDER, radius=14):
    with widget.canvas.before:
        bg_col = Color(*bg_color)
        bg_rect = RoundedRectangle(
            pos=widget.pos, size=widget.size, radius=[dp(radius)]
        )
        bd_col = Color(*border_color)
        bd_line = Line(
            rounded_rectangle=(
                widget.x,
                widget.y,
                widget.width,
                widget.height,
                dp(radius),
            ),
            width=dp(1),
        )
    widget._card_bg_col = bg_col
    widget._card_bg_rect = bg_rect
    widget._card_bd_col = bd_col
    widget._card_bd_line = bd_line

    def _sync(inst, _val):
        inst._card_bg_rect.pos = inst.pos
        inst._card_bg_rect.size = inst.size
        inst._card_bd_line.rounded_rectangle = (
            inst.x,
            inst.y,
            inst.width,
            inst.height,
            dp(radius),
        )

    widget.bind(pos=_sync, size=_sync)


class StyledInput(TextInput):
    def __init__(self, **kwargs):
        kwargs.setdefault("multiline", False)
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_active", "")
        kwargs.setdefault("background_color", COL_INPUT)
        kwargs.setdefault("foreground_color", COL_TEXT)
        kwargs.setdefault("hint_text_color", COL_MUTED)
        kwargs.setdefault("cursor_color", COL_ACCENT)
        kwargs.setdefault("padding", [dp(10), dp(10), dp(10), dp(10)])
        kwargs.setdefault("font_size", dp(14))
        super().__init__(**kwargs)
        with self.canvas.after:
            self._line_col = Color(*COL_BORDER)
            self._line = Line(
                rounded_rectangle=(self.x, self.y, self.width, self.height, dp(10)),
                width=dp(1),
            )
        self.bind(pos=self._sync_border, size=self._sync_border, focus=self._sync_focus)

    def _sync_border(self, *_args):
        self._line.rounded_rectangle = (self.x, self.y, self.width, self.height, dp(10))

    def _sync_focus(self, _inst, focused):
        self._line_col.rgba = COL_ACCENT if focused else COL_BORDER


class ActionButton(Button):
    def __init__(self, fill_color=COL_ACCENT, text_color=COL_BG, **kwargs):
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_down", "")
        kwargs.setdefault("background_disabled_normal", "")
        kwargs.setdefault("background_color", (0, 0, 0, 0))
        kwargs.setdefault("color", text_color)
        kwargs.setdefault("bold", True)
        kwargs.setdefault("font_size", dp(13))
        super().__init__(**kwargs)
        self._fill = fill_color
        self._text_color = text_color
        with self.canvas.before:
            self._col = Color(*self._fill)
            self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(12)])
        self.bind(
            pos=self._sync,
            size=self._sync,
            state=self._sync_state,
            disabled=self._sync_state,
        )
        self._sync_state(self, None)

    def _sync(self, *_args):
        self._rect.pos = self.pos
        self._rect.size = self.size

    def _sync_state(self, *_args):
        if self.disabled:
            self._col.rgba = (0.18, 0.22, 0.30, 1)
            self.color = COL_MUTED
        elif self.state == "down":
            self._col.rgba = (
                min(1.0, self._fill[0] * 0.8),
                min(1.0, self._fill[1] * 0.8),
                min(1.0, self._fill[2] * 0.8),
                1,
            )
            self.color = self._text_color
        else:
            self._col.rgba = self._fill
            self.color = self._text_color


class LatestIDScanner:
    def __init__(self, api_url: str, start_id: int, step: int, interval: float, on_hit, on_log, on_err):
        self.api_url = api_url.strip()
        self.current_id = int(start_id)
        self.step = max(1, int(step))
        self.interval = max(0.2, float(interval))
        self.on_hit = on_hit
        self.on_log = on_log
        self.on_err = on_err
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self.stop()
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

    def _save_state(self, valid_id: int) -> None:
        try:
            STATE_FILE.write_text(
                json.dumps({"last_valid_id": valid_id, "updated_at": datetime.now().isoformat()}),
                encoding="utf-8",
            )
        except OSError:
            pass

    def _probe_id(self, session: requests.Session, candidate_id: int) -> tuple[bool, str]:
        resp = session.get(self.api_url, params={"uid": str(candidate_id)}, timeout=6.0)
        if resp.status_code == 404:
            return False, f"404 ({candidate_id})"
        if resp.status_code == 429:
            return False, f"429 rate limit ({candidate_id})"
        if resp.status_code != 200:
            return False, f"HTTP {resp.status_code} ({candidate_id})"
        try:
            data = resp.json()
        except ValueError:
            text = resp.text.strip()
            exists = bool(text) and text.lower() not in ("null", "false", "not found", "{}")
            return exists, text[:120]
        if isinstance(data, dict):
            if data.get("exists") is False or data.get("found") is False or data.get("error"):
                return False, str(data)[:120]
            if (
                data.get("exists") is True
                or data.get("found") is True
                or "id" in data
                or "uid" in data
                or "nickname" in data
            ):
                return True, str(data)[:160]
        return bool(data), str(data)[:160]

    def _run(self) -> None:
        session = requests.Session()
        session.headers.update({"User-Agent": "Meridian-IDScanner/1.3"})
        candidate = self.current_id
        current_step = self.step

        try:
            while not self._stop.is_set():
                started = time.monotonic()
                ts = datetime.now().strftime("%H:%M:%S")
                try:
                    exists, info = self._probe_id(session, candidate)
                    if exists:
                        self._save_state(candidate)
                        self.on_hit(ts, candidate, current_step, info)
                        candidate += current_step
                    else:
                        if current_step > 1:
                            candidate = max(1, candidate - current_step + 1)
                            current_step = 1
                            self.on_log(ts, f"промах -> шаг=1, откат к {candidate}")
                        else:
                            self.on_log(ts, f"пусто ID {candidate}: {info}")
                except requests.RequestException as exc:
                    self.on_err(ts, f"NET ERR ID {candidate}: {exc}")

                elapsed = time.monotonic() - started
                if self._stop.wait(max(0.05, self.interval - elapsed)):
                    break
        finally:
            session.close()


class MobileScannerMenu(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(
            orientation="vertical",
            padding=[dp(14), dp(14), dp(14), dp(14)],
            spacing=dp(10),
            **kwargs,
        )
        self.scanner: LatestIDScanner | None = None

        saved_id = ""
        if STATE_FILE.exists():
            try:
                raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and raw.get("last_valid_id") is not None:
                    saved_id = str(raw["last_valid_id"])
            except (OSError, ValueError):
                saved_id = ""

        # Шапка
        header = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(44), spacing=dp(8))
        title_box = BoxLayout(orientation="vertical")
        self.lbl_title = Label(
            text="SO2 ID SCANNER",
            font_size=dp(18),
            bold=True,
            color=COL_TEXT,
            halign="left",
            valign="middle",
        )
        self.lbl_subtitle = Label(
            text="MERIDIAN // MOBILE CONSOLE",
            font_size=dp(10),
            color=COL_MUTED,
            halign="left",
            valign="middle",
        )
        self.lbl_title.bind(size=lambda inst, sz: setattr(inst, "text_size", sz))
        self.lbl_subtitle.bind(size=lambda inst, sz: setattr(inst, "text_size", sz))
        title_box.add_widget(self.lbl_title)
        title_box.add_widget(self.lbl_subtitle)
        header.add_widget(title_box)

        self.badge = Label(
            text="IDLE",
            size_hint=(None, None),
            size=(dp(76), dp(30)),
            font_size=dp(11),
            bold=True,
            color=COL_MUTED,
            halign="center",
            valign="middle",
        )
        self.badge.bind(size=lambda inst, sz: setattr(inst, "text_size", sz))
        style_card(self.badge, bg_color=COL_INPUT, border_color=COL_BORDER, radius=8)
        header.add_widget(self.badge)
        self.add_widget(header)

        # Главная карточка с последним найденным ID
        hero_card = BoxLayout(
            orientation="vertical",
            padding=[dp(14), dp(10), dp(14), dp(10)],
            spacing=dp(2),
            size_hint_y=None,
            height=dp(90),
        )
        style_card(hero_card, bg_color=COL_CARD, border_color=COL_ACCENT, radius=14)
        self.lbl_hero_cap = Label(
            text="ПОСЛЕДНИЙ НАЙДЕННЫЙ ID",
            font_size=dp(11),
            bold=True,
            color=COL_ACCENT,
            halign="left",
            valign="middle",
            size_hint_y=None,
            height=dp(18),
        )
        self.lbl_latest = Label(
            text=saved_id if saved_id else "-",
            font_size=dp(26),
            bold=True,
            color=COL_TEXT,
            halign="left",
            valign="middle",
        )
        self.lbl_hero_cap.bind(size=lambda inst, sz: setattr(inst, "text_size", sz))
        self.lbl_latest.bind(size=lambda inst, sz: setattr(inst, "text_size", sz))
        hero_card.add_widget(self.lbl_hero_cap)
        hero_card.add_widget(self.lbl_latest)
        self.add_widget(hero_card)

        # Карточка параметров
        cfg_card = BoxLayout(
            orientation="vertical",
            padding=[dp(12), dp(10), dp(12), dp(10)],
            spacing=dp(8),
            size_hint_y=None,
            height=dp(142),
        )
        style_card(cfg_card, bg_color=COL_CARD, border_color=COL_BORDER, radius=14)

        self.api_input = StyledInput(
            text=DEFAULT_API_URL,
            hint_text="API URL (https://...)",
            size_hint_y=None,
            height=dp(42),
        )
        cfg_card.add_widget(self.api_input)

        grid = GridLayout(cols=3, spacing=dp(8), size_hint_y=None, height=dp(42))
        self.start_id_input = StyledInput(text=saved_id, hint_text="Старт ID")
        self.step_input = StyledInput(text="100", hint_text="Шаг")
        self.interval_input = StyledInput(text="1.5", hint_text="Пауза (с)")
        grid.add_widget(self.start_id_input)
        grid.add_widget(self.step_input)
        grid.add_widget(self.interval_input)
        cfg_card.add_widget(grid)

        self.lbl_hint = Label(
            text="Укажите API URL и стартовый ID перед запуском",
            font_size=dp(11),
            color=COL_MUTED,
            halign="left",
            valign="middle",
            size_hint_y=None,
            height=dp(18),
        )
        self.lbl_hint.bind(size=lambda inst, sz: setattr(inst, "text_size", sz))
        cfg_card.add_widget(self.lbl_hint)
        self.add_widget(cfg_card)

        # Кнопки управления
        btn_row = BoxLayout(orientation="horizontal", spacing=dp(8), size_hint_y=None, height=dp(46))
        self.btn_start = ActionButton(text="ЗАПУСК", fill_color=COL_SUCCESS, text_color=COL_BG)
        self.btn_stop = ActionButton(text="СТОП", fill_color=COL_DANGER, text_color=COL_TEXT, disabled=True)
        self.btn_clear = ActionButton(text="ОЧИСТИТЬ", fill_color=COL_CARD, text_color=COL_TEXT)
        style_card(self.btn_clear, bg_color=COL_CARD, border_color=COL_BORDER, radius=12)

        self.btn_start.bind(on_press=self.on_start)
        self.btn_stop.bind(on_press=self.on_stop)
        self.btn_clear.bind(on_press=self.on_clear)

        btn_row.add_widget(self.btn_start)
        btn_row.add_widget(self.btn_stop)
        btn_row.add_widget(self.btn_clear)
        self.add_widget(btn_row)

        # Лента логов
        log_card = BoxLayout(
            orientation="vertical",
            padding=[dp(10), dp(8), dp(10), dp(8)],
            spacing=dp(4),
            size_hint=(1, 1),
        )
        style_card(log_card, bg_color=COL_CARD, border_color=COL_BORDER, radius=14)
        self.lbl_log_hdr = Label(
            text="ЖУРНАЛ СКАНИРОВАНИЯ",
            font_size=dp(11),
            bold=True,
            color=COL_MUTED,
            halign="left",
            valign="middle",
            size_hint_y=None,
            height=dp(18),
        )
        self.lbl_log_hdr.bind(size=lambda inst, sz: setattr(inst, "text_size", sz))
        log_card.add_widget(self.lbl_log_hdr)

        self.lbl_log = Label(
            text="",
            font_size=dp(12),
            color=COL_TEXT,
            size_hint_y=None,
            halign="left",
            valign="top",
        )
        self.lbl_log.bind(texture_size=self._sync_log_height)

        scroll = ScrollView(size_hint=(1, 1), do_scroll_x=False)
        scroll.bind(width=self._sync_scroll_width)
        scroll.add_widget(self.lbl_log)
        log_card.add_widget(scroll)
        self.add_widget(log_card)

    def _sync_scroll_width(self, scroll, width):
        self.lbl_log.text_size = (max(dp(120), width - dp(8)), None)

    def _sync_log_height(self, _inst, value):
        self.lbl_log.height = max(dp(60), value[1] + dp(12))

    def _log(self, line: str) -> None:
        lines = (self.lbl_log.text + "\n" + line).splitlines()[-150:] if self.lbl_log.text else [line]
        self.lbl_log.text = "\n".join(lines)

    def _set_badge(self, text: str, color):
        self.badge.text = text
        self.badge.color = color
        if hasattr(self.badge, "_card_bd_col"):
            self.badge._card_bd_col.rgba = color

    def on_start(self, _btn) -> None:
        url = self.api_input.text.strip()
        if not (url.startswith("http://") or url.startswith("https://")):
            self.lbl_hint.text = "Ошибка: укажите корректный HTTP(S) API URL"
            self.lbl_hint.color = COL_DANGER
            return
        try:
            start_id = int(self.start_id_input.text.strip())
            step = int(self.step_input.text.strip())
            interval = float(self.interval_input.text.strip())
        except ValueError:
            self.lbl_hint.text = "Ошибка: старт ID, шаг и пауза - только числа"
            self.lbl_hint.color = COL_DANGER
            return

        self.lbl_hint.color = COL_MUTED
        self.lbl_hint.text = f"Поиск вверх от {start_id} (шаг {step}, интервал {interval}с)"
        self.btn_start.disabled = True
        self.btn_stop.disabled = False
        self._set_badge("LIVE", COL_SUCCESS)
        self._log(f"[{datetime.now().strftime('%H:%M:%S')}] старт: ID={start_id}, шаг={step}")

        self.scanner = LatestIDScanner(
            api_url=url,
            start_id=start_id,
            step=step,
            interval=interval,
            on_hit=lambda ts, cid, st, info: Clock.schedule_once(
                lambda dt: self._on_hit(ts, cid, st, info), 0
            ),
            on_log=lambda ts, msg: Clock.schedule_once(
                lambda dt: self._log(f"[{ts}] {msg}"), 0
            ),
            on_err=lambda ts, err: Clock.schedule_once(
                lambda dt: self._log(f"[{ts}] {err}"), 0
            ),
        )
        self.scanner.start()

    def on_stop(self, _btn) -> None:
        if self.scanner:
            self.scanner.stop()
            self.scanner = None
        self.btn_start.disabled = False
        self.btn_stop.disabled = True
        self._set_badge("STOP", COL_DANGER)
        self.lbl_hint.text = "Сканирование остановлено"
        self._log(f"[{datetime.now().strftime('%H:%M:%S')}] стоп")

    def on_clear(self, _btn) -> None:
        self.lbl_log.text = ""

    def _on_hit(self, ts: str, cid: int, step: int, info: str) -> None:
        self.lbl_latest.text = str(cid)
        self.start_id_input.text = str(cid)
        self._log(f"[{ts}] HIT ID={cid} (шаг={step}) -> {info}")


class MeridianMobileApp(App):
    def build(self):
        self.title = "SO2 ID Scanner"
        Window.clearcolor = COL_BG
        return MobileScannerMenu()

    def on_stop(self):
        if hasattr(self.root, "scanner") and self.root.scanner:
            self.root.scanner.stop()


if __name__ == "__main__":
    MeridianMobileApp().run()
