#!/usr/bin/env python3
"""Claude-året 2026: analyseskript. Bare lesing.

Leser chattene i ~/.claude/projects/ (med subagenter) og git-loggene i repoene
under hjemmemappen. Skriver:

- data/stats.json: tallene presentasjonen bruker. Ingen tekst fra samtalene.
- data/prosjekter_privat.json: alle prosjektmapper med tall, til egen gjennomgang.
  Denne filen skal ikke deles.
- Claude-aret-2026.html: presentasjonen, bygget fra mal.html med tallene lagt inn.

Prosjektnavn vises bare hvis mappen står i prosjektnavn.json («vis»), og bare for de
største prosjektene (VIS_TOKENS og VIS_CHATTER). Alt annet telles med som «andre», uten navn.

Kjør: python3 analyse.py            (alt)
      python3 analyse.py --uten-git (gjenbruk git-tallene fra forrige kjøring)
      python3 analyse.py --bare-side (bygg siden på nytt fra data/stats.json)
      --ut MAPPE                    (skriv data/, prosjektnavn.json og siden dit, i stedet for ved skriptet)
      --eksport [FIL]               (bare tallfilen for denne maskinen, til iCloud Drive, så den kan slås
                                     sammen med en annen maskin. Ingen tekst fra samtalene er med.)

Flere maskiner: tallfiler i iCloud Drive/Claude-aret-2026/, i MAPPE/andre-maskiner/ eller gitt med
--importer FIL tas med automatisk. Meldinger som finnes på begge maskinene, telles én gang.
"""
import collections
import glob
import gzip
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
from datetime import datetime, date, timedelta
from multiprocessing import Pool
from zoneinfo import ZoneInfo

OSLO = ZoneInfo("Europe/Oslo")
HOME = os.path.expanduser("~")
PROJ = os.path.join(HOME, ".claude", "projects")
HERE = os.path.dirname(os.path.abspath(__file__))


def _arg(navn):
    """Verdien etter et flagg, eller None."""
    a = sys.argv
    if navn in a and a.index(navn) + 1 < len(a) and not a[a.index(navn) + 1].startswith("--"):
        return a[a.index(navn) + 1]
    return None


UT = os.path.abspath(os.path.expanduser(_arg("--ut") or HERE))
AAR_START = date(2026, 1, 1)
ICLOUD = os.path.join(HOME, "Library", "Mobile Documents", "com~apple~CloudDocs")
DELT = os.path.join(ICLOUD, "Claude-aret-2026")
MASKIN = hashlib.md5(socket.gethostname().encode("utf-8", "replace")).hexdigest()[:8]
FORMAT = "claude-aret-maskin-1"
DATA = os.path.join(UT, "data")
OUT = os.path.join(DATA, "stats.json")
OUT_PRIVAT = os.path.join(DATA, "prosjekter_privat.json")
NAVN = os.path.join(UT, "prosjektnavn.json")
MAL = os.path.join(HERE, "mal.html")
SIDE = os.path.join(UT, "Claude-aret-2026.html")
GIT_LISTE = os.path.join(DATA, "git_commits.json")

MAKS_PAUSE = 15 * 60        # pauser lengre enn dette er ikke arbeid
SAMTIDIG_PAUSE = 5 * 60     # en chat er «i gang» til det går mer enn fem minutter uten aktivitet
UKETIMER = 37.5             # full stilling
VIS_TOKENS = 5              # så mange prosjekter med flest tokens får vises med navn
VIS_CHATTER = 8             # så mange prosjekter med flest chatter får vises med navn (ordskyen)
ROMAN_ORD = 90000           # ord i en vanlig roman

TAKK = re.compile(r"\b(takk|thanks|thank you|thx)\b", re.I)
BEKLAGER = re.compile(r"\b(beklager|unnskyld|sorry)\b", re.I)
HELT_RETT = re.compile(r"helt rett|absolutely right", re.I)

