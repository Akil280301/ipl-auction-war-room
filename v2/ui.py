"""Look & feel: team colours, CSS, small HTML components."""
import html
import engine as E

_BASE_THEME = {  # primary, secondary, text-on-primary, full name
    "CSK": ("#F9CD05", "#0B5ED7", "#14110a", "Chennai Super Kings"), "DC": ("#2563EB", "#EF1B23", "#ffffff", "Delhi Capitals"),
    "GT": ("#1F3B73", "#C9A44C", "#ffffff", "Gujarat Titans"), "KKR": ("#4B2E83", "#F2B50B", "#ffffff", "Kolkata Knight Riders"),
    "LSG": ("#0EA5E9", "#F97316", "#04202e", "Lucknow Super Giants"), "MI": ("#0B5CCB", "#D1AB3E", "#ffffff", "Mumbai Indians"),
    "PBKS": ("#D71920", "#C0C4CC", "#ffffff", "Punjab Kings"), "RCB": ("#D1171B", "#D4AF37", "#ffffff", "Royal Challengers Bengaluru"),
    "RR": ("#EA1A85", "#254AA5", "#ffffff", "Rajasthan Royals"), "SRH": ("#F26522", "#1b1b1b", "#1a0d04", "Sunrisers Hyderabad"),
}


class _Theme(dict):
    """Known teams use their real colours; any other team in a future auction gets a stable generated palette."""
    def __missing__(self, code):
        import colorsys, zlib
        h = (zlib.crc32(str(code).encode()) % 360) / 360
        f = lambda hh: "#%02x%02x%02x" % tuple(int(255 * v) for v in colorsys.hls_to_rgb(hh % 1, .45, .65))
        name = next((t["name"] for t in __import__("config").get()["teams"] if t["code"] == code), str(code))
        self[code] = (f(h), f(h + .08), "#ffffff", name); return self[code]


THEME = _Theme(_BASE_THEME)


def rgba(hexc, a):
    h = hexc.lstrip("#"); r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4)); return f"rgba({r},{g},{b},{a})"


