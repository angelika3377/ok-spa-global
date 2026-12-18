"""Automatic, foreground-only Auto Training runner.

Unlike the old runner this one does not require the player to pre-open a
dungeon detail page.  It walks the game's own two-level training UI: main menu
→ 待办事项 → 漫游 → 历练 → category tab → dungeon card → travel → highest
unlocked difficulty → battle → reward multiplier → receipt.  Every transition
is confirmed on fresh frames by :mod:`src.training_flow`.

The durable ActionGateway still guards the one irreversible step (the claim
button), and :class:`TrainingBudget` decides single/double rewards and when to
stop.  No stamina refill, team change or weekly-boss flow is performed.
"""
from dataclasses import dataclass, field

from src.action_gateway import ActionDenied
from src.daily_rewards import DailyRewardsRunner, RewardsError, RewardsReport
from src.training_budget import TrainingBudget, TrainingBudgetError
from src.training_flow import TrainingFlow, TrainingSkip
from src.training_reader import TRAINING_DUNGEON_OPTIONS, TrainingReader, TrainingReceipt


@dataclass
class TrainingReport(RewardsReport):
    mode: str = ""
    dungeon: str = ""
    requested_runs: int = 0
    confirmed_runs: int = 0
    confirmed_points: int = 0
    started_battles: int = 0
    notes: list[str] = field(default_factory=list)


def training_report_text(report):
    lines = [f"Auto Training: {report.outcome}."]
    if report.dungeon:
        lines.append(f"Dungeon: {report.dungeon}.")
    lines += [
        f"Mode: {report.mode}; rounds requested={report.requested_runs}, "
        f"verified={report.confirmed_runs}; stamina spent={report.confirmed_points}.",
        f"Receipts verified: {'yes' if report.claim_confirmed else 'no'}; "
        f"returned to world HUD: {'yes' if report.returned_home else 'no'}.",
    ]
    if report.reason:
        lines.append("Stopped: " + report.reason)
    return "\n".join(lines + list(report.notes))


