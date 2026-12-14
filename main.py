# узел: meridian/py_overlay_esp_aim/main.py
# deps: kivy==2.3.0, pyjnius==1.6.1

import threading
import time
from dataclasses import dataclass, field
from jnius import PythonJavaClass, autoclass, java_method
from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label

PythonActivity = autoclass("org.kivy.android.PythonActivity")
Intent = autoclass("android.content.Intent")
Uri = autoclass("android.net.Uri")
Settings = autoclass("android.provider.Settings")
BuildVERSION = autoclass("android.os.Build$VERSION")
LayoutParams = autoclass("android.view.WindowManager$LayoutParams")
PixelFormat = autoclass("android.graphics.PixelFormat")
Gravity = autoclass("android.view.Gravity")
Color = autoclass("android.graphics.Color")
LinearLayout = autoclass("android.widget.LinearLayout")
ScrollView = autoclass("android.widget.ScrollView")
Switch = autoclass("android.widget.Switch")
TextView = autoclass("android.widget.TextView")
AndroidButton = autoclass("android.widget.Button")
View = autoclass("android.view.View")


@dataclass
class ModuleConfig:
    esp_enabled: bool = False
    esp_boxes: bool = True
    esp_snaplines: bool = False
    esp_refresh_ms: int = 30

    aim_enabled: bool = False
    aim_fov: int = 120
    aim_smooth: float = 0.35
    aim_bone: str = "HEAD"
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)


class RuntimeEngine:
    def __init__(self, cfg: ModuleConfig) -> None:
        self.cfg = cfg
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self) -> None:
        if not self._thread.is_alive():
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            with self.cfg.lock:
                esp_on = self.cfg.esp_enabled
                aim_on = self.cfg.aim_enabled
                delay_s = max(0.005, self.cfg.esp_refresh_ms / 1000.0)
                fov = self.cfg.aim_fov
                smooth = self.cfg.aim_smooth
                bone = self.cfg.aim_bone

            if esp_on:
                self._step_esp(boxes=self.cfg.esp_boxes, snaplines=self.cfg.esp_snaplines)

            if aim_on:
                self._step_aim(fov=fov, smooth=smooth, bone=bone)

            time.sleep(delay_s if (esp_on or aim_on) else 0.1)

    def _step_esp(self, boxes: bool, snaplines: bool) -> None:
        _ = (boxes, snaplines)

    def _step_aim(self, fov: int, smooth: float, bone: str) -> None:
        _ = (fov, smooth, bone)


class ClickProxy(PythonJavaClass):
    __javainterfaces__ = ["android.view.View$OnClickListener"]
    __javacontext__ = "app"

    def __init__(self, callback) -> None:
        super().__init__()
        self.callback = callback

    @java_method("(Landroid/view/View;)V")
    def onClick(self, view) -> None:
        self.callback()


class CheckedProxy(PythonJavaClass):
    __javainterfaces__ = ["android.widget.CompoundButton$OnCheckedChangeListener"]
    __javacontext__ = "app"

    def __init__(self, callback) -> None:
        super().__init__()
        self.callback = callback

    @java_method("(Landroid/widget/CompoundButton;Z)V")
    def onCheckedChanged(self, button_view, is_checked: bool) -> None:
        self.callback(is_checked)


