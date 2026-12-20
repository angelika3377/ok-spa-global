"""Automatic diagnostics shared by every ok-spa task.

The mixin wraps the public ok-script primitives at the lowest common level so
new tasks get input/recognition/lifecycle records without copying code.  The
task-specific run methods add concise decision reasons on top.
"""

from __future__ import annotations

import functools
import inspect
import numbers
import time
from pathlib import Path

from ok import TriggerTask

from src.diagnostic_log import record_diagnostic
from src.held_inputs import mark_held, mark_released


def _number(value):
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        return None
    return float(value)


def _rounded(value):
    number = _number(value)
    return round(number, 4) if number is not None else None


def _elapsed_ms(started):
    return round((time.perf_counter() - started) * 1000, 2)


def describe_box(box):
    """Return a compact JSON-safe summary without assuming a real Box instance."""
    if box is None:
        return None
    info = {}
    for key in ("x", "y", "width", "height", "confidence"):
        value = _rounded(getattr(box, key, None))
        if value is not None:
            info[key] = value
    name = getattr(box, "name", None)
    if isinstance(name, str) and name:
        info["name"] = name
    return info or None


def box_center(box):
    """Return a numeric (x, y) center for a box-like object, or ``None``."""
    x, y = _number(getattr(box, "x", None)), _number(getattr(box, "y", None))
    width, height = _number(getattr(box, "width", None)), _number(getattr(box, "height", None))
    if None in (x, y, width, height):
        return None
    return x + width / 2, y + height / 2


def record_poll(task, reason, *, interval=0.0, **fields):
    """Record why one trigger poll returned (throttled per reason)."""
    return record_diagnostic(
        task, "poll", throttle_key=reason, interval=interval, reason=reason, **fields
    )


def _bind_arguments(method, args, kwargs):
    try:
        return inspect.signature(method).bind_partial(*args, **kwargs).arguments
    except (TypeError, ValueError):
        return {}


def _search_region(arguments):
    region = {}
    for key in ("x", "y", "to_x", "to_y", "width", "height"):
        value = _rounded(arguments.get(key))
        if value is not None and value != -1:
            region[key] = value
    box = arguments.get("box")
    if box is not None:
        region["box"] = box if isinstance(box, str) else describe_box(box)
    return region or None


def _result_value(result):
    if result is None or isinstance(result, (bool, int, float, str)):
        return result
    return type(result).__name__


def _wrap_run(original):
    def failure_site(exc):
        """Innermost frame outside this module: relative file, line and function."""

        traceback = exc.__traceback__
        chosen = None
        while traceback is not None:
            code = traceback.tb_frame.f_code
            if code.co_filename != __file__:
                chosen = (code, traceback.tb_lineno)
            traceback = traceback.tb_next
        if chosen is None:
            return None
        code, line = chosen
        filename = code.co_filename or ""
        if filename.startswith("<"):
            relative = filename
        else:
            try:
                relative = Path(filename).resolve().relative_to(Path(__file__).resolve().parent.parent).as_posix()
            except (OSError, ValueError):
                relative = "<external>/" + Path(filename).name
        return {"file": relative, "line": line, "function": code.co_name}

    @functools.wraps(original)
    def wrapped(self, *args, **kwargs):
        if isinstance(self, TriggerTask):
            try:
                return original(self, *args, **kwargs)
            except BaseException as exc:
                record_diagnostic(
                    self,
                    "run_error",
                    error_type=type(exc).__name__,
                    error=str(exc),
                    failure_site=failure_site(exc),
                )
                raise

        started = time.perf_counter()
        record_diagnostic(self, "run_start")
        try:
            result = original(self, *args, **kwargs)
        except BaseException as exc:
            record_diagnostic(
                self,
                "run_error",
                duration_ms=_elapsed_ms(started),
                error_type=type(exc).__name__,
                error=str(exc),
                failure_site=failure_site(exc),
            )
            raise
        record_diagnostic(
            self,
            "run_finish",
            duration_ms=_elapsed_ms(started),
            result=_result_value(result),
        )
        return result

    wrapped._okspa_diagnostics_wrapped = True
    return wrapped