class TrainingRunner(DailyRewardsRunner):
    """Select and run the configured training dungeon automatically."""

    SECTIONS = ("training",)
    SECTION_LABELS = {"training": "auto_training"}

    def __init__(self, session, *, mode="until_empty", limit_runs=3, multiplier="auto",
                 unit=30, dungeon=None, gateway=None, combat_timeout=270.0, poll=.20,
                 stability_timeout=8.0):
        task = getattr(session, "task", None)
        if task is None:
            raise ValueError("TrainingRunner needs a session with a task for input and OCR")
        if dungeon not in TRAINING_DUNGEON_OPTIONS:
            raise ValueError("Choose a supported training dungeon first")
        self.selected_dungeon = dungeon
        # Kept for backwards-compatible constructor calls; the real bill is
        # always read from the reward page and checked against the budget.
        del unit
        super().__init__(session, reader=TrainingReader(task=task),
                         stability_timeout=stability_timeout, poll=.35,
                         sections=("training",), gateway=gateway)
        self.budget = TrainingBudget(mode, limit_runs, multiplier, 30)
        self.combat_timeout = float(combat_timeout)
        self.poll = float(poll)
        self._active_claim = None
        self._started_input = False
        self.flow = TrainingFlow(
            task, session, dungeon, self._check,
            combat_guard=self._combat_guard, clock=self._clock,
        )

    def _combat_guard(self, *, owned_controls=()):
        """Keep all safety checks; exclude only buttons our own hold injected."""
        return self._check(owned_controls=owned_controls)

    def _note(self, text):
        self.report.notes.append(text)
        self.session.log(text)

    def _release(self):
        try:
            self.flow._mouse_up()
        except Exception:
            pass

    def _blocked_pending(self):
        self.report.outcome = "blocked"
        self.report.guard_pending = True
        self.report.reason = (
            "A previous training claim has not been verified. No input was sent. "
            f"Check rewards/stamina, then delete {self.gateway.journal.path} to unlock.")
        self.report.notes.append(self.report.reason)
        return self.report

    def _settle_receipt(self, charge, available_before_claim):
        receipt = TrainingReceipt(points=charge.points, runs=charge.runs, doubled=charge.doubled)
        try:
            stored = None
            if self.gateway is not None:
                stored = self.gateway.confirm(
                    {"points": receipt.points, "runs": receipt.runs,
                     "doubled": receipt.doubled},
                    note=f"Training receipt {receipt.points} stamina, {receipt.runs} run(s)"
                         + (", doubled" if receipt.doubled else ""))
            if isinstance(stored, str):
                raise OSError(stored)
            self.report.claim_confirmed = True
            self._active_claim = None
            self.budget.settle(receipt)
        except (TrainingBudgetError, OSError) as exc:
            self._uncertain("training receipt could not be recorded")
            raise RewardsError(
                f"Training receipt seen but guard/counter update failed ({type(exc).__name__}); "
                "no retry is allowed.", code="training_receipt_store") from exc
        self.report.confirmed_runs = self.budget.confirmed_runs
        self.report.confirmed_points = self.budget.confirmed_points
        self._note(
            f"Training · receipt verified: {receipt.runs} run(s), {receipt.points} stamina"
            f"{' (2x)' if receipt.doubled else ''}; "
            f"total {self.budget.confirmed_runs} run(s)")
        return available_before_claim - charge.points

    def _claim_once(self, list_view, charge, baseline, *, retry_from=None):
        desired = "double" if charge.doubled else "single"
        if retry_from is None:
            claim, base = self.flow.enter_and_reach_claim(
                list_view, limit=charge.points, baseline=baseline,
                combat_timeout=self.combat_timeout)
        else:
            # The previous receipt is already settled.  Continue through the
            # game's own result-page button, not another list/fast-travel pass.
            claim, base = self.flow.retry_and_reach_claim(
                retry_from, limit=charge.points, baseline=baseline,
                combat_timeout=self.combat_timeout)
        self._started_input = True
        self.report.started_battles += 1
        if claim.page in ("result", "single", "double") and claim.page != desired and base == baseline:
            # Reaching a settlement page without observing the claim prompt is
            # not a receipt for our planned charge.  Stop and leave the guard closed.
            if claim.page == "result":
                raise RewardsError(
                    "历练在未确认领奖倍率页前直接出现结算页；未提交或记录领奖，请人工核对。",
                    code="training_claim")
        claim = self.flow.choose_rate(claim, desired, baseline=baseline)
        verified_energy = None
        try:
            def authorize(verified):
                nonlocal verified_energy
                # Recovery may have raised stamina since the menu read.  The
                # fresh pre-click reading is the balance the receipt is
                # settled against; using the old baseline would undercount
                # what remains and could stop the next affordable run.
                if verified.energy is None or not (baseline <= verified.energy <= 240):
                    raise RuntimeError("领奖前复核精力低于基线或超过上限")
                verified_energy = verified.energy
                if self.gateway is not None:
                    self.gateway.arm(
                        "training", f"{charge.runs} run(s), {charge.points} stamina"
                        + (" (2x)" if charge.doubled else ""),
                        available=verified_energy, points=charge.points, runs=charge.runs)
                self._active_claim = {
                    "section": "training",
                    "label": f"{charge.runs} run(s)" + (" (2x)" if charge.doubled else ""),
                }

            self.flow.confirm_claim(claim, on_verified=authorize)
        except ActionDenied as denied:
            self.budget.abandon_unconfirmed()
            raise RewardsError(denied.message, code=denied.code) from denied
        except Exception as exc:
            self.budget.abandon_unconfirmed()
            if self._active_claim is None:
                # The fresh check failed before the gateway was armed and
                # before any click was attempted.  No manual unlock is needed.
                raise RewardsError(
                    f"领奖前复核失败（{exc}）；未发送领取点击，guard 未写入待核验记录。",
                    code="training_claim_recheck") from exc
            self._uncertain(f"training claim click raised {type(exc).__name__}")
            raise RewardsError(
                f"Training claim click raised {type(exc).__name__}; "
                "guard remains closed and no retry is allowed.", code="send_error") from exc
        try:
            result = self.flow.wait(
                {"result"}, 14, reason="未确认历练结算页，guard 保持关闭。",
                reward=True, expected=desired)
        except Exception as exc:
            self.budget.abandon_unconfirmed()
            self._uncertain("training settlement was not confirmed")
            raise RewardsError(
                "Training settlement was not confirmed after the claim click; "
                "the guard remains closed and no retry is allowed.",
                code="training_receipt") from exc
        if verified_energy is None:
            raise RewardsError(
                "领奖前未完成精力复核，不记录领奖回执。", code="training_claim_recheck")
        available_after = self._settle_receipt(charge, verified_energy)
        return available_after, result

    def _exit_result(self, result):
        end_view = self.flow.exit_result(result)
        # A transient entrance view proves the result card was left, but it is
        # not the world HUD promised by the report and by the daily pipeline.
        self.report.returned_home = end_view.page == "world"
        if not self.report.returned_home:
            raise RewardsError(
                "领奖已核验，但退出结算后未确认回到世界主界面；停止继续操作。",
                code="training_exit")

    def run(self):
        self.report = TrainingReport(
            mode=self.budget.mode,
            requested_runs=self.budget.limit_runs if self.budget.mode == "fixed" else 0,
            dungeon=self.selected_dungeon)
        self._active_claim = None
        self._started_input = False
        if self.gateway is not None and self.gateway.pending():
            return self._blocked_pending()
        error = None
        try:
            self._check()
            list_view = self.flow.goto_list()
            baseline = list_view.energy
            retry_from = None
            for _ in range(99):
                self._check()
                charge = self.budget.next_charge(baseline)
                if charge is None:
                    if retry_from is not None:
                        self._exit_result(retry_from)
                    if not self.budget.finished(baseline):
                        raise RewardsError(
                            f"Training target not reached: {self.budget.confirmed_runs} of "
                            f"{self.budget.limit_runs} run(s) verified; {baseline} stamina "
                            "cannot pay the next selected bill; stopped before another fight.",
                            code="training_budget")
                    if self.budget.confirmed_runs == 0:
                        self.report.returned_home = True
                        self.report.reason = (
                            "No affordable training run at the confirmed stamina reading; "
                            "nothing was entered or claimed.")
                    break
                self._note(
                    f"Training · stamina {baseline}/240; planned {charge.runs} run(s), "
                    f"cost {charge.points}" + (" (2x)" if charge.doubled else ""))
                try:
                    available_after, result = self._claim_once(
                        list_view, charge, baseline, retry_from=retry_from)
                except TrainingSkip as exc:
                    self.budget.abandon_unconfirmed()
                    raise RewardsError(str(exc), code="training_skip") from exc
                if self.budget.finished(available_after):
                    self._exit_result(result)
                    break
                if not self.budget.can_afford_next(available_after):
                    self._exit_result(result)
                    raise RewardsError(
                        f"Training target not reached: {self.budget.confirmed_runs} of "
                        f"{self.budget.limit_runs} run(s) verified; {available_after} stamina "
                        "cannot pay the next selected bill; stopped before the next fight.",
                        code="training_budget")
                self._note("Training · using the result page's retry button for the next planned run")
                retry_from = result
                baseline = available_after
        except RewardsError as exc:
            error = exc
        except TrainingSkip as exc:
            error = RewardsError(str(exc), code="training_skip")
        except Exception as exc:
            error = RewardsError(f"Unexpected {type(exc).__name__}: {exc}", code="training_error")
        finally:
            self._release()
            if error is not None and self._active_claim is not None:
                self._uncertain(str(error))
            if self.gateway is not None and self.gateway.pending():
                self.report.guard_pending = True
        if error is None:
            self.report.outcome = "completed" if self.report.returned_home else "partial"
            if not self.report.returned_home:
                self.report.reason = "Training claims ended but the world HUD was not confirmed."
        else:
            self.report.reason = str(error)
            code = getattr(error, "code", "")
            self.report.outcome = ("stopped" if code == "stopped"
                                   else "partial" if self.report.confirmed_runs else "failed")
        return self.report