class FloatingOverlayMenu:
    def __init__(self, activity, cfg: ModuleConfig, engine: RuntimeEngine) -> None:
        self.activity = activity
        self.cfg = cfg
        self.engine = engine
        self.wm = activity.getSystemService(activity.WINDOW_SERVICE)
        self.is_open = False
        self.root = None
        self.panel_scroll = None

        self.fov_label = None
        self.smooth_label = None
        self.bone_btn = None
        self.rate_label = None

    def show(self) -> None:
        if self.root is not None:
            return

        layout_type = (
            LayoutParams.TYPE_APPLICATION_OVERLAY
            if BuildVERSION.SDK_INT >= 26
            else LayoutParams.TYPE_PHONE
        )

        params = LayoutParams(
            LayoutParams.WRAP_CONTENT,
            LayoutParams.WRAP_CONTENT,
            layout_type,
            LayoutParams.FLAG_NOT_FOCUSABLE,
            PixelFormat.TRANSLUCENT,
        )
        params.gravity = Gravity.TOP | Gravity.START
        params.x = 30
        params.y = 140

        self.root = LinearLayout(self.activity)
        self.root.setOrientation(LinearLayout.VERTICAL)
        self.root.setBackgroundColor(Color.argb(225, 14, 18, 24))
        self.root.setPadding(14, 14, 14, 14)

        toggle_btn = AndroidButton(self.activity)
        toggle_btn.setText("MORN [OPEN]")
        toggle_btn.setTextColor(Color.CYAN)
        toggle_btn.setBackgroundColor(Color.argb(255, 26, 34, 46))
        toggle_btn.setOnClickListener(ClickProxy(lambda: self.toggle_menu(toggle_btn)))
        self.root.addView(toggle_btn)

        self.panel_scroll = ScrollView(self.activity)
        self.panel_scroll.setVisibility(View.GONE)

        panel = LinearLayout(self.activity)
        panel.setOrientation(LinearLayout.VERTICAL)
        panel.setPadding(6, 12, 6, 6)

        esp_header = TextView(self.activity)
        esp_header.setText("=== ESP ===")
        esp_header.setTextColor(Color.YELLOW)
        panel.addView(esp_header)

        esp_switch = Switch(self.activity)
        esp_switch.setText("ESP Enabled")
        esp_switch.setTextColor(Color.WHITE)
        esp_switch.setChecked(self.cfg.esp_enabled)
        esp_switch.setOnCheckedChangeListener(CheckedProxy(self._set_esp))
        panel.addView(esp_switch)

        boxes_switch = Switch(self.activity)
        boxes_switch.setText("ESP Boxes")
        boxes_switch.setTextColor(Color.WHITE)
        boxes_switch.setChecked(self.cfg.esp_boxes)
        boxes_switch.setOnCheckedChangeListener(CheckedProxy(self._set_esp_boxes))
        panel.addView(boxes_switch)

        lines_switch = Switch(self.activity)
        lines_switch.setText("ESP Snaplines")
        lines_switch.setTextColor(Color.WHITE)
        lines_switch.setChecked(self.cfg.esp_snaplines)
        lines_switch.setOnCheckedChangeListener(CheckedProxy(self._set_esp_lines))
        panel.addView(lines_switch)

        self.rate_label = TextView(self.activity)
        self.rate_label.setTextColor(Color.LTGRAY)
        panel.addView(self.rate_label)
        panel.addView(
            self._make_step_row("-10ms", lambda: self._adj_rate(-10), "+10ms", lambda: self._adj_rate(10))
        )
        self._refresh_rate_label()

        aim_header = TextView(self.activity)
        aim_header.setText("=== AIMBOT ===")
        aim_header.setTextColor(Color.YELLOW)
        aim_header.setPadding(0, 14, 0, 0)
        panel.addView(aim_header)

        aim_switch = Switch(self.activity)
        aim_switch.setText("Aimbot Enabled")
        aim_switch.setTextColor(Color.WHITE)
        aim_switch.setChecked(self.cfg.aim_enabled)
        aim_switch.setOnCheckedChangeListener(CheckedProxy(self._set_aim))
        panel.addView(aim_switch)

        self.fov_label = TextView(self.activity)
        self.fov_label.setTextColor(Color.LTGRAY)
        panel.addView(self.fov_label)
        panel.addView(
            self._make_step_row("FOV -20", lambda: self._adj_fov(-20), "FOV +20", lambda: self._adj_fov(20))
        )
        self._refresh_fov_label()

        self.smooth_label = TextView(self.activity)
        self.smooth_label.setTextColor(Color.LTGRAY)
        panel.addView(self.smooth_label)
        panel.addView(
            self._make_step_row("Smth -0.05", lambda: self._adj_smooth(-0.05), "Smth +0.05", lambda: self._adj_smooth(0.05))
        )
        self._refresh_smooth_label()

        self.bone_btn = AndroidButton(self.activity)
        self.bone_btn.setTextColor(Color.WHITE)
        self.bone_btn.setOnClickListener(ClickProxy(self._cycle_bone))
        panel.addView(self.bone_btn)
        self._refresh_bone_label()

        unload_btn = AndroidButton(self.activity)
        unload_btn.setText("UNLOAD")
        unload_btn.setTextColor(Color.RED)
        unload_btn.setOnClickListener(ClickProxy(self.hide))
        panel.addView(unload_btn)

        self.panel_scroll.addView(panel)
        self.root.addView(self.panel_scroll)
        self.wm.addView(self.root, params)
        self.engine.start()

    def _make_step_row(self, left_txt: str, left_fn, right_txt: str, right_fn) -> LinearLayout:
        row = LinearLayout(self.activity)
        row.setOrientation(LinearLayout.HORIZONTAL)

        b_left = AndroidButton(self.activity)
        b_left.setText(left_txt)
        b_left.setOnClickListener(ClickProxy(left_fn))

        b_right = AndroidButton(self.activity)
        b_right.setText(right_txt)
        b_right.setOnClickListener(ClickProxy(right_fn))

        row.addView(b_left)
        row.addView(b_right)
        return row

    def toggle_menu(self, toggle_btn) -> None:
        if self.panel_scroll is None:
            return
        self.is_open = not self.is_open
        if self.is_open:
            self.panel_scroll.setVisibility(View.VISIBLE)
            toggle_btn.setText("MORN [CLOSE]")
        else:
            self.panel_scroll.setVisibility(View.GONE)
            toggle_btn.setText("MORN [OPEN]")

    def _set_esp(self, val: bool) -> None:
        with self.cfg.lock:
            self.cfg.esp_enabled = val

    def _set_esp_boxes(self, val: bool) -> None:
        with self.cfg.lock:
            self.cfg.esp_boxes = val

    def _set_esp_lines(self, val: bool) -> None:
        with self.cfg.lock:
            self.cfg.esp_snaplines = val

    def _adj_rate(self, delta: int) -> None:
        with self.cfg.lock:
            self.cfg.esp_refresh_ms = max(10, min(250, self.cfg.esp_refresh_ms + delta))
        self._refresh_rate_label()

    def _refresh_rate_label(self) -> None:
        if self.rate_label is not None:
            self.rate_label.setText(f"Poll interval: {self.cfg.esp_refresh_ms} ms")

    def _set_aim(self, val: bool) -> None:
        with self.cfg.lock:
            self.cfg.aim_enabled = val

    def _adj_fov(self, delta: int) -> None:
        with self.cfg.lock:
            self.cfg.aim_fov = max(20, min(600, self.cfg.aim_fov + delta))
        self._refresh_fov_label()

    def _refresh_fov_label(self) -> None:
        if self.fov_label is not None:
            self.fov_label.setText(f"Aim FOV: {self.cfg.aim_fov} px")

    def _adj_smooth(self, delta: float) -> None:
        with self.cfg.lock:
            val = round(self.cfg.aim_smooth + delta, 2)
            self.cfg.aim_smooth = max(0.05, min(1.0, val))
        self._refresh_smooth_label()

    def _refresh_smooth_label(self) -> None:
        if self.smooth_label is not None:
            self.smooth_label.setText(f"Aim Smooth: {self.cfg.aim_smooth:.2f}")

    def _cycle_bone(self) -> None:
        order = ["HEAD", "CHEST", "BODY"]
        with self.cfg.lock:
            idx = (order.index(self.cfg.aim_bone) + 1) % len(order) if self.cfg.aim_bone in order else 0
            self.cfg.aim_bone = order[idx]
        self._refresh_bone_label()

    def _refresh_bone_label(self) -> None:
        if self.bone_btn is not None:
            self.bone_btn.setText(f"Target: {self.cfg.aim_bone}")

    def hide(self) -> None:
        self.engine.stop()
        if self.root is not None:
            try:
                self.wm.removeView(self.root)
            except Exception:
                pass
            self.root = None
            self.panel_scroll = None
            self.is_open = False


