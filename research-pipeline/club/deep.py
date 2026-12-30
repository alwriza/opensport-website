"""Second pass over one match: transitions and the moments around losses, goals and regains.

    python3 club/deep.py --run out/m1 --rep rep/m1 --ours-team 0 --halves 0-2130,2915-5130 \
        --ours-name Кызылжар --opp-name Жайык --goals 3330:ours,3660:opp

Reads the tracking output and rep/<m>/turnovers.csv (from analyze.py); writes rep/<m>/deep.json and
rep/<m>/deep.md (Russian tables for the report). Everything per team, positions in metres, attack
to the right for the team in question.

1. Rest defence: at each of our losses, our outfield players behind the ball (closer to our goal)
   and their players between the ball and our goal; dangerous losses vs the rest.
2. Counter-press: distance from the ball to the nearest player of the team that just lost it,
   1, 3 and 5 s after the loss.
3. Transition speed: after a regain, how often and how fast the team reaches the final third.
4. Possession spells: length and how many reach the final third.
5. After goals: possession, block height and pressure in the 5 minutes after each goal.
6. Where the losses are: thirds x channels, all and dangerous.
"""

from __future__ import annotations

import argparse
import json
import os

import numpy as np
import pandas as pd

from analyze import (BOX_X, BOX_Y0, BOX_Y1, L, PLAYER, REFEREE, W, load, orient, periods,
                     play_mask, possession, r1, shape)

AFTER_S = 5 * 60


def players_at(players: pd.DataFrame, t: float) -> pd.DataFrame:
    """Players on the sampled frame nearest to t (within 0.3 s)."""
    ts = players.t.values
    i = np.searchsorted(ts, t)
    cand = [ts[j] for j in (i - 1, i) if 0 <= j < len(ts)]
    if not cand:
        return players.iloc[0:0]
    best = min(cand, key=lambda v: abs(v - t))
    return players[players.t == best] if abs(best - t) <= 0.3 else players.iloc[0:0]


def ball_at(poss: pd.DataFrame, t: float):
    r = poss[(poss.t >= t - 0.3) & (poss.t <= t + 0.3)].dropna(subset=["ball_px"])
    return None if r.empty else r.iloc[(r.t - t).abs().argmin()]


def rest_defence(to: pd.DataFrame, players: pd.DataFrame, poss: pd.DataFrame, team: int) -> pd.DataFrame:
    """At each loss of `team`: its outfield players behind the ball and opponents goal-side of it."""
    rows = []
    for _, r in to[to.lost_by == team].iterrows():
        p = players_at(players, r.t)
        if p.empty or pd.isna(r.ball_px):
            continue
        sign = 1 if team == ours_g else -1  # our x grows towards their goal; theirs the other way
        mine = p[(p.team == team) & (p.cls == PLAYER)]
        theirs = p[(p.team != team) & (p.cls == PLAYER)]
        bx = r.ball_px
        rows.append({"t": r.t, "dangerous": bool(r.get("dangerous", False)),
                     "behind": int((sign * (mine.px - bx) < 0).sum()),
                     "their_goal_side": int((sign * (theirs.px - bx) < 0).sum()),
                     "visible_mine": len(mine)})
    return pd.DataFrame(rows)


def counter_press(to: pd.DataFrame, players: pd.DataFrame, poss: pd.DataFrame, team: int) -> dict:
    """Nearest player of `team` to the ball 1/3/5 s after `team` lost it."""
    out = {}
    for dt in (1, 3, 5):
        d = []
        for _, r in to[to.lost_by == team].iterrows():
            b = ball_at(poss, r.t + dt)
            p = players_at(players, r.t + dt)
            if b is None or p.empty:
                continue
            m = p[(p.team == team) & (p.cls == PLAYER)]
            if m.empty:
                continue
            d.append(float(np.hypot(m.px - b.ball_px, m.py - b.ball_py).min()))
        out[f"{dt}s"] = r1(np.median(d)) if d else None
        out[f"{dt}s_within_5m_pct"] = r1(100 * np.mean(np.array(d) <= 5)) if d else None
    return out


def transitions(to: pd.DataFrame, poss: pd.DataFrame, team: int, ours: int) -> dict:
    """After each regain by `team` outside the final third: does it reach the final third with the ball
    within 15 s, how fast. (Regains already in the final third would count as instant.)"""
    times, n = [], 0
    for _, r in to[to.won_by == team].iterrows():
        x0 = r.ball_px if team == ours else L - r.ball_px
        if pd.isna(x0) or x0 > 80:
            continue
        n += 1
        s = poss[(poss.t > r.t) & (poss.t <= r.t + 15)]
        s = s[s.team_on_ball == team]
        x = s.ball_px if team == ours else L - s.ball_px
        hit = s.t[x > 80]
        if len(hit):
            times.append(float(hit.iloc[0] - r.t))
    return {"regains": n, "to_final_third_in_15s_pct": r1(100 * len(times) / n) if n else None,
            "median_s_to_final_third": r1(np.median(times)) if times else None,
            "within_8s_pct": r1(100 * np.mean(np.array(times) <= 8)) if times else None}


