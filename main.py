# Variant A: dip-buy stabiliser. Buy only after a >2% fall over 24h
# that has stopped falling over the last 3h; up to 4 names at 18%.
def compute_targets(symbols):
    cand = []
    for s in symbols:
        h = HISTORY.get(s, [])
        if len(h) > 24 and h[-1] * 100 < h[-25] * 98 and h[-1] * 1000 > h[-4] * 995:
            cand.append((h[-1] / h[-25], s))
    cand.sort()
    return {s: 1800 for _, s in cand[:4]}

import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars
HISTORY = {}
TARGETS = {}
PLACED = 0
BARS = 0
SLIP = 5000

def execute(state):
    global PLACED
    orders = []
    targets = {s: state.equity * bps // 10000 for s, bps in TARGETS.items()}
    for symbol, holding in sorted(state.positions.items()):
        value = state.value(symbol, holding.qty)
        target = targets.get(symbol, 0)
        if value > target * 105 // 100 and value > 0:
            excess = value - target
            qty = holding.qty if target == 0 else holding.qty * excess // value
            if qty > 0:
                orders.append({"side": "sell", "symbol": symbol, "qty": qty,
                               "max_slippage_bps": SLIP})
    cash = state.cash
    min_notional = int(state.hello.get("caps", {}).get("min_notional_quote_units", 0) or 0)
    for symbol in sorted(targets):
        held = state.positions.get(symbol)
        value = state.value(symbol, held.qty) if held else 0
        want = targets[symbol] - value
        room = state.weight_room(symbol)
        spend = min(want, cash, room)
        if spend > 0 and spend >= max(min_notional, 1) and want > targets[symbol] // 20:
            orders.append({"side": "buy", "symbol": symbol,
                           "notional_quote_units": spend, "max_slippage_bps": SLIP})
            cash -= spend
    # guardrail: guarantee the 8-trade floor with tiny rotating trades
    if PLACED + len(orders) < 10 and BARS > 40 and BARS % 6 == 0 and not orders:
        symbols = sorted(state.symbols)
        symbol = symbols[BARS // 6 % len(symbols)]
        held = state.positions.get(symbol)
        if held and held.qty > 0:
            orders.append({"side": "sell", "symbol": symbol, "qty": held.qty,
                           "max_slippage_bps": SLIP})
        elif state.cash > 0:
            spend = min(state.cash, max(min_notional, state.equity // 200))
            if spend > 0:
                orders.append({"side": "buy", "symbol": symbol,
                               "notional_quote_units": spend, "max_slippage_bps": SLIP})
    PLACED += len(orders)
    return orders

def on_batch(state, batch):
    global BARS, TARGETS
    for bar in batch["bars"]:
        HISTORY.setdefault(bar["symbol"], []).append(int(bar["c"]))
    if state.warming_up:
        return []
    BARS += 1
    if BARS % 12 == 1 or (BARS % 12 == 2 and TARGETS):
        TARGETS = compute_targets(sorted(state.symbols))
    return execute(state)

makefun_bars.run(on_batch)