def css(me):
    p, s, on, _ = THEME[me]
    bg = f"radial-gradient(1100px 520px at 8% -12%, {rgba(p, .28)}, transparent 60%), radial-gradient(900px 480px at 100% 0%, {rgba(s, .14)}, transparent 55%), #0b0e14"
    return """<style>
:root{--team:%(p)s;--team2:%(s)s;--on:%(on)s;--card:rgba(255,255,255,.045);--line:rgba(255,255,255,.09);--mut:#9aa4b2}
.stApp{background:%(bg)s !important;background-attachment:fixed !important}
header[data-testid="stHeader"]{background:transparent} #MainMenu,footer{visibility:hidden}
.block-container{padding-top:1.1rem;max-width:1400px}
section[data-testid="stSidebar"]{background:rgba(10,13,20,.92);border-right:1px solid var(--line)}
.stApp{color:#e8edf4}
.stApp [data-testid="stMarkdownContainer"]{color:#e8edf4}
.stApp [data-testid="stMarkdownContainer"] :is(p,li,h1,h2,h3,h4,strong){color:#e8edf4}
.stApp label,.stApp label p,.stApp [data-testid="stWidgetLabel"] p,.stApp [data-testid="stCaptionContainer"]{color:#c7d0dc !important}
.stApp [data-testid="stFileUploaderDropzone"]{background:rgba(255,255,255,.05)}
.stApp [data-testid="stFileUploaderDropzone"] *{color:#c7d0dc !important}
.stApp .stButton>button:not([kind="primary"]){background:rgba(255,255,255,.07);color:#e8edf4;border:1px solid var(--line)}
h1,h2,h3{letter-spacing:-.01em} h3{margin-top:.4rem}
.brand{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:.6rem}
.brand h1{font-size:1.55rem;margin:0;font-weight:800}
.brand small{color:var(--mut);display:block;font-weight:500}
.pill{display:inline-block;padding:.22rem .7rem;border-radius:999px;font-weight:700;font-size:.8rem;background:var(--team);color:var(--on)}
.chip{display:inline-block;padding:.16rem .6rem;border-radius:8px;font-size:.76rem;font-weight:600;margin:0 .3rem .3rem 0;background:rgba(255,255,255,.08);color:#dfe5ee;border:1px solid var(--line)}
.chip.good{background:rgba(34,197,94,.16);border-color:rgba(34,197,94,.4);color:#86efac}.chip.warn{background:rgba(245,158,11,.16);border-color:rgba(245,158,11,.45);color:#fcd34d}
.chip.bad{background:rgba(239,68,68,.16);border-color:rgba(239,68,68,.45);color:#fca5a5}.chip.team{background:var(--team);color:var(--on);border:0}
.kpis{display:grid;grid-template-columns:repeat(5,1fr);gap:10px;margin:.2rem 0 .9rem}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:.7rem .9rem;backdrop-filter:blur(6px)}
.kpi b{display:block;font-size:1.35rem;line-height:1.15}.kpi span{color:var(--mut);font-size:.74rem;text-transform:uppercase;letter-spacing:.06em}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:1rem 1.1rem;margin-bottom:.8rem;backdrop-filter:blur(6px)}
.card h4{margin:0 0 .5rem;font-size:.82rem;color:var(--mut);text-transform:uppercase;letter-spacing:.08em}
.hero{display:flex;gap:18px;align-items:center;border-left:6px solid var(--team)}
.ava{position:relative;width:104px;height:104px;border-radius:50%%;flex:0 0 104px;overflow:hidden;display:flex;align-items:center;justify-content:center;
 font-weight:800;font-size:2rem;color:var(--on);background:linear-gradient(135deg,var(--team),var(--team2));box-shadow:0 6px 24px rgba(0,0,0,.45)}
.ava img{position:absolute;inset:0;width:100%%;height:100%%;object-fit:cover}
.hero h2{margin:0;font-size:1.75rem;font-weight:800}.hero .sub{color:var(--mut);margin:.1rem 0 .45rem;font-size:.9rem}
.ring{--v:50;width:84px;height:84px;border-radius:50%%;display:flex;align-items:center;justify-content:center;flex:0 0 84px;
 background:conic-gradient(var(--team) calc(var(--v)*1%%),rgba(255,255,255,.1) 0)}
.ring i{font-style:normal;width:66px;height:66px;border-radius:50%%;background:#0f131b;display:flex;flex-direction:column;align-items:center;justify-content:center;font-weight:800;font-size:1.35rem;line-height:1}
.ring i small{font-size:.58rem;color:var(--mut);font-weight:600;letter-spacing:.08em}
.big{font-size:1.25rem;font-weight:800;line-height:1.15;white-space:nowrap}.lbl{color:var(--mut);font-size:.72rem;text-transform:uppercase;letter-spacing:.07em}
.row3{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}.row4{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
.bar{height:9px;border-radius:6px;background:rgba(255,255,255,.1);overflow:hidden;margin:.25rem 0 .55rem}.bar>div{height:100%%;background:linear-gradient(90deg,var(--team),var(--team2))}
.verdict{border-radius:14px;padding:.8rem 1rem;font-weight:700;margin:.2rem 0 .8rem}
.verdict.go{background:rgba(34,197,94,.16);border:1px solid rgba(34,197,94,.5)}.verdict.stretch{background:rgba(245,158,11,.16);border:1px solid rgba(245,158,11,.5)}
.verdict.stop{background:rgba(239,68,68,.16);border:1px solid rgba(239,68,68,.5)}
.nav button{white-space:nowrap}.deck{font-size:.8rem}
.why{list-style:none;padding:0;margin:.2rem 0 .4rem}.why li{margin:0;padding:.35rem 0;border-bottom:1px solid rgba(255,255,255,.07);line-height:1.35}.why li:last-child{border-bottom:0}.dl{font-size:.85rem;margin:.25rem 0;line-height:1.35}
div[data-testid="stRadio"] > div{gap:.35rem;flex-wrap:wrap}
div[data-testid="stRadio"] label{background:var(--card);border:1px solid var(--line);padding:.3rem .8rem;border-radius:999px}
div[data-testid="stRadio"] label:has(input:checked){background:var(--team);color:var(--on);border-color:transparent}
div[data-testid="stRadio"] label:has(input:checked) *{color:var(--on) !important}
div[data-testid="stRadio"] label>div:first-child{display:none}
.stButton>button[kind="primary"]{background:var(--team);color:var(--on);border:0;font-weight:800}
@media(max-width:900px){.kpis{grid-template-columns:repeat(2,1fr)}.row4,.row3{grid-template-columns:1fr 1fr}}
</style>""" % dict(p=p, s=s, on=on, bg=bg)


def initials(name):
    t = [w for w in name.replace(".", " ").split() if w]
    return (t[0][0] + (t[-1][0] if len(t) > 1 else "")).upper()


