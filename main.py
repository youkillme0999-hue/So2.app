"""Meridian SO2 player ID monitor."""
import os
import re
import threading
import time
from datetime import datetime

import requests
from kivy.app import App
from kivy.clock import Clock
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput

DEFAULT_API_URL = os.environ.get("SO2_CHECKER_API_URL", "https://example.invalid/api/v1/so2/player")
DEFAULT_INTERVAL = 3.0
UID_REGEX = re.compile(r"^[A-Za-z0-9_-]{4,24}$")


class IDCheckerWorker:
    def __init__(self, api_url, interval, on_update, on_error):
        self.api_url = api_url.strip()
        self.interval = max(0.5, float(interval))
        self.on_update = on_update
        self.on_error = on_error
        self._stop_event = threading.Event()
        self._thread = None
        self._target_id = ""

    def start(self, target_id):
        self.stop()
        self._stop_event.clear()
        self._target_id = target_id.strip()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        thread = self._thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            # Do not block the UI while an in-flight request finishes (6 s timeout).
            thread.join(timeout=0.1)
        self._thread = None

    def _run(self):
        session = requests.Session()
        session.headers.update({"User-Agent": "Meridian-IDChecker/1.0"})
        try:
            while not self._stop_event.is_set():
                started = time.monotonic()
                timestamp = datetime.now().strftime("%H:%M:%S")
                try:
                    response = session.get(self.api_url, params={"uid": self._target_id}, timeout=6.0)
                    latency_ms = int((time.monotonic() - started) * 1000)
                    if response.status_code == 200:
                        try:
                            payload = response.json()
                        except ValueError:
                            payload = {"raw": response.text[:200]}
                        self.on_update(timestamp, self._target_id, latency_ms, payload)
                    else:
                        self.on_error(timestamp, f"HTTP {response.status_code} ({latency_ms} ms): {response.text[:120]}")
                except requests.RequestException as exc:
                    latency_ms = int((time.monotonic() - started) * 1000)
                    self.on_error(timestamp, f"NET ERR ({latency_ms} ms): {exc}")
                wait_time = max(0.05, self.interval - (time.monotonic() - started))
                if self._stop_event.wait(wait_time):
                    break
        finally:
            session.close()


class CheckerLayout(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", padding=12, spacing=8, **kwargs)
        self.worker = None
        self.add_widget(Label(text="SO2 REAL-TIME ID CHECKER", size_hint_y=None, height=36))
        self.api_input = TextInput(text=DEFAULT_API_URL, hint_text="https://your-server/endpoint", multiline=False, size_hint_y=None, height=44)
        self.add_widget(self.api_input)
        row_id = BoxLayout(size_hint_y=None, height=44, spacing=8)
        self.uid_input = TextInput(text="", hint_text="Введите Player ID / UID", multiline=False)
        self.interval_input = TextInput(text=str(DEFAULT_INTERVAL), hint_text="Интервал (сек)", multiline=False, size_hint_x=0.35, input_filter="float")
        row_id.add_widget(self.uid_input)
        row_id.add_widget(self.interval_input)
        self.add_widget(row_id)
        row_btn = BoxLayout(size_hint_y=None, height=46, spacing=8)
        self.start_btn = Button(text="СТАРТ")
        self.stop_btn = Button(text="СТОП", disabled=True)
        self.clear_btn = Button(text="ОЧИСТИТЬ")
        self.start_btn.bind(on_press=self.on_start)
        self.stop_btn.bind(on_press=self.on_stop)
        self.clear_btn.bind(on_press=self.on_clear)
        row_btn.add_widget(self.start_btn)
        row_btn.add_widget(self.stop_btn)
        row_btn.add_widget(self.clear_btn)
        self.add_widget(row_btn)
        self.status_label = Label(text="СТАТУС: ОЖИДАНИЕ", size_hint_y=None, height=32)
        self.add_widget(self.status_label)
        self.log_label = Label(text="", size_hint_y=None, halign="left", valign="top", text_size=(680, None))
        self.log_label.bind(texture_size=self._update_log_height)
        self.bind(width=self._update_wrap_width)
        scroll = ScrollView(size_hint=(1, 1))
        scroll.add_widget(self.log_label)
        self.add_widget(scroll)

    def _update_wrap_width(self, _instance, width):
        self.log_label.text_size = (max(200, width - 32), None)

    def _update_log_height(self, _instance, value):
        self.log_label.height = max(200, value[1] + 20)

    def _append_log(self, line):
        lines = self.log_label.text.splitlines() if self.log_label.text else []
        self.log_label.text = "\n".join((lines + [line])[-120:])

    def on_start(self, _instance):
        uid = self.uid_input.text.strip()
        api_url = self.api_input.text.strip()
        if not UID_REGEX.fullmatch(uid):
            self.status_label.text = "ОШИБКА: некорректный формат ID"
            return
        if not api_url.lower().startswith("https://"):
            self.status_label.text = "ОШИБКА: используйте HTTPS URL"
            return
        try:
            interval = float(self.interval_input.text.strip())
            if interval <= 0:
                raise ValueError
        except ValueError:
            self.status_label.text = "ОШИБКА: интервал должен быть больше нуля"
            return
        self.start_btn.disabled = True
        self.stop_btn.disabled = False
        self.status_label.text = f"МОНИТОРИНГ: {uid} (каждые {max(0.5, interval)}s)"
        self._append_log(f"[{datetime.now().strftime('%H:%M:%S')}] START uid={uid} -> {api_url}")
        self.worker = IDCheckerWorker(
            api_url, interval,
            on_update=lambda ts, target, ms, data: Clock.schedule_once(lambda _dt: self._handle_update(ts, target, ms, data), 0),
            on_error=lambda ts, error: Clock.schedule_once(lambda _dt: self._handle_error(ts, error), 0),
        )
        self.worker.start(uid)

    def on_stop(self, _instance=None):
        if self.worker:
            self.worker.stop()
            self.worker = None
        self.start_btn.disabled = False
        self.stop_btn.disabled = True
        self.status_label.text = "СТАТУС: ОСТАНОВЛЕНО"
        self._append_log(f"[{datetime.now().strftime('%H:%M:%S')}] STOP")

    def on_clear(self, _instance):
        self.log_label.text = ""

    def _handle_update(self, timestamp, uid, latency_ms, data):
        if self.worker is None:
            return
        self.status_label.text = f"АКТИВНО: {uid} | {latency_ms} ms"
        self._append_log(f"[{timestamp}] {uid} ({latency_ms}ms): {data}")

    def _handle_error(self, timestamp, error):
        if self.worker is None:
            return
        self.status_label.text = f"СБОЙ ОПРОСА: {error[:45]}"
        self._append_log(f"[{timestamp}] ERR -> {error}")


class MeridianSO2CheckerApp(App):
    def build(self):
        self.title = "SO2 ID Checker"
        return CheckerLayout()

    def on_stop(self):
        if self.root and self.root.worker:
            self.root.worker.stop()


if __name__ == "__main__":
    MeridianSO2CheckerApp().run()