class TaskDiagnosticsMixin:
    """Add structured lifecycle, input and recognition records to a task."""

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        run = cls.__dict__.get("run")
        if run is None:
            run = getattr(cls, "run", None)
        if callable(run) and not getattr(run, "_okspa_diagnostics_wrapped", False):
            cls.run = _wrap_run(run)

    def after_init(self, *args, **kwargs):
        result = super().after_init(*args, **kwargs)
        record_diagnostic(
            self,
            "task_initialized",
            trigger=isinstance(self, TriggerTask),
            enabled=bool(getattr(self, "enabled", False)),
            trigger_interval=_rounded(getattr(self, "trigger_interval", 0)),
        )
        return result

    def enable(self, *args, **kwargs):
        was_enabled = bool(getattr(self, "enabled", False))
        result = super().enable(*args, **kwargs)
        record_diagnostic(
            self,
            "task_enabled",
            was_enabled=was_enabled,
            enabled=bool(getattr(self, "enabled", False)),
        )
        return result

    def disable(self, *args, **kwargs):
        was_enabled = bool(getattr(self, "enabled", False))
        result = super().disable(*args, **kwargs)
        record_diagnostic(self, "task_disabled", was_enabled=was_enabled)
        return result

    def click(self, *args, **kwargs):
        base = super().click
        arguments = _bind_arguments(base, args, kwargs)
        x, y = arguments.get("x", -1), arguments.get("y", -1)
        # Box/list and relative-coordinate calls delegate to this same method;
        # only the final absolute click is recorded to avoid duplicate lines.
        if _number(x) is None or _number(y) is None:
            return base(*args, **kwargs)
        if (0 < _number(x) < 1) or (0 < _number(y) < 1):
            return base(*args, **kwargs)
        button = str(arguments.get("key", "left"))
        started = time.perf_counter()
        try:
            result = base(*args, **kwargs)
        except BaseException as exc:
            record_diagnostic(
                self,
                "input_error",
                action="click",
                button=button,
                duration_ms=_elapsed_ms(started),
                error_type=type(exc).__name__,
                error=str(exc),
            )
            raise
        record_diagnostic(
            self,
            "input",
            action="click",
            button=button,
            x=_rounded(x),
            y=_rounded(y),
            down_time=_rounded(arguments.get("down_time", 0.02)),
            after_sleep=_rounded(arguments.get("after_sleep", 0)),
            target=arguments.get("name") if isinstance(arguments.get("name"), str) else None,
            result=result,
            duration_ms=_elapsed_ms(started),
        )
        return result

    def mouse_down(self, *args, **kwargs):
        base = super().mouse_down
        arguments = _bind_arguments(base, args, kwargs)
        button = str(arguments.get("key") or "left")
        started = time.perf_counter()
        try:
            result = base(*args, **kwargs)
        except BaseException as exc:
            record_diagnostic(
                self,
                "input_error",
                action="mouse_down",
                button=button,
                error_type=type(exc).__name__,
                error=str(exc),
            )
            raise
        mark_held(self, "mouse", button)
        record_diagnostic(
            self,
            "input",
            action="mouse_down",
            button=button,
            x=_rounded(arguments.get("x", -1)),
            y=_rounded(arguments.get("y", -1)),
            duration_ms=_elapsed_ms(started),
        )
        return result

    def mouse_up(self, *args, **kwargs):
        base = super().mouse_up
        arguments = _bind_arguments(base, args, kwargs)
        button = str(arguments.get("key") or "left")
        started = time.perf_counter()
        try:
            result = base(*args, **kwargs)
        except BaseException as exc:
            record_diagnostic(
                self,
                "input_error",
                action="mouse_up",
                button=button,
                error_type=type(exc).__name__,
                error=str(exc),
            )
            raise
        mark_released(self, "mouse", button)
        record_diagnostic(
            self,
            "input",
            action="mouse_up",
            button=button,
            duration_ms=_elapsed_ms(started),
        )
        return result

    def send_key(self, *args, **kwargs):
        base = super().send_key
        arguments = _bind_arguments(base, args, kwargs)
        started = time.perf_counter()
        try:
            result = base(*args, **kwargs)
        except BaseException as exc:
            record_diagnostic(
                self,
                "input_error",
                action="send_key",
                key=str(arguments.get("key")),
                error_type=type(exc).__name__,
                error=str(exc),
            )
            raise
        record_diagnostic(
            self,
            "input",
            action="send_key",
            key=str(arguments.get("key")),
            down_time=_rounded(arguments.get("down_time", 0.02)),
            after_sleep=_rounded(arguments.get("after_sleep", 0)),
            result=result,
            duration_ms=_elapsed_ms(started),
        )
        return result

    def send_key_down(self, *args, **kwargs):
        base = super().send_key_down
        arguments = _bind_arguments(base, args, kwargs)
        key = arguments.get("key")
        started = time.perf_counter()
        try:
            result = base(*args, **kwargs)
        except BaseException as exc:
            record_diagnostic(
                self,
                "input_error",
                action="send_key_down",
                key=str(key),
                error_type=type(exc).__name__,
                error=str(exc),
            )
            raise
        if key is not None:
            mark_held(self, "key", key)
        record_diagnostic(
            self,
            "input",
            action="send_key_down",
            key=str(key),
            duration_ms=_elapsed_ms(started),
        )
        return result

    def send_key_up(self, *args, **kwargs):
        base = super().send_key_up
        arguments = _bind_arguments(base, args, kwargs)
        key = arguments.get("key")
        started = time.perf_counter()
        try:
            result = base(*args, **kwargs)
        except BaseException as exc:
            record_diagnostic(
                self,
                "input_error",
                action="send_key_up",
                key=str(key),
                error_type=type(exc).__name__,
                error=str(exc),
            )
            raise
        if key is not None:
            mark_released(self, "key", key)
        record_diagnostic(
            self,
            "input",
            action="send_key_up",
            key=str(key),
            duration_ms=_elapsed_ms(started),
        )
        return result

    def move(self, *args, **kwargs):
        base = super().move
        arguments = _bind_arguments(base, args, kwargs)
        started = time.perf_counter()
        try:
            result = base(*args, **kwargs)
        except BaseException as exc:
            record_diagnostic(
                self,
                "input_error",
                action="move",
                error_type=type(exc).__name__,
                error=str(exc),
            )
            raise
        record_diagnostic(
            self,
            "input",
            action="move",
            x=_rounded(arguments.get("x")),
            y=_rounded(arguments.get("y")),
            duration_ms=_elapsed_ms(started),
        )
        return result

    def scroll(self, *args, **kwargs):
        base = super().scroll
        arguments = _bind_arguments(base, args, kwargs)
        x, y = arguments.get("x"), arguments.get("y")
        if (_number(x) is not None and 0 < _number(x) < 1) or (
            _number(y) is not None and 0 < _number(y) < 1
        ):
            return base(*args, **kwargs)
        started = time.perf_counter()
        try:
            result = base(*args, **kwargs)
        except BaseException as exc:
            record_diagnostic(
                self,
                "input_error",
                action="scroll",
                error_type=type(exc).__name__,
                error=str(exc),
            )
            raise
        record_diagnostic(
            self,
            "input",
            action="scroll",
            x=_rounded(arguments.get("x")),
            y=_rounded(arguments.get("y")),
            count=_rounded(arguments.get("count")),
            duration_ms=_elapsed_ms(started),
        )
        return result

    def find_feature(self, *args, **kwargs):
        base = super().find_feature
        arguments = _bind_arguments(base, args, kwargs)
        name = arguments.get("feature_name")
        if name is None:
            name = "<inline>" if arguments.get("template") is not None else "<none>"
        elif not isinstance(name, str):
            name = str(name)
        threshold = _rounded(arguments.get("threshold", 0))
        region = _search_region(arguments)
        started = time.perf_counter()
        try:
            boxes = base(*args, **kwargs)
        except BaseException as exc:
            record_diagnostic(
                self,
                "feature_error",
                template=name,
                threshold=threshold,
                region=region,
                error_type=type(exc).__name__,
                error=str(exc),
            )
            raise
        matches = len(boxes) if boxes is not None else 0
        fields = {
            "template": name,
            "threshold": threshold,
            "matches": matches,
            "limit": _rounded(arguments.get("limit")),
            "region": region,
            "duration_ms": _elapsed_ms(started),
        }
        if matches:
            try:
                top = max(boxes, key=lambda box: float(box.confidence))
            except Exception:
                top = boxes[0]
            fields["top"] = describe_box(top)
            record_diagnostic(self, "feature", **fields)
        else:
            record_diagnostic(
                self,
                "feature",
                throttle_key=f"{name}:{threshold}:{region}",
                interval=1.0,
                **fields,
            )
        return boxes

    def ocr(self, *args, **kwargs):
        base = super().ocr
        arguments = _bind_arguments(base, args, kwargs)
        region = _search_region(arguments)
        for key in ("x", "y", "to_x", "to_y"):
            value = _rounded(arguments.get(key))
            if value is not None and value != -1:
                region = region or {}
                region[key] = value
        name = arguments.get("name") if isinstance(arguments.get("name"), str) else None
        threshold = _rounded(arguments.get("threshold"))
        started = time.perf_counter()
        try:
            boxes = base(*args, **kwargs)
        except BaseException as exc:
            record_diagnostic(
                self,
                "ocr_error",
                name=name,
                threshold=threshold,
                region=region,
                error_type=type(exc).__name__,
                error=str(exc),
            )
            raise
        matches = len(boxes) if boxes is not None else 0
        fields = {
            "name": name,
            "threshold": threshold,
            "region": region,
            "matches": matches,
            "duration_ms": _elapsed_ms(started),
        }
        if matches:
            record_diagnostic(self, "ocr", **fields)
        else:
            record_diagnostic(
                self,
                "ocr",
                throttle_key=f"{name}:{threshold}:{region}",
                interval=1.0,
                **fields,
            )
        return boxes
