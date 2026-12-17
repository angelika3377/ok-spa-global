class ForegroundGuard:
    def _is_foreground(self):  # 前台输入必须能确认目标窗口。
        try:  # 切换设备或关闭窗口时属性读取也可能失败。
            window = self.hwnd  # 每次重新读取当前绑定。
            return bool(window and window.is_foreground() and not self.executor.paused)  # 暂停也拦截输入。
        except Exception:  # 窗口检查失败时跳过本帧。
            return False

    def _user_controls_probe(self):  # 只读探测用户是否正按着修饰键/鼠标键。
        try:
            window = self.hwnd
            if not isinstance(getattr(window, "hwnd", None), int) or window.hwnd <= 0:
                return ()  # 没有真实窗口句柄（例如单元测试里的模拟对象）。
            from src.input_guard import held_user_controls
            return held_user_controls()
        except Exception:
            return ("unknown",)  # 探测失败时按“用户正占用输入”处理，拒绝注入。

    def _input_guard(self):  # 懒创建，所有前台任务共用同一判断。
        guard = getattr(self, "_input_guard_obj", None)
        if guard is None:
            from src.input_guard import InputGuard
            guard = InputGuard(
                stopped=lambda: bool(self.exit_is_set()),
                foreground=self._is_foreground,
                user_controls=self._user_controls_probe,
            )
            self._input_guard_obj = guard
        return guard

    def _input_guard_check(self):
        return self._input_guard().check()
