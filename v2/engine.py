"""Auction rules + squad-aware role need. All money is stored in LAKH (1 Cr = 100 lakh)."""
MIN_SQUAD, MAX_SQUAD, MAX_OVERSEAS = 18, 25, 8
OVERSEAS_CAP = 1800   # Rs 18 Cr cap for an overseas player at a mini-auction
MIN_BASE = 30         # cheapest base price -> reserve to fill the squad
TICK = 5              # bids in multiples of Rs 5 L (house convention)
TARGET = {"BAT": 6, "WK": 3, "AR": 5, "BOWL": 8}     # a balanced ~22-man squad
PROVEN_TARGET = {"BAT": 4, "WK": 2, "AR": 3, "BOWL": 5}  # how many should be proven (see advisor.PROVEN_IPL)
ROLES = list(TARGET)
TARGET_SIZE = 22      # where the room EXPECTS squads to finish (anywhere 18-25 is legal); set from the sidebar slider

def set_size(n):
    global TARGET_SIZE
    TARGET_SIZE = int(max(MIN_SQUAD, min(MAX_SQUAD, n)))

def role_target(role): return max(1, round(TARGET[role] * TARGET_SIZE / 22))
def proven_target(role): return max(1, round(PROVEN_TARGET[role] * TARGET_SIZE / 22))
RISK_MULT = {"High": .85, "Medium": .93}
ASHES_MULT = {"High": .80, "Medium": .92}

def cr(lakh): return f"₹{lakh/100:.2f} Cr"
def r5(x): return int(round(x / TICK) * TICK)

def reserve_needed(t): return max(0, MIN_SQUAD - (t["squad"] + 1)) * MIN_BASE

def safe_max(t, overseas):
    cap = t["purse"] - reserve_needed(t)
    if overseas: cap = min(cap, OVERSEAS_CAP)
    return max(cap, 0)

def can_take(t, p): return t["squad"] < MAX_SQUAD and not (p["overseas"] and t["overseas"] >= MAX_OVERSEAS)

def validate(t, p, price, strict_reserve=True):
    e = []
    if p["status"] == "sold": e.append("Player already sold.")
    if t["squad"] >= MAX_SQUAD: e.append(f"{t['code']} squad is full ({MAX_SQUAD}).")
    if p["overseas"] and t["overseas"] >= MAX_OVERSEAS: e.append(f"{t['code']} already has {MAX_OVERSEAS} overseas players.")
    if price < p["base"]: e.append(f"Below base price ({cr(p['base'])}).")
    if price % TICK: e.append(f"Bid must be a multiple of {TICK} lakh.")
    if p["overseas"] and price > OVERSEAS_CAP: e.append(f"Overseas fee cap is {cr(OVERSEAS_CAP)}.")
    if price > t["purse"]: e.append(f"Exceeds purse ({cr(t['purse'])}).")
    elif strict_reserve and price > t["purse"] - reserve_needed(t):
        e.append(f"Would leave too little to reach {MIN_SQUAD} players (need {cr(reserve_needed(t))} reserve).")
    return e

def count_gap(t, role):
    """0..1 shortage of `role` vs the target for the intended final squad size. Below 18 the gap counts in full (must-fill);
    between 18 and the intended size it counts in full; once a team has reached the size it intends to stop at, need drops to 35%."""
    if t["squad"] >= MAX_SQUAD: return 0.0
    rt = role_target(role); gap = min(1.0, max(0.0, (rt - t[role.lower()]) / rt))
    return gap * (0.35 if t["squad"] >= TARGET_SIZE else 1.0)

def fair_value(p):
    return p["base"] + (OVERSEAS_CAP - p["base"]) * (p["rating"] / 100) ** 4