def spells(poss: pd.DataFrame, team: int, ours: int) -> dict:
    s = poss.dropna(subset=["team_on_ball"])
    run = (s.team_on_ball != s.team_on_ball.shift()).cumsum()
    g = s.groupby(run)
    d = pd.DataFrame({"team": g.team_on_ball.first(), "dur": g.t.max() - g.t.min() + 0.2,
                      "max_x": g.ball_px.max(), "min_x": g.ball_px.min()})
    d = d[d.team == team]
    reach = (d.max_x > 80) if team == ours else (d.min_x < 40)
    return {"spells": int(len(d)), "median_s": r1(d.dur.median()), "over_10s_pct": r1(100 * (d.dur > 10).mean()),
            "reached_final_third_pct": r1(100 * reach.mean())}


def after_goals(goals, poss, sh, players, ours) -> list[dict]:
    out = []
    for t, who in goals:
        w = poss[(poss.t > t) & (poss.t <= t + AFTER_S)]
        s = sh[(sh.t > t) & (sh.t <= t + AFTER_S)]
        held = w.team_on_ball.dropna()
        out.append({"t": t, "scorer": who, "frames": int(len(w)),
                    "ours_possession_pct": r1(100 * (held == ours).mean()) if len(held) else None,
                    "ours_block_without_ball_m": r1(s[(s.team == ours) & (s.team_on_ball == 1 - ours)].height.mean()),
                    "ball_x_mean": r1(w.ball_px.mean())})
    return out


def zones(to: pd.DataFrame, team: int) -> pd.DataFrame:
    d = to[to.lost_by == team].dropna(subset=["ball_px"])
    third = pd.cut(d.ball_px, [-np.inf, 40, 80, np.inf], labels=["своя треть", "середина", "чужая треть"])
    chan = pd.cut(d.ball_py, [-np.inf, W / 3, 2 * W / 3, np.inf], labels=["левый", "центр", "правый"])
    allc = pd.crosstab(third, chan)
    dang = pd.crosstab(third[d.dangerous], chan[d.dangerous]) if "dangerous" in d else None
    return allc, dang


def md_table(df: pd.DataFrame, corner: str) -> str:
    cols = list(df.columns)
    out = [f"| {corner} | " + " | ".join(str(c) for c in cols) + " |", "|---" * (len(cols) + 1) + "|"]
    for idx, row in df.iterrows():
        out.append(f"| {idx} | " + " | ".join(str(int(v)) for v in row.values) + " |")
    return "\n".join(out)


