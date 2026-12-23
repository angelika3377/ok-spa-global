"""Child login evidence only. The shared launcher owns waiting and input."""
import time

import numpy as np
from ok import Box, Logger

from src import launch_login as login
from src.daily_rewards_reader import RewardsReader, gray, normalize_frame
from src.ui_text import tr

logger = Logger.get_logger(__name__)

LOGIN_TIMEOUT = 120
_CHANGED = '子会话已取消、窗口已关闭、失焦或连接已切换'


class _Ocr:
    """Text for the English HUD and menu. No task runs yet, so ask the engine directly."""

    def __init__(self, executor):
        self.executor = executor

    def ocr(self, frame, threshold=0):
        try:
            rows = [(np.asarray(points), text, score)
                    for points, (text, score) in self.executor.ocr_lib().ocr(frame)[0] or ()]
        except Exception as error:  # No text only means that this frame proves nothing.
            logger.debug(f"child login: OCR failed: {error}")
            return []
        return [Box(*points.min(axis=0), *np.ptp(points, axis=0), confidence=score, name=text)
                for points, text, score in rows if score >= threshold]


class ChildLoginEvidence:
    """Accept two distinct observations of one scene, never a repeated RPC image."""

    def __init__(self, fresh, ocr=None):
        self.fresh = fresh
        self.reader = RewardsReader(ocr)
        self.previous = self.last_frame = None

    def observe(self, frame, title):
        image = normalize_frame(frame)
        if image is None:
            self.previous = None
            return login.WAIT
        if self.last_frame is not None and np.array_equal(self.last_frame, image):
            return login.WAIT
        self.last_frame = image.copy()
        if title:
            self.fresh = True
            self.previous = None
            return login.CLICK
        pixels = gray(image)
        scene = 'world' if self.reader.world(pixels) else 'menu' if self.reader.is_menu(pixels) else None
        if not self.fresh and not scene and np.ptp(pixels) > 12:
            # Resume an existing match. Never allow this after observing login.
            scene = 'existing'
        if scene and scene == self.previous:
            return login.READY
        self.previous = scene
        return login.WAIT


def confirm_login(executor, *, active, fresh, timeout=LOGIN_TIMEOUT,
                  clock=time.monotonic, sleep=time.sleep):
    evidence = ChildLoginEvidence(fresh, _Ocr(executor))
    result = login.handle_launch_login(
        executor, appear_timeout=timeout, monotonic=clock, sleep=sleep,
        observe=evidence.observe, active=active,
    )
    if result == login.READY:
        return None
    if result == login.LOGIN_CANCELLED:
        return tr(_CHANGED, 'The child session was cancelled, closed, lost focus or changed connection.')
    if result == login.LOGIN_INPUT_FAILED:
        return tr('子会话登录输入不可用，请检查连接',
                  'Could not click in the child session at login. Check the connection.')
    if evidence.last_frame is None:
        return tr('子会话没有有效画面，请检查抓屏连接',
                  'The child session shows no usable picture. Check the capture connection.')
    return tr('子会话登录超时，未确认大世界或菜单，请检查游戏加载状态',
              'Login in the child session timed out: neither the world nor the menu was confirmed. '
              'Check whether the game is still loading.')
