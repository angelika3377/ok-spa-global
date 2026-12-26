import time

from ok import Logger
from src.diagnostic_log import record_diagnostic
from src.task_diagnostics import describe_box, record_poll
from src.tasks.GameTriggerTask import GameTriggerTask
from src.task_icons import task_icon
from src.tasks.foreground import ForegroundGuard

logger = Logger.get_logger(__name__)

# 由 ok_templates/coco_annotations.json 标注、generate_templates 导出的模板名。
LOGIN_TEMPLATE = "login_title"
# 登录截图里底部「CLICK TO START」提示的中心（1920x1080 的 957,761），相对整幅画面。
LOGIN_CLICK_POINT = (0.5, 0.705)


class AutoLoginTask(ForegroundGuard, GameTriggerTask):
    """Trigger task: click the screen when the game login screen appears."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.icon = task_icon("login")
        self.name = "Auto Login"
        self.description = (
            "Click the screen automatically when the game login screen is detected after launch."
        )
        # 登录界面是静态画面，1 秒轮询一次即可；不占用 OCR，只做一次模板匹配。
        # 点击冷却默认同样为 1 秒：如果登录画面短暂停留，下一次轮询即可补点。
        self.trigger_interval = 1.0
        self._last_click_at = 0.0
        self._luna_until = 0
        self._luna_seen = False
        self._missing_template_warned = False
        self.default_config.update({
            "_enabled": True,
            "Luna Grace after login": True,
            "_cooldown_default_v2": False,
            "Match Threshold": 0.8,
            "Click Cooldown (s)": 1,
        })
        self.config_description.update({
            "Match Threshold": "Minimum template-matching confidence (0-1) required to accept the login screen.",
            "Click Cooldown (s)": "Minimum seconds between two automatic login clicks.",
        })

    def on_create(self):
        super().on_create()
        # 旧版本会把默认的 10 秒写进已有配置；只迁移一次，之后用户仍可手动改回任意合法值。
        if not self.config.get("_cooldown_default_v2"):
            if self.config.get("Click Cooldown (s)") == 10:
                self.config["Click Cooldown (s)"] = 1
            self.config["_cooldown_default_v2"] = True

    def validate_config(self, key, value):
        if key == "Match Threshold":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return "Match Threshold must be a number between 0 and 1."
            if not 0 <= value <= 1:
                return "Match Threshold must be between 0 and 1."
            return None
        if key == "Click Cooldown (s)":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return "Click Cooldown must be a number between 0 and 60 seconds."
            if not 0 <= value <= 60:
                return "Click Cooldown must be between 0 and 60 seconds."
            return None
        return None

    def run(self):
        # 点击后登录界面可能还要停留片刻，冷却期内不重复点击。
        cooldown = float(self.config.get("Click Cooldown (s)", 1))
        now = time.monotonic()
        if now - self._last_click_at < cooldown:
            record_poll(
                self, "cooldown",
                remaining=round(cooldown - (now - self._last_click_at), 3),
            )
            return False
        # 只在前台输入：后台游戏等待用户呼出窗口，避免抢焦点或误点。
        if not self._is_foreground():
            record_poll(self, "not_foreground")
            return False

        threshold = float(self.config.get("Match Threshold", 0.8))
        try:
            box = self.find_one(LOGIN_TEMPLATE, threshold=threshold)
        except (KeyError, ValueError) as exc:
            # 模板重新导出或安装包缺少资源时只提示一次；后续帧继续重试，
            # 新模板落盘后 FeatureSet 会按源目录签名自动重新加载。
            if not self._missing_template_warned:
                logger.warning(
                    f"Auto login is waiting for template '{LOGIN_TEMPLATE}': {exc}"
                )
                self._missing_template_warned = True
            record_poll(self, "template_missing", interval=1.0, template=LOGIN_TEMPLATE)
            return False
        self._missing_template_warned = False
        if not box:
            if now < getattr(self, "_luna_until", 0) and self.config.get("Luna Grace after login", True):
                from src.global_activities import monthly_claim
                frame = self.frame
                if frame is not None:
                    rows = self.ocr(frame=frame, threshold=.8, log=False, screenshot=False) or ()
                    point = monthly_claim([(b.name, (b.x+b.width/2)/frame.shape[1],
                                            (b.y+b.height/2)/frame.shape[0]) for b in rows])
                    if (point and self._luna_seen and self._is_foreground()
                            and all(abs(a-b) < .02 for a, b in zip(point, self._luna_seen))):
                        self._luna_until = 0
                        self.click_relative(*point, after_sleep=.2)
                        return True
                    self._luna_seen = point
            record_poll(self, "no_match", interval=1.0, threshold=threshold)
            return False

        record_diagnostic(self, "match", box=describe_box(box))
        logger.info(f"Login screen detected: {box} conf={box.confidence:.2f}")
        if not self._is_foreground():  # 匹配期间切到其他窗口则丢弃结果。
            record_poll(self, "focus_lost_after_match", box=describe_box(box))
            return False  # 不计入冷却。
        # 用户提供的登录界面截图：点一下底部的「CLICK TO START」即可进入游戏。
        self.click_relative(*LOGIN_CLICK_POINT, after_sleep=0.1)
        clicked_at = time.monotonic()
        self._last_click_at = clicked_at
        self._luna_until = clicked_at + 180
        self._luna_seen = False
        record_diagnostic(
            self, "login_clicked",
            box=describe_box(box),
            click_point=LOGIN_CLICK_POINT,
            after_sleep=0.1,
        )
        self.info_set("Last Match", f"{box.confidence:.2f}")
        self.log_info(
            f"Login screen detected (confidence {box.confidence:.2f}); clicked the screen to enter the game.",
            notify=True,
        )
        return True