def main() -> None:
    global ours_g
    a = argparse.ArgumentParser()
    a.add_argument("--run", required=True)
    a.add_argument("--rep", required=True)
    a.add_argument("--ours-team", type=int, required=True)
    a.add_argument("--halves", required=True)
    a.add_argument("--ours-name", default="Кызылжар")
    a.add_argument("--opp-name", required=True)
    a.add_argument("--goals", default="", help="video seconds:ours|opp, comma separated")
    args = a.parse_args()
    ours = ours_g = args.ours_team
    opp = 1 - ours
    names = {ours: args.ours_name, opp: args.opp_name}

    det, frames, _ = load(args.run)
    frames = frames.copy()
    off = ~(frames.ball_px.between(-3, L + 3) & frames.ball_py.between(-3, W + 3))
    frames.loc[off, ["ball_px", "ball_py"]] = np.nan
    frames["play"] = play_mask(frames).values
    play_t = set(frames.t[frames.play])
    det = det[det.t.isin(play_t) & det.px.between(-3, L + 3) & det.py.between(-3, W + 3)]
    players = det[(det.cls != REFEREE) & (det.team >= 0)]
    halves = [tuple(float(v) for v in h.split("-")) for h in args.halves.split(",")]
    spans = periods(players, ours, halves)
    players = orient(players, "px", "py", spans).sort_values("t")
    frames = orient(frames[frames.t.isin(play_t)], "ball_px", "ball_py", spans)
    poss = possession(frames, players, ours)
    sh = shape(players, poss, ours)
    to = pd.read_csv(os.path.join(args.rep, "turnovers.csv"))

    res: dict = {}
    for team in (ours, opp):
        rd = rest_defence(to, players, poss, team)
        block = {"counter_press_nearest_m": counter_press(to, players, poss, team),
                 "transition_after_regain": transitions(to, poss, team, ours),
                 "possession_spells": spells(poss, team, ours)}
        if team == ours and len(rd):
            full = rd[rd.visible_mine >= 6]
            block["rest_defence"] = {
                "losses_with_6plus_visible": int(len(full)),
                "behind_ball_dangerous": r1(full[full.dangerous].behind.mean()),
                "behind_ball_safe": r1(full[~full.dangerous].behind.mean()),
                "their_goal_side_dangerous": r1(full[full.dangerous].their_goal_side.mean()),
                "their_goal_side_safe": r1(full[~full.dangerous].their_goal_side.mean()),
            }
        res[names[team]] = block
    goals = [(float(g.split(":")[0]), g.split(":")[1]) for g in args.goals.split(",") if g]
    res["after_goals"] = after_goals(goals, poss, sh, players, ours)
    base = sh[(sh.team == ours) & (sh.team_on_ball == opp)].height.mean()
    held = poss.team_on_ball.dropna()
    res["match_baseline"] = {"ours_possession_pct": r1(100 * (held == ours).mean()),
                             "ours_block_without_ball_m": r1(base)}
    allc, dang = zones(to, ours)
    res["loss_zones"] = {name: {str(third): {str(ch): int(v) for ch, v in row.items()} for third, row in df.iterrows()}
                         for name, df in (("all", allc), ("dangerous", dang)) if df is not None}

    with open(os.path.join(args.rep, "deep.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)

    o, t_ = res[names[ours]], res[names[opp]]
    lines = [f"**Переходы и потери ({names[ours]} – {names[opp]})**", "",
             f"| Показатель | {names[ours]} | {names[opp]} |", "|---|---|---|"]
    def row(label, f):
        lines.append(f"| {label} | {f(o)} | {f(t_)} |")
    row("Ближайший игрок к мячу через 1 с после своей потери, м (медиана)", lambda b: b["counter_press_nearest_m"]["1s"])
    row("… через 3 с, м", lambda b: b["counter_press_nearest_m"]["3s"])
    row("… через 5 с, м", lambda b: b["counter_press_nearest_m"]["5s"])
    row("Через 3 с после потери свой игрок ближе 5 м к мячу, %", lambda b: b["counter_press_nearest_m"]["3s_within_5m_pct"])
    row("После отбора вне финальной трети дошли до неё за 15 с, %", lambda b: b["transition_after_regain"]["to_final_third_in_15s_pct"])
    row("… медиана времени до финальной трети, с", lambda b: b["transition_after_regain"]["median_s_to_final_third"])
    row("… из них быстрее 8 с, %", lambda b: b["transition_after_regain"]["within_8s_pct"])
    row("Владений (отрезков с мячом)", lambda b: b["possession_spells"]["spells"])
    row("Длина владения, с (медиана)", lambda b: b["possession_spells"]["median_s"])
    row("Владений дольше 10 с, %", lambda b: b["possession_spells"]["over_10s_pct"])
    row("Владений, дошедших до финальной трети, %", lambda b: b["possession_spells"]["reached_final_third_pct"])
    if "rest_defence" in o:
        rd = o["rest_defence"]
        lines += ["", f"**Страховка в момент потери ({names[ours]}, {rd['losses_with_6plus_visible']} потерь, где в кадре видно 6+ наших полевых)**", "",
                  "| | Опасные потери | Остальные потери |", "|---|---|---|",
                  f"| Наших полевых позади мяча | {rd['behind_ball_dangerous']} | {rd['behind_ball_safe']} |",
                  f"| Их игроков между мячом и нашими воротами | {rd['their_goal_side_dangerous']} | {rd['their_goal_side_safe']} |"]
    if res["after_goals"]:
        b = res["match_baseline"]
        lines += ["", "**5 минут после гола**", "",
                  "| Гол (время видео) | Чей | Владение Кызылжара, % | Высота нашего блока без мяча, м | Мяч по длине, м |", "|---|---|---|---|---|"]
        for g in res["after_goals"]:
            lines.append(f"| {int(g['t'] // 60)}:{int(g['t'] % 60):02d} | {'наш' if g['scorer'] == 'ours' else 'их'} | "
                         f"{g['ours_possession_pct']} | {g['ours_block_without_ball_m']} | {g['ball_x_mean']} |")
        lines.append(f"| весь матч | | {b['ours_possession_pct']} | {b['ours_block_without_ball_m']} | |")
    if len(allc):
        lines += ["", f"**Где {names[ours]} теряет мяч (все потери)**", "", md_table(allc, "Зона \\ фланг")]
    if dang is not None and len(dang):
        lines += ["", "**… из них опасные**", "", md_table(dang, "Зона \\ фланг")]
    with open(os.path.join(args.rep, "deep.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(json.dumps(res, ensure_ascii=False))


ours_g = 0

if __name__ == "__main__":
    main()