class MeridianStandoffApp(App):
    TARGET_PACKAGE = "com.axlebolt.standoff2"

    def build(self):
        self.cfg = ModuleConfig()
        self.engine = RuntimeEngine(self.cfg)
        self.overlay = None
        self._waiting_overlay_perm = False

        root = BoxLayout(orientation="vertical", padding=40, spacing=20)
        self.status_lbl = Label(text="OVERLAY: CHECKING...", size_hint_y=None, height=60)
        self.perm_btn = Button(text="OPEN OVERLAY SETTINGS", size_hint_y=None, height=90)
        self.perm_btn.bind(on_release=self.open_overlay_settings)

        load_btn = Button(text="LOAD", font_size="22sp", size_hint_y=None, height=120)
        load_btn.bind(on_release=self.on_load)

        root.add_widget(self.status_lbl)
        root.add_widget(self.perm_btn)
        root.add_widget(load_btn)
        self._update_permission_status()
        return root

    def _has_overlay_permission(self, activity) -> bool:
        if BuildVERSION.SDK_INT >= 23:
            return bool(Settings.canDrawOverlays(activity))
        return True

    def _update_permission_status(self) -> None:
        activity = PythonActivity.mActivity
        if self._has_overlay_permission(activity):
            self.status_lbl.text = "OVERLAY: GRANTED | READY"
        else:
            self.status_lbl.text = "OVERLAY: REQUIRED (ENABLE IN SETTINGS)"

    def open_overlay_settings(self, *_) -> None:
        activity = PythonActivity.mActivity
        if BuildVERSION.SDK_INT >= 23:
            self._waiting_overlay_perm = True
            uri = Uri.parse(f"package:{activity.getPackageName()}")
            intent = Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, uri)
            activity.startActivity(intent)

    def on_resume(self) -> None:
        self._update_permission_status()
        activity = PythonActivity.mActivity
        if self._waiting_overlay_perm and self._has_overlay_permission(activity):
            self._waiting_overlay_perm = False
            self.status_lbl.text = "OVERLAY GRANTED -> TAP LOAD"

    def on_load(self, *_) -> None:
        activity = PythonActivity.mActivity
        if not self._has_overlay_permission(activity):
            self.open_overlay_settings()
            return

        if self.overlay is None:
            self.overlay = FloatingOverlayMenu(activity, self.cfg, self.engine)
        self.overlay.show()

        launch_intent = activity.getPackageManager().getLaunchIntentForPackage(self.TARGET_PACKAGE)
        if launch_intent is not None:
            launch_intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            activity.startActivity(launch_intent)
        else:
            self.status_lbl.text = f"PACKAGE NOT FOUND: {self.TARGET_PACKAGE}"

    def on_stop(self) -> None:
        if self.overlay is not None:
            self.overlay.hide()


if __name__ == "__main__":
    MeridianStandoffApp().run()
