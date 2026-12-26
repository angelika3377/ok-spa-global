"""Shop phase for the card game: purchases, rerolls and bookkeeping."""
from __future__ import annotations

import re

try:  # imported as ``src.cardgame.shop``
    from . import advise, english_shop, market
    from .runner import (
        SHOP_NEXT,
        SHOP_REROLL,
        _SHOP_CLICK_SETTLE,
        _text,
        displayed_price,
    )
except ImportError:  # pragma: no cover - direct script-style import
    import advise  # type: ignore
    import english_shop  # type: ignore
    import market  # type: ignore
    from runner import (  # type: ignore
        SHOP_NEXT,
        SHOP_REROLL,
        _SHOP_CLICK_SETTLE,
        _text,
        displayed_price,
    )


class CardGameShop:
    """Run one shop visit through the runner's OCR/click/state primitives."""

    def __init__(self, runner):
        self.runner = runner
        self._noted_offers = set()

    def _note_english_offers(self, ls):
        """Keep the wording of cards that are not recognised, to add them later."""
        r = self.runner
        if not r._english or not english_shop.is_shop(ls):
            return
        new = []
        for x, y in market.OFFER_BUTTONS:
            title, text = english_shop.offer(ls, x, y)
            if (not text or title in self._noted_offers or english_shop.is_seal(text)
                    or english_shop.card(title, text, market.LAGER)[0]):
                continue
            self._noted_offers.add(title)
            new.append(title)
            r._log("英文商品未识别，不购买", title, "|", text)
        if new and len(self._noted_offers) <= 40:
            r._save_debug(r._last_frame, "english_offer")

    def run(self, ls):
        r = self.runner
        st = r.st
        rerolls = 0
        for turn in range(7):
            ls = r._look()
            t = _text(ls)
            if "桌边服务" not in t or "下一回合" not in t or "领取" in t or "确认" in t:
                return False
            count = re.search(r"知情者(\d+)/(\d+)", t)
            if not count:
                # Without the knower count a purchase cannot be accounted for.
                r._log("知情者数量未确认，跳过交易")
                return True
            n, slots = int(count[1]), int(count[2])
            if not 1 <= slots <= 9 or n > slots:
                r._log("知情者数量不符，跳过交易", count[0])
                return True
            knowers = st.setdefault("knowers", [])
            if n == len(knowers) + 1 and st.get("pending"):
                # Bought, but the script stopped before recording it.
                knowers.append(st["pending"])
                r._log("补记知情者", st["pending"].get("name"))
                st["pending"] = None
            while n > len(knowers):
                # Unknown extra knower: placeholder keeps play going.
                knowers.append(dict(id="named", name="未知知情者"))
                r._log("补记未知知情者")
            if n < len(knowers):
                st["knowers"] = knowers[:n]
                r._log("知情者按屏幕修正", count[1])
            if n != len(st.get("knowers", [])):
                r._log("知情者数量不符，跳过交易", count[0])
                return True
            st["slots"] = slots
            r._save_state()

            if n == slots:
                r._log("Informants full. Advancing without shopping.")
                return True
            money = r._stable_money()
            if money is None:
                r._sleep(0.8)
                money = r._stable_money()  # label sometimes unreadable right after a purchase
            if money is None and turn > 0:
                return True  # already shopped this round: move on
            if money is None and r._english:
                r._log("Insider Info could not be read. Advancing without shopping.")
                return True
            if money is None:
                r._log("停止，钱读不到", money)
                return False

            rows = market.select_lagers(st, market.offers(st, ls))
            r._log("商店", money, [l["t"] for l in ls if min(abs(l.get("cy", 1e9) - 309), abs(l.get("cy", 1e9) - 531)) < 10], [(row[0], row[1]) for row in rows])
            self._note_english_offers(ls)
            for w, n, x, y, rec in rows:
                local = r._price((x, y))
                full = displayed_price(ls, x, y)
                if full and local not in (99, full):
                    r._log("价格不一致，跳过", n, full, local)
                    continue
                cost = full or local
                if cost == 99:
                    r._log("价格未识别，跳过", n)
                    continue
                if cost > money or not 1 <= cost <= 18 or (money - cost < 5 and w < 10):
                    continue
                verify = r._look()
                if not r._offer_present(market.offers(st, verify), n, x, y) or "下一回合" not in _text(verify):
                    return False
                verified_full = displayed_price(verify, x, y)
                verified_local = r._price((x, y))
                if (verified_full not in (None, cost) or verified_local not in (99, cost)
                        or cost not in (verified_full, verified_local)):
                    r._log("价格不一致，跳过", n, cost, verified_full, verified_local)
                    continue
                st["pending"] = rec
                r._save_state()  # remembered in case stopped before purchase is recorded
                # The click itself only needs to land; balance polling below
                # confirms the purchase before any state or money is trusted.
                r._click(x, y, _SHOP_CLICK_SETTLE)
                after = r._settled_balance(money - cost)
                if after != money - cost:
                    r._log("交易待核实", money, n, cost, after)
                    return False
                if rec:
                    st.setdefault("knowers", []).append(rec)
                else:
                    h, inc_b, inc_r = market.LAGER[n]
                    a, c = st.setdefault("levels", {}).get(h, advise.BASE[h])
                    st["levels"][h] = [a + inc_b, c + inc_r]
                st["pending"] = None
                st.setdefault("owned", []).append(n)
                r._save_state()
                r._log("买入", n, cost, after, rec)
                break
            else:
                if money >= 23 and turn < 3 and any(
                    str(line.get("t", "")).strip() == "更换"
                    and abs(line.get("cx", 1e9) - 748) < 25
                    and abs(line.get("cy", 1e9) - 967) < 25
                    for line in ls
                ):
                    expected = money - 4 - rerolls
                    r._click(*SHOP_REROLL, _SHOP_CLICK_SETTLE)
                    # Each reroll costs one more than the previous: 4, 5, 6.
                    # Wait adaptively for the deduction, then still require a
                    # second equal read before treating the reroll as settled.
                    if r._settled_balance(expected) != expected or r._stable_money() != expected:
                        r._log("更换未确认")
                        return False
                    rerolls += 1
                    continue
                return r._next_round_btn(ls)
        return False
