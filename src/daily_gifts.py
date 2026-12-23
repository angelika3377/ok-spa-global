"""Opt-in daily partner gifts, using the existing daily task's guarded input."""
from copy import deepcopy

from src import gift_plan as plan
from src.daily import ModuleResult
from src.daily_gift_reader import GiftReader, Page
from src.daily_rewards import DailyRewardsRunner, RewardsError, _is_stopped_error
from src.ui_text import tr


class GiftRunner(DailyRewardsRunner):
    """Gives gifts that are already in the bag. It never opens a shop.

    The game shows the remaining gifts, so a new run reads them again and an
    unconfirmed gift needs no record. The current run stops there.
    """

    def __init__(self, session, reader=None, **kwargs):
        super().__init__(session, reader=reader or GiftReader(getattr(session, "task", None)), **kwargs)
        self.sent = 0
        self.unconfirmed = False
        self.shared_left = None

    def _see(self, *kinds, timeout=10, predicate=None):
        def read(image):
            if "world" in kinds and self._is_world(image):
                return Page("world")
            page = self.reader.read(image)
            if page and page.kind in kinds and (predicate is None or predicate(page)):
                return page
            return None

        return self._stable(read, tr(
            f"未能核实页面或结果（{' / '.join(kinds)}），已停止。",
            f"The expected screen or result was not confirmed ({' / '.join(kinds)}). Stopped."), timeout)

    def _back(self):
        self._press("esc")

    def _open_menu(self):
        page = self._see("world", "menu", "profile")
        if page.kind == "profile":
            self._back()
            page = self._see("world", "menu")
        if page.kind == "world":
            self._back()
            self._see("menu")

    def _leave(self, page):
        # Never send an escape on an unknown page or a pending transaction.
        for _ in range(6):
            if page.kind == "world":
                return
            if page.kind == "visitor":
                self._click(*page.leave)
            elif page.kind == "bag":
                if self.reader.read(self._capture()) != page:
                    raise RewardsError(tr("关闭前赠礼页面已变化。", "The gift page changed before it was closed."))
                self._click(1231, 41)
            elif page.kind in {"menu", "profile"}:
                self._back()
            else:
                break
            page = self._see("world", "visitor", "menu", "profile",
                             predicate=lambda new: new.kind != page.kind)
        raise RewardsError(tr("无法确认已返回主界面。", "Could not confirm the return to the world."))

    def _find(self, name):
        self._open_menu()
        self._click(757, 382)
        page = self._see("profile")
        # E may wrap or stop at the far end. In the latter case walk back
        # with Q. Never treat the previous portrait as the requested one.
        for key in ("e", "q"):
            seen = set()
            while page.name not in seen and len(seen) < 60:
                if page.name == name:
                    return page
                seen.add(page.name)
                self._press(key)
                self._wait(.45)
                page = self._see("profile")
            if page.name == name:
                return page
        self._leave(page)
        return None

    def _open_bag(self, name):
        profile = self._find(name)
        if not profile:
            self._note(tr(f"{name} · 未在同谋列表中找到，跳过。",
                          f"{plan.display(name)}: not in Acquaintances, skipped."))
            return None
        if profile.level >= 10:
            self._note(tr(f"{name} · 默契已达 10 级，跳过。",
                          f"{plan.display(name)}: Trust Level 10 already, skipped."))
            self._leave(profile)
            return None
        self._click(547, 192)
        page = self._see("office", "talk", "visitor", timeout=60)
        if page.kind == "office":
            if page.name != name:
                raise RewardsError(tr("返回事务所提示中的同谋不一致。",
                                      "The office prompt names another partner."))
            self._click(*page.button)
            page = self._see("talk", "visitor", timeout=120)
        if page.kind == "talk":
            page = self._talk(page)
        if (page.name, page.level) != (name, profile.level):
            raise RewardsError(tr("访客姓名或默契等级与侧写不一致。",
                                  "The visitor does not match the chosen partner."))
        self._click(*page.button)
        bag = self._see("bag")
        if (bag.name, bag.level) != (name, profile.level):
            raise RewardsError(tr("赠礼页同谋或等级已变更。",
                                  "The gift page shows another partner or Trust Level."))
        return bag

    def _talk(self, page):
        if not page.selected:
            self._click(*page.button)
            return self._see("visitor")
        # English client: F takes the highlighted row, and Interact comes first.
        if page.selected != "talk":
            self._check()
            self.session.scroll(640, 360, -1)
            self._see("talk", predicate=lambda new: new.selected == "talk")
        self._press("f")
        return self._see("visitor", timeout=20)

    def _send_one(self, bag, row):
        allowed = row["allow"]
        for tier in (plan.BLUE, "purple", "gold"):
            if not any(plan.quality(i) == tier for i in allowed):
                continue
            for tile in bag.tiles:
                if tile.tier != tier or (tier != plan.BLUE and not tile.heart):
                    continue
                self._click(tile.x, 594)
                selected = self._see("selected")
                if (selected.selected_x != tile.x or selected.name != bag.name
                        or selected.level != bag.level
                        or selected.counts != bag.counts or selected.tiles != bag.tiles):
                    raise RewardsError(tr("选礼后同谋、次数或物品栏发生变化。",
                                          "The page changed while a gift was selected."))
                item = selected.item
                if tier == plan.BLUE:
                    if item in plan.CATALOG:
                        raise RewardsError(tr("蓝礼品质与物品名冲突。",
                                              "The gift name and its colour disagree."))
                elif item not in plan.CATALOG or plan.quality(item) != tier:
                    raise RewardsError(tr("礼物品质或名称无法确认。",
                                          f"Could not confirm the gift ({item})."))
                elif item not in allowed:
                    self._click(991, 658)
                    if self._see("bag") != bag:
                        raise RewardsError(tr("未能确认已取消选礼。",
                                              "Could not confirm the cleared selection."))
                    continue
                expected = plan.Counts(bag.counts.left - 1, bag.counts.shared - 1)
                self._check()
                if self.reader.read(self._capture()) != selected:
                    raise RewardsError(tr("提交前页面已变化，未点击。",
                                          "The page changed before the gift was sent; not clicked."))
                self.unconfirmed = True
                self._click(*selected.button)
                receipt = self._see("bag", timeout=30, predicate=lambda p: p.name == bag.name
                                      and p.counts == expected and p.level >= bag.level)
                self.unconfirmed = False
                self.sent += 1
                self._note(tr(
                    f"{bag.name} · 已核实赠送 {item} × 1，今日全员还可送 {expected.shared} 份。",
                    f"{plan.display(bag.name)}: gave {plan.display(item)}, {expected.shared} gifts left today."))
                return receipt
        return None

    def _recipient(self, row):
        name = row["name"]
        bag = self._open_bag(name)
        if not bag:
            return
        goal = row["goal"]
        if self.shared_left is not None and bag.counts.shared != self.shared_left:
            raise RewardsError(tr("切换同谋后共享次数发生变化，停止赠礼。",
                                  "The number of gifts left today changed between partners."))
        self.shared_left = bag.counts.shared
        while bag.level < 10 and bag.counts.needed(goal):
            receipt = self._send_one(bag, row)
            if receipt is None:
                self._note(tr(f"{name} · 背包没有可用的授权礼物。",
                              f"{plan.display(name)}: no allowed gift in the bag."))
                break
            bag = receipt
            self.shared_left = bag.counts.shared
        self._note(tr(
            f"{name} · 默契 {bag.level} 级，今日已赠 {3 - bag.counts.left}/{goal}，全员剩余 {bag.counts.shared}。",
            f"{plan.display(name)}: Trust Level {bag.level}, {3 - bag.counts.left}/{goal} gifts today, "
            f"{bag.counts.shared} left for everyone."))
        self._leave(bag)

    def run(self, config):
        value = deepcopy(config.get(plan.PLAN_KEY, plan.defaults()))
        status = "completed"
        reason = ""
        try:
            if error := plan.invalid(value):
                raise RewardsError(error)
            if (config.get("Read Only (No Claim)", True) is not False
                    or config.get(plan.SWITCH) is not True or not value["rows"]):
                status, reason = "not_applicable", tr(
                    "同谋赠礼未开启、未配置收礼人或处于只读模式。",
                    "Partner gifts are off, have no recipients, or Read Only (No Claim) is on.")
            else:
                for row in value["rows"]:
                    if self.shared_left == 0:
                        self._note(tr("今日全员赠礼次数已用尽，结束赠礼。",
                                      "No gifts left for today."))
                        break
                    self._recipient(row)
        except Exception as exc:
            status = "stopped" if _is_stopped_error(exc, self.session) else "blocked"
            reason = str(exc) if isinstance(exc, RewardsError) else tr(
                f"同谋赠礼异常（{type(exc).__name__}）。", f"Partner gifts stopped after {type(exc).__name__}.")
            if self.unconfirmed:
                reason += tr("最后一份礼物未核实，请查看剩余次数。",
                             " The last gift was not confirmed; check the remaining count.")
            if status == "blocked":
                self._save_frame("gifts")
        summary = tr(f"同谋赠礼 · 已核实 {self.sent} 份。", f"Partner gifts: {self.sent} confirmed.")
        return ModuleResult(
            module="partner_gifts", status=status, success=status == "completed",
            outcome=status, returned_home=status == "completed",
            report="\n".join(filter(None, [summary, *self.report.notes, reason])),
            reasons={"gifts": reason} if reason else {})
