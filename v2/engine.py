"""Auction rules + squad-aware role need. All money is stored in LAKH (1 Cr = 100 lakh).
Rules are DEFAULTS here and are overwritten by configure() from the active auction pack (auctions/<slug>/auction.json),
so the same code runs a mini-auction, a mega-auction, or another league."""
MIN_SQUAD, MAX_SQUAD, MAX_OVERSEAS = 18, 25, 8
OVERSEAS_CAP = 1800   # fee cap for an overseas player (None = no cap)
MIN_BASE = 30         # cheapest base price -> reserve to fill the squad
TICK = 5              # bids in multiples of this many lakh
VALUE_CEILING = 1800  # what a rating-100 player is worth (lakh) in the fair-value curve
BASE_SIZE = 22        # squad size the role targets below are written for
TARGET = {"BAT": 6, "WK": 3, "AR": 5, "BOWL": 8}
PROVEN_TARGET = {"BAT": 4, "WK": 2, "AR": 3, "BOWL": 5}
PROVEN_MATCHES = 15
ROLES = list(TARGET)
TARGET_SIZE = 22

def configure(rules):
    """Apply a rules dict (from config) to this module."""
    global MIN_SQUAD, MAX_SQUAD, MAX_OVERSEAS, OVERSEAS_CAP, MIN_BASE, TICK, VALUE_CEILING, BASE_SIZE, TARGET, PROVEN_TARGET, PROVEN_MATCHES, ROLES, TARGET_SIZE
    MIN_SQUAD, MAX_SQUAD, MAX_OVERSEAS = rules["min_squad"], rules["max_squad"], rules["max_overseas"]
    OVERSEAS_CAP = rules.get("overseas_fee_cap"); MIN_BASE, TICK = rules["min_base"], rules["tick"]
    VALUE_CEILING, BASE_SIZE, PROVEN_MATCHES = rules["value_ceiling"], rules["base_size"], rules["proven_matches"]
    TARGET, PROVEN_TARGET = dict(rules["role_targets"]), dict(rules["proven_targets"]); ROLES = list(TARGET)
    TARGET_SIZE = max(MIN_SQUAD, min(MAX_SQUAD, BASE_SIZE))      # where the room EXPECTS squads to finish (anywhere 18-25 is legal); set from the sidebar slider

def set_size(n):
    global TARGET_SIZE
    TARGET_SIZE = int(max(MIN_SQUAD, min(MAX_SQUAD, n)))

def role_target(role): return max(1, round(TARGET[role] * TARGET_SIZE / BASE_SIZE))
def proven_target(role): return max(1, round(PROVEN_TARGET[role] * TARGET_SIZE / BASE_SIZE))
RISK_MULT = {"High": .85, "Medium": .93}
ASHES_MULT = {"High": .80, "Medium": .92}

def cr(lakh): return f"₹{lakh/100:.2f} Cr"
def r5(x): return int(round(x / TICK) * TICK)

def reserve_needed(t): return max(0, MIN_SQUAD - (t["squad"] + 1)) * MIN_BASE

def safe_max(t, overseas):
    cap = t["purse"] - reserve_needed(t)
    if overseas and OVERSEAS_CAP: cap = min(cap, OVERSEAS_CAP)     # advice only: money above the fee cap is dead money (goes to the board), so the model never recommends it
    return max(cap, 0)


def split_fee(p, price):
    """(paid to the player, paid to the board). Overseas players are paid at most OVERSEAS_CAP; the excess of the winning bid goes to the board
    (BCCI player-welfare fund) but is STILL deducted from the buying team's purse."""
    if p["overseas"] and OVERSEAS_CAP and price > OVERSEAS_CAP: return OVERSEAS_CAP, price - OVERSEAS_CAP
    return price, 0

def can_take(t, p): return t["squad"] < MAX_SQUAD and not (p["overseas"] and t["overseas"] >= MAX_OVERSEAS)

def validate(t, p, price, strict_reserve=True):
    e = []
    if p["status"] == "sold": e.append("Player already sold.")
    if t["squad"] >= MAX_SQUAD: e.append(f"{t['code']} squad is full ({MAX_SQUAD}).")
    if p["overseas"] and t["overseas"] >= MAX_OVERSEAS: e.append(f"{t['code']} already has {MAX_OVERSEAS} overseas players.")
    if price < p["base"]: e.append(f"Below base price ({cr(p['base'])}).")
    if price % TICK: e.append(f"Bid must be a multiple of {TICK} lakh.")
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
    return p["base"] + (VALUE_CEILING - p["base"]) * (p["rating"] / 100) ** 4