def avatar(name, url=None, size=104):
    img = f'<img src="{html.escape(url)}" alt="" loading="lazy" referrerpolicy="no-referrer">' if url else ""
    return f'<div class="ava" style="width:{size}px;height:{size}px;flex-basis:{size}px;font-size:{size * .3:.0f}px">{html.escape(initials(name))}{img}</div>'


def chip(text, kind=""): return f'<span class="chip {kind}">{html.escape(str(text))}</span>'


def ring(value, label="RATING"): return f'<div class="ring" style="--v:{max(0, min(100, value))}"><i>{value}<small>{label}</small></i></div>'


def bar(pct): return f'<div class="bar"><div style="width:{max(0, min(100, pct)):.0f}%"></div></div>'


def kpi(label, value): return f'<div class="kpi"><span>{label}</span><b>{value}</b></div>'


def card(title, body): return f'<div class="card"><h4>{title}</h4>{body}</div>'


FX_SECONDS = 5


def fx(team, name, price, note, elapsed=0.0):
    """One-shot 5-second sold effect: team-colour wash + confetti + popup card. CSS only, so it fades itself out;
    `elapsed` makes it resume mid-way if Streamlit reruns while it is playing."""
    import random
    pr, sc, on, full = THEME[team]; d = -max(0.0, elapsed); rnd = random.Random(hash((team, name)) & 0xffff)
    cols = [pr, sc, "#ffffff", "#ffd54a"]
    conf = "".join(f'<i style="left:{rnd.randint(0, 100)}%;background:{cols[k % 4]};animation-delay:{d + rnd.random() * 1.4:.2f}s;animation-duration:{2.4 + rnd.random() * 2:.2f}s;'
                   f'width:{rnd.randint(6, 12)}px;height:{rnd.randint(10, 18)}px;--dx:{rnd.randint(-120, 120)}px;--rot:{rnd.randint(300, 900)}deg"></i>' for k in range(70))
    return f"""<style>
@keyframes fxwash{{0%{{opacity:0}}10%{{opacity:1}}78%{{opacity:1}}100%{{opacity:0}}}}
@keyframes fxpop{{0%{{transform:translate(-50%,-30px) scale(.7);opacity:0}}10%{{transform:translate(-50%,0) scale(1.04);opacity:1}}16%{{transform:translate(-50%,0) scale(1)}}86%{{opacity:1}}100%{{opacity:0;transform:translate(-50%,-10px) scale(.98)}}}}
@keyframes fxfall{{0%{{transform:translate3d(0,-30px,0) rotate(0);opacity:1}}100%{{transform:translate3d(var(--dx),105vh,0) rotate(var(--rot));opacity:.9}}}}
.fx-wash{{position:fixed;inset:0;z-index:99990;pointer-events:none;opacity:0;background:linear-gradient(135deg,{rgba(pr, .50)},{rgba(sc, .42)});
 animation:fxwash {FX_SECONDS}s ease-out {d:.2f}s 1 forwards}}
.fx-conf{{position:fixed;inset:0;z-index:99991;pointer-events:none;overflow:hidden;opacity:0;animation:fxwash {FX_SECONDS}s linear {d:.2f}s 1 forwards}}
.fx-conf i{{position:absolute;top:-24px;border-radius:2px;animation-name:fxfall;animation-timing-function:cubic-bezier(.3,.6,.6,1);animation-fill-mode:both}}
.fx-card{{position:fixed;z-index:99992;left:50%;top:92px;pointer-events:none;opacity:0;min-width:340px;max-width:90vw;text-align:center;padding:1.1rem 1.6rem;border-radius:20px;
 background:linear-gradient(135deg,{pr},{sc});color:{on};box-shadow:0 20px 60px rgba(0,0,0,.55);animation:fxpop {FX_SECONDS}s ease-out {d:.2f}s 1 forwards}}
</style><div class="fx-wash"></div><div class="fx-conf">{conf}</div>
<div class="fx-card"><div style="font-size:.85rem;letter-spacing:.25em;font-weight:800">SOLD TO</div><div style="font-size:2.8rem;font-weight:900;line-height:1.05">{team}</div>
<div style="opacity:.9;font-size:.9rem">{html.escape(full)}</div><hr style="border-color:rgba(255,255,255,.4);margin:.5rem 0"><div style="font-size:1.45rem;font-weight:800">{html.escape(name)}</div>
<div style="font-size:2.1rem;font-weight:900">{E.cr(price)}</div><div style="opacity:.85;font-size:.8rem">{html.escape(note)}</div></div>"""