KODE = {".html": "HTML", ".htm": "HTML", ".tsx": "TypeScript", ".ts": "TypeScript", ".js": "JavaScript",
        ".jsx": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript", ".py": "Python", ".swift": "Swift",
        ".css": "CSS", ".scss": "CSS", ".liquid": "Liquid", ".sh": "Shell", ".astro": "Astro", ".sql": "SQL",
        ".vue": "Vue", ".go": "Go", ".rs": "Rust", ".kt": "Kotlin", ".java": "Java", ".rb": "Ruby",
        ".php": "PHP", ".c": "C", ".h": "C", ".cpp": "C++", ".m": "Objective-C", ".glsl": "GLSL", ".svg": "SVG"}


def tid(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


def lokal(s):
    t = tid(s)
    return t.astimezone(OSLO) if t else None


def nye_linjer(old, new):
    """Linjer i new som ikke fantes i old (nye eller endrede linjer)."""
    a = collections.Counter((old or "").splitlines())
    b = collections.Counter((new or "").splitlines())
    return sum((b - a).values())


def er_menneske(o):
    if o.get("isMeta") or o.get("isSidechain"):
        return False
    org = o.get("origin") or {}
    if o.get("promptSource") == "system" or (org and org.get("kind") != "human"):
        return False
    c = (o.get("message") or {}).get("content")
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
            return False
        txt = "\n".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    elif isinstance(c, str):
        txt = c
    else:
        return False
    s = txt.strip()
    if not s or "[Request interrupted by user" in s:
        return False
    if s.startswith("<") or s.startswith("Caveat:") or "<command-name>" in s \
            or s.startswith("This session is being continued"):
        return False
    return True


def mappenokkel(path):
    d = os.path.relpath(path, PROJ).split(os.sep)[0]
    return d.split("--claude-worktrees-")[0]


def prosjektrot(cwd):
    if not cwd:
        return None
    cwd = re.sub(r"/\.claude/worktrees/[^/]+.*$", "", cwd).rstrip("/")
    if "/scratch" in cwd or cwd.startswith("/private/tmp") or cwd.startswith("/tmp") or cwd == HOME:
        return None
    return cwd


def scan(path):
    sub = "/subagents/" in path
    r = {"sub": sub, "fil": os.path.basename(path), "key": mappenokkel(path), "cwd": None, "prompts": [], "asst": {}, "tools": {},
         "events": [], "text_blocks": 0, "text_chars": 0, "ptxt": {}, "svar": {}, "nett": {}}
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return r
    with fh:
        for line in fh:
            if '"type":"user"' not in line and '"type":"assistant"' not in line:
                continue
            try:
                o = json.loads(line)
            except Exception:
                continue
            ts = o.get("timestamp")
            if not ts:
                continue
            if o.get("cwd") and not r["cwd"]:
                r["cwd"] = o["cwd"]
            msg = o.get("message") or {}
            if o["type"] == "user":
                if not sub and er_menneske(o):
                    r["prompts"].append((o.get("uuid") or ts, ts))
                    c = msg.get("content")
                    t = c if isinstance(c, str) else "\n".join(
                        b.get("text", "") for b in c or [] if isinstance(b, dict) and b.get("type") == "text")
                    r["ptxt"][o.get("uuid") or ts] = (ts, len(t.split()), bool(TAKK.search(t)))
                    r["events"].append((ts, "h", o.get("uuid")))
                else:
                    r["events"].append((ts, "t", o.get("uuid")))
            else:
                mid = msg.get("id") or o.get("uuid")
                u = msg.get("usage") or {}
                rec = [msg.get("model"), u.get("input_tokens", 0) or 0, u.get("output_tokens", 0) or 0,
                       u.get("cache_read_input_tokens", 0) or 0, u.get("cache_creation_input_tokens", 0) or 0, ts]
                cur = r["asst"].get(mid)
                if cur is None:
                    r["asst"][mid] = rec
                else:
                    cur[2] = max(cur[2], rec[2])
                r["events"].append((ts, "a", mid))
                for b in msg.get("content") or []:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "text" and not sub:
                        t = b.get("text", "")
                        r["text_blocks"] += 1
                        r["text_chars"] += len(t)
                        r["svar"][(mid, hashlib.md5(t.encode("utf-8", "replace")).hexdigest())] = (ts, len(t.split()), bool(BEKLAGER.search(t)), bool(HELT_RETT.search(t)))
                    elif b.get("type") == "tool_use":
                        name = b.get("name", "?")
                        inp = b.get("input") or {}
                        ext, lines = None, 0
                        if name in ("Edit", "Write", "MultiEdit"):
                            ext = os.path.splitext(inp.get("file_path") or "")[1].lower()
                            if name == "Write":
                                lines = (inp.get("content") or "").count("\n") + 1
                            elif name == "Edit":
                                lines = nye_linjer(inp.get("old_string"), inp.get("new_string"))
                            else:
                                lines = sum(nye_linjer(e.get("old_string"), e.get("new_string")) for e in inp.get("edits") or [])
                        r["tools"].setdefault(b.get("id") or ts, (name, ext, lines))
                        if name in ("WebSearch", "WebFetch") or "Claude_Browser" in name or "claude-in-chrome" in name:
                            acts = inp.get("actions") if "browser_batch" in name else [{"name": name, "input": inp}]
                            bilder = sum(1 for a in acts or [] if isinstance(a, dict)
                                         and (a.get("input") or {}).get("action") in ("screenshot", "zoom"))
                            r["nett"].setdefault(b.get("id") or ts, (ts, name, bilder))
    r["events"].sort()
    return r


def git_stats():
    """Commits med Claude som medforfatter i 2026, i repoene under hjemmemappen."""
    repos = []
    skip = {"Library", "node_modules", ".Trash", "Applications", "Pictures", "Music", "Movies",
            "Pods", "DerivedData", "venv", ".venv", "dist", "build"}
    for root, dirs, files in os.walk(HOME):
        depth = root[len(HOME):].count(os.sep)
        if ".git" in dirs or ".git" in files:
            repos.append(root)
        dirs[:] = [d for d in dirs if d not in skip and not d.startswith(".") and depth < 5]
    per = {}
    for repo in repos:
        rid = hashlib.md5(os.path.basename(repo).encode("utf-8", "replace")).hexdigest()[:8]
        try:
            out = subprocess.run(
                ["git", "-C", repo, "log", "--all", "--since=2026-01-01", "-i",
                 "--grep=Co-Authored-By: Claude", "--numstat", "--format=@@%H"],
                capture_output=True, text=True, timeout=120).stdout
        except Exception:
            continue
        h = None
        for line in out.splitlines():
            if line.startswith("@@"):
                h = line[2:]
                if h in per:
                    h = None
                else:
                    per[h] = [0, 0, rid]
                continue
            parts = line.split("\t")
            if not h or len(parts) != 3 or parts[0] == "-":
                continue
            if re.search(r"(lock\.json|\.lock$|\.min\.(js|css)$|/dist/|/build/|\.map$|pnpm-lock)", parts[2]):
                continue
            per[h][0] += int(parts[0])
            if os.path.splitext(parts[2])[1].lower() in KODE:
                per[h][1] += int(parts[0])
    return per


def git_tall(per):
    return {"commits": len(per), "repoer": len({v[2] for v in per.values()}),
            "linjer_lagt_til": sum(v[0] for v in per.values()),
            "linjer_kode_lagt_til": sum(v[1] for v in per.values())}


def eksporter(res, per, fil):
    """Tallfilen for denne maskinen: tidspunkter, ID-er og antall. Ingen tekst fra samtalene."""
    chatter = []
    for r in res:
        d = dict(r)
        d["svar"] = {k[0] + "|" + k[1]: v for k, v in r["svar"].items()}
        chatter.append(d)
    data = {"format": FORMAT, "maskin": MASKIN, "home": HOME,
            "laget": datetime.now(OSLO).isoformat(timespec="seconds"), "chatter": chatter, "git": per}
    os.makedirs(os.path.dirname(fil) or ".", exist_ok=True)
    with gzip.open(fil, "wt", encoding="utf-8") as fh:
        json.dump(data, fh, separators=(",", ":"))


def importfiler():
    a = sys.argv
    fs = [a[i + 1] for i, x in enumerate(a) if x == "--importer" and i + 1 < len(a)]
    for mappe in (os.path.join(UT, "andre-maskiner"), DELT):
        fs += sorted(glob.glob(os.path.join(mappe, "*.json.gz")))
    sett, ut = set(), []
    for f in fs:
        f = os.path.abspath(os.path.expanduser(f))
        if f not in sett and os.path.exists(f):
            sett.add(f); ut.append(f)
    return ut


def importer(fil):
    """Leser tallfilen fra en annen maskin. Mapper under den andre hjemmemappen flyttes til denne."""
    with gzip.open(fil, "rt", encoding="utf-8") as fh:
        d = json.load(fh)
    if d.get("format") != FORMAT or d.get("maskin") == MASKIN:
        return None
    hjem = (d.get("home") or "").rstrip("/")
    for r in d["chatter"]:
        c = r.get("cwd")
        if c and hjem and (c == hjem or c.startswith(hjem + "/")):
            r["cwd"] = HOME + c[len(hjem):]
        r["svar"] = {tuple(k.rsplit("|", 1)): v for k, v in r["svar"].items()}
    return d


def les_navn():
    if not os.path.exists(NAVN):
        return {"navn": "", "vis": {}}
    return json.load(open(NAVN, encoding="utf-8"))


def bygg_side(stats):
    html = open(MAL, encoding="utf-8").read()
    blob = json.dumps(stats, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    open(SIDE, "w", encoding="utf-8").write(html.replace("__DATA__", blob))
    print("Skrev " + SIDE, file=sys.stderr)


def main():
    if "--bare-side" in sys.argv:
        bygg_side(json.load(open(OUT, encoding="utf-8")))
        return
    uten_git = "--uten-git" in sys.argv
    cfg = les_navn()
    vis = cfg.get("vis", {})

    files = sorted(os.path.join(r, f) for r, _, fs in os.walk(PROJ) for f in fs if f.endswith(".jsonl"))
    print(f"{len(files)} filer", file=sys.stderr)
    with Pool(max(2, (os.cpu_count() or 4) - 1)) as pool:
        res = pool.map(scan, files, chunksize=4)

    if "--eksport" in sys.argv:
        fil = _arg("--eksport") or os.path.join(DELT if os.path.isdir(ICLOUD) else os.path.join(HOME, "Desktop"),
                                               "maskin-" + MASKIN + ".json.gz")
        fil = os.path.abspath(os.path.expanduser(fil))
        eksporter(res, git_stats(), fil)
        print(json.dumps({"tallfil": fil, "chatter": len(res), "maskin": MASKIN}, ensure_ascii=False))
        return

    # Tallfiler fra andre maskiner
    per_git_andre = {}
    kjente = {r["fil"] for r in res}
    for f in importfiler():
        try:
            d = importer(f)
        except Exception as e:
            print(f"Kunne ikke lese {f}: {e}", file=sys.stderr)
            continue
        if d:
            # En chat som finnes på begge maskinene (kopiert eller synket), telles én gang.
            nye = [r for r in d["chatter"] if r.get("fil") not in kjente]
            kjente |= {r.get("fil") for r in nye}
            d["chatter"] = nye
            res += nye
            per_git_andre.update(d.get("git") or {})
            print(f"Tok med {len(d['chatter'])} filer fra en annen maskin ({os.path.basename(f)})", file=sys.stderr)

    # Bare hele dager: til og med i går.
    i_dag = datetime.now(OSLO).date()
    slutt = datetime.combine(i_dag, datetime.min.time(), OSLO)

    def innenfor(ts):
        t = lokal(ts)
        return t is not None and t < slutt and t.date() >= AAR_START

    for r in res:
        r["events"] = [e for e in r["events"] if innenfor(e[0])]
        r["prompts"] = [p for p in r["prompts"] if innenfor(p[1])]
        r["asst"] = {k: v for k, v in r["asst"].items() if innenfor(v[5])}
        for f in ("ptxt", "svar", "nett"):
            r[f] = {k: v for k, v in r[f].items() if innenfor(v[0])}

    # prosjekt per mappe i ~/.claude/projects, navngitt etter hovedchattenes mappe
    key_cwd = collections.defaultdict(collections.Counter)
    for r in res:
        if r["cwd"]:
            key_cwd[r["key"]][re.sub(r"/\.claude/worktrees/[^/]+.*$", "", r["cwd"])] += 1 if not r["sub"] else .001
    key_rot = {k: prosjektrot(c.most_common(1)[0][0]) for k, c in key_cwd.items()}

    prompts, asst, tools = {}, {}, {}
    ptxt, svar, nett = {}, {}, {}
    text_blocks = text_chars = 0
    agenter = 0
    proj = collections.defaultdict(lambda: {"chatter": 0, "agenter": 0, "tokens": 0, "aktiv_sek": 0.0})
    claude_hour = collections.Counter()
    claude_day = collections.Counter()
    seen_gap = set()
    aktiv_main = aktiv_sub = 0.0
    chat_iv, agent_iv = [], []
    first_ts = last_ts = None
    for idx, r in enumerate(res):
        rot = key_rot.get(r["key"])
        ev = r["events"]
        if not ev:
            continue
        har_svar = any(e[1] == "a" for e in ev)
        if r["sub"]:
            if har_svar:
                agenter += 1
                if rot:
                    proj[rot]["agenter"] += 1
        elif har_svar or r["prompts"]:
            if rot:
                proj[rot]["chatter"] += 1
        first_ts = min(first_ts or ev[0][0], ev[0][0])
        last_ts = max(last_ts or ev[-1][0], ev[-1][0])
        for p in r["prompts"]:
            prompts.setdefault(p[0], p)
        for k, v in r["asst"].items():
            if k not in asst:
                asst[k] = v
                if rot:
                    proj[rot]["tokens"] += v[1] + v[2] + v[3] + v[4]
        for k, v in r["tools"].items():
            tools.setdefault(k, v)
        for f, dst in (("ptxt", ptxt), ("svar", svar), ("nett", nett)):
            for k, v in r[f].items():
                dst.setdefault(k, v)
        text_blocks += r["text_blocks"]; text_chars += r["text_chars"]
        aktive = [t.timestamp() for t in (tid(e[0]) for e in ev if e[1] != "h") if t is not None]
        if aktive:
            iv = agent_iv if r["sub"] else chat_iv
            a = b = aktive[0]
            for t in aktive[1:]:
                if t - b > SAMTIDIG_PAUSE:
                    iv.append((a, b)); a = t
                b = t
            iv.append((a, b))
        prev = tid(ev[0][0])
        for ts, kind, key in ev[1:]:
            t = tid(ts)
            if t is None or prev is None:
                prev = t; continue
            gap = (t - prev).total_seconds()
            if kind != "h" and gap > 0 and (ts, key) not in seen_gap:
                seen_gap.add((ts, key))
                g = min(gap, MAKS_PAUSE)
                lp = prev.astimezone(OSLO)
                claude_hour[lp.hour] += g
                claude_day[lp.date()] += g
                if r["sub"]:
                    aktiv_sub += g
                else:
                    aktiv_main += g
                if rot:
                    proj[rot]["aktiv_sek"] += g
            prev = t

    start = lokal(first_ts).date()
    siste = (slutt - timedelta(days=1)).date()
    dager = (siste - start).days + 1

    # --- meldinger per time og dag ---
    user_hour, user_day = collections.Counter(), collections.Counter()
    for _, ts in prompts.values():
        d = lokal(ts)
        user_hour[d.hour] += 1; user_day[d.date()] += 1
    per_dag = [user_day.get(start + timedelta(days=i), 0) for i in range(dager)]
    claude_per_dag = [round(claude_day.get(start + timedelta(days=i), 0) / 3600, 1) for i in range(dager)]
    streak = best = 0; best_end = None
    for i, v in enumerate(per_dag):
        streak = streak + 1 if v else 0
        if streak > best:
            best, best_end = streak, start + timedelta(days=i)
    topp_i = max(range(dager), key=lambda i: per_dag[i])

    # --- samtidighet ---
    def flest_samtidig(iv):
        ev = sorted([(a, 1) for a, _ in iv] + [(b, -1) for _, b in iv], key=lambda x: (x[0], -x[1]))
        n = best = 0; når = None
        for t, d in ev:
            n += d
            if n > best:
                best, når = n, t
        return best, (datetime.fromtimestamp(når, OSLO).isoformat(timespec="minutes") if når else None)

    maks_chat, maks_chat_tid = flest_samtidig(chat_iv)
    maks_agent, _ = flest_samtidig(agent_iv)

    # --- tokens og modeller ---
    tok = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
    mod = collections.Counter()

    def pent_navn(m):
        m = re.sub(r"-\d{8}$", "", m.replace("claude-", "").replace("[1m]", ""))
        p = m.split("-")
        return p[0].capitalize() + " " + ".".join(p[1:])

    for model, i, o, cr, cw, ts in asst.values():
        tok["input"] += i; tok["output"] += o; tok["cache_read"] += cr; tok["cache_write"] += cw
        if model and not model.startswith("<"):
            mod[pent_navn(model)] += 1
    tok_total = sum(tok.values())
    msum = sum(mod.values()) or 1
    topp_mod = mod.most_common(5)
    andre = msum - sum(v for _, v in topp_mod)
    modeller = [[k, round(100 * v / msum, 1)] for k, v in topp_mod]
    if andre:
        modeller.append([f"{len(mod) - len(topp_mod)} andre", round(100 * andre / msum, 1)])

    # --- kode ---
    linjer_alt = linjer_kode = 0
    sprak = collections.Counter()
    for name, ext, lines in tools.values():
        if name in ("Edit", "Write", "MultiEdit"):
            linjer_alt += lines
            if ext in KODE:
                linjer_kode += lines
                sprak[KODE[ext]] += lines

    if uten_git and os.path.exists(GIT_LISTE):
        per_git = json.load(open(GIT_LISTE))
    else:
        per_git = git_stats()
        os.makedirs(DATA, exist_ok=True)
        json.dump(per_git, open(GIT_LISTE, "w"))
    git = git_tall({**per_git_andre, **per_git})

    # --- prosjekter ---
    rows = []
    for rot, v in proj.items():
        if not v["chatter"]:
            continue
        rel = os.path.relpath(rot, HOME)
        rows.append({"mappe": rel, "visningsnavn": vis.get(rel), "chatter": v["chatter"], "agenter": v["agenter"],
                     "tokens": v["tokens"], "aktive_timer": round(v["aktiv_sek"] / 3600, 1)})
    rows.sort(key=lambda x: -x["tokens"])
    samlet = collections.defaultdict(lambda: {"chatter": 0, "tokens": 0, "aktive_timer": 0.0})
    skjult = {"prosjekter": 0, "chatter": 0, "tokens": 0, "aktive_timer": 0.0}
    for x in rows:
        if x["visningsnavn"]:
            s = samlet[x["visningsnavn"]]
            s["chatter"] += x["chatter"]; s["tokens"] += x["tokens"]; s["aktive_timer"] += x["aktive_timer"]
        else:
            skjult["prosjekter"] += 1; skjult["chatter"] += x["chatter"]; skjult["tokens"] += x["tokens"]
            skjult["aktive_timer"] += x["aktive_timer"]
    grupper = [{"navn": k, "chatter": v["chatter"], "tokens": v["tokens"], "aktive_timer": round(v["aktive_timer"])}
               for k, v in samlet.items()]
    # Et prosjekt med visningsnavn telles som ett prosjekt, selv om det er flere mapper.
    antall_prosjekter = len(grupper) + skjult["prosjekter"]
    # Bare de største får navn. Resten havner i «andre», sammen med prosjektene uten navn.
    vis_navn = {g["navn"] for g in sorted(grupper, key=lambda x: -x["tokens"])[:VIS_TOKENS]}
    vis_navn |= {g["navn"] for g in sorted(grupper, key=lambda x: (-x["chatter"], -x["tokens"]))[:VIS_CHATTER]}
    navngitte = sorted((g for g in grupper if g["navn"] in vis_navn), key=lambda x: -x["tokens"])
    resten = {"prosjekter": antall_prosjekter - len(navngitte), "chatter": skjult["chatter"],
             "tokens": skjult["tokens"], "aktive_timer": skjult["aktive_timer"]}
    for g in grupper:
        if g["navn"] not in vis_navn:
            resten["chatter"] += g["chatter"]; resten["tokens"] += g["tokens"]; resten["aktive_timer"] += g["aktive_timer"]
    resten["aktive_timer"] = round(resten["aktive_timer"])
    # Chatter per prosjekt, for statistikken i ordskyen.
    per_prosjekt = sorted([g["chatter"] for g in grupper] + [x["chatter"] for x in rows if not x["visningsnavn"]])
    k = len(per_prosjekt)
    median = (per_prosjekt[(k - 1) // 2] + per_prosjekt[k // 2]) / 2 if k else 0

    aktiv_tot = (aktiv_main + aktiv_sub) / 3600
    full_stilling = dager / 7 * UKETIMER

    stats = {
        "navn": cfg.get("navn", ""),
        "periode": {"fra": start.isoformat(), "til": siste.isoformat(), "dager": dager},
        "meldinger": {"du": len(prompts), "claude_svar": text_blocks, "claude_steg": len(asst)},
        "tokens": {"totalt": tok_total, "skrevet": tok["output"], "lest": tok_total - tok["output"], **tok},
        "kode": {"linjer_kode": linjer_kode, "linjer_alt": linjer_alt,
                 "sprak": [[k, v] for k, v in sprak.most_common(6)],
                 "git_commits": git["commits"], "git_repoer": git["repoer"],
                 "git_linjer_lagt_til": git["linjer_lagt_til"], "git_linjer_kode": git["linjer_kode_lagt_til"]},
        "agenter": {"totalt": agenter,
                    "maks_samtidige_chatter": maks_chat, "maks_samtidige_chatter_tid": maks_chat_tid,
                    "maks_samtidige_agenter": maks_agent},
        "modeller": {"andel": modeller, "antall": len(mod)},
        "dognet": {"du": [user_hour.get(h, 0) for h in range(24)],
                   "claude_timer": [round(claude_hour.get(h, 0) / 3600, 1) for h in range(24)]},
        "arbeidstid": {"claude_timer": round(aktiv_tot), "i_chatter": round(aktiv_main / 3600),
                       "i_agenter": round(aktiv_sub / 3600), "full_stilling_timer": round(full_stilling),
                       "andel_av_full_stilling": round(100 * aktiv_tot / full_stilling) if full_stilling else 0,
                       "maks_pause_min": MAKS_PAUSE // 60, "uketimer": UKETIMER},
        "dager": {"med_meldinger": sum(1 for v in per_dag if v), "lengste_rekke": best,
                  "lengste_rekke_slutt": best_end.isoformat() if best_end else None,
                  "travleste": {"dato": (start + timedelta(days=topp_i)).isoformat(), "meldinger": per_dag[topp_i]},
                  "meldinger_per_dag": per_dag, "claude_timer_per_dag": claude_per_dag},
        "prosjekter": {"antall": antall_prosjekter, "chatter": sum(per_prosjekt),
                       "median_chatter": median, "med_en_chat": sum(1 for v in per_prosjekt if v == 1),
                       "navngitte": navngitte, "andre": resten},
        "fakta": {"ord_du": sum(v[1] for v in ptxt.values()), "ord_claude": sum(v[1] for v in svar.values()),
                  "roman_ord": ROMAN_ORD,
                  "takk": sum(1 for v in ptxt.values() if v[2]),
                  "beklager": sum(1 for v in svar.values() if v[2]),
                  "helt_rett": sum(1 for v in svar.values() if v[3]),
                  "websok": sum(1 for v in nett.values() if v[1] == "WebSearch"),
                  "nettsider": sum(1 for v in nett.values() if v[1] == "WebFetch"),
                  "nettleser": sum(1 for v in nett.values() if v[1] not in ("WebSearch", "WebFetch")),
                  "skjermbilder": sum(v[2] for v in nett.values())},
    }
    os.makedirs(DATA, exist_ok=True)
    json.dump(stats, open(OUT, "w"), ensure_ascii=False, indent=1)
    json.dump({"prosjekter": rows}, open(OUT_PRIVAT, "w"), ensure_ascii=False, indent=1)

    if os.path.exists(MAL):
        bygg_side(stats)
    s = dict(stats); s["dager"] = {k: v for k, v in stats["dager"].items() if "per_dag" not in k}
    print(json.dumps(s, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
