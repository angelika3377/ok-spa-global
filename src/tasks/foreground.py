from src.task_control import task_is_disabled


class ForegroundGuard:
    def _uses_background_input(self):
        from src.input_guard import is_background_interaction
        return is_background_interaction(getattr(getattr(self, "executor", None), "interaction", None))

    def _is_foreground(self):  # 输入门槛：前台输入需要前台窗口；PostMessage 直接发给目标窗口。
        try:  # 切换设备或关闭窗口时属性读取也可能失败。
            window = self.hwnd  # 每次重新读取当前绑定。
            if self._uses_background_input():
                # 窗口消息投递到指定句柄，不要求它当前位于 OS 前台。
                return bool(window and not self.executor.paused)
            return bool(window and window.is_foreground() and not self.executor.paused)  # 暂停也拦截输入。
        except Exception:  # 窗口检查失败时跳过本帧。
            return False

    def _user_controls_probe(self):  # 只读探测用户是否正按着修饰键/鼠标键（仅实际前台游戏使用）。
        try:
            window = self.hwnd
            if not isinstance(getattr(window, "hwnd", None), int) or window.hwnd <= 0:
                return ()  # 没有真实窗口句柄（例如单元测试里的模拟对象）。
            if self._uses_background_input() and not window.is_foreground():
                # 用户在其他窗口按键/点击不会影响发给后台游戏的窗口消息。
                return ()
            from src.input_guard import held_user_controls
            return held_user_controls()
        except Exception:
            return ("unknown",)  # 探测失败时按“用户正占用输入”处理，拒绝注入。

    def _input_guard(self):  # 懒创建，所有前台任务共用同一判断。
        guard = getattr(self, "_input_guard_obj", None)
        if guard is None:
            from src.input_guard import InputGuard
            guard = InputGuard(
                stopped=lambda: bool(self.exit_is_set()) or task_is_disabled(self),
                foreground=self._is_foreground,
                user_controls=self._user_controls_probe,
            )
            self._input_guard_obj = guard
        return guard

    def _input_guard_check(self, *, owned_controls=()):
        return self._input_guard().check(owned_controls=owned_controls)
