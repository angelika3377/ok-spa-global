"""Bring the game window to the foreground when a manual task is started.

The top-right run switch and the automatic start monitor both call
``StartController.start()`` without a task; they only wake the executor.
Starting an on-demand task passes that task explicitly, and should instead
hand focus back to the game immediately after the start succeeds.
"""
from __future__ import annotations

from ok import Logger, og

from src.input_guard import is_background_interaction

logger = Logger.get_logger(__name__)


def focus_game_window(executor=None):
    """Ask the current input backend to bring the game window to the front."""
    executor = executor if executor is not None else getattr(og, 'executor', None)
    interaction = getattr(executor, 'interaction', None)
    if is_background_interaction(interaction):
        # PostMessage 直接向游戏窗口投递消息，不抢占用户当前窗口焦点。
        logger.info('focus_game_window skipped: PostMessage input runs in the background')
        return False
    on_run = getattr(interaction, 'on_run', None)
    if not callable(on_run):
        logger.warning('focus_game_window skipped: no interaction on_run')
        return False
    try:
        on_run()
    except Exception as e:
        logger.error(f'focus_game_window failed: {e}', e)
        return False
    logger.info('brought game window to the foreground after task start')
    return True


def install_task_focus(controller):
    """Focus the game after a successful start of an explicitly requested task.

    A task-less start (the top-right run switch and auto-start) must not take
    focus away from whatever window the user is currently using.
    """
    original_do_start = controller.do_start

    def do_start(task=None, exit_after=False, from_queue=False):
        started = original_do_start(task, exit_after=exit_after, from_queue=from_queue)
        if started and task is not None:
            focus_game_window()
        return started

    controller.do_start = do_start
    return do_start
