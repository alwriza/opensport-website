"""Team analytics for the club report from club/track.py output (+ T-DEED events).

    python3 club/analyze.py --run out/m1 --out report/m1 --ours-team 0 [--events out/m1/events.json]
        [--ours-name Кызылжар --opp-name Жайык] [--kickoffs 977,4728] [--hsr-kmh 19.8]

Everything is per team, never per player: players are tracked only while they are on screen,
so identities break. Coordinates are metres on a 120 x 70 pitch, turned so that our team always
attacks to the right (x grows towards the opponent's goal); y = 0 is the touchline on our left
as we attack (the far touchline of the camera view when we attack to its right).

Writes <out>/summary.json (every number the report quotes), <out>/moments.json (moments worth
a look, with video and match time), CSVs and figures <out>/*.png.
"""

from __future__ import annotations

import argparse
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from mplsoccer import Pitch  # noqa: E402

PLAYER, GOALKEEPER, REFEREE = 2, 1, 3
L, W = 120.0, 70.0
BOX_X, BOX_Y0, BOX_Y1 = 16.5, 14.85, 55.15
NEAR_BALL_M = 2.5          # a player this close to the ball is on it
MIN_VISIBLE = 4            # players of a team on a frame to count its shape at all
WHOLE_TEAM = 8             # ... to read its whole formation
PLAY_MIN_PEOPLE = 8        # frames with fewer people visible are not open play
WINDOW_MIN = 5
DANGER_S = 15              # a loss is dangerous if they reach our box or shoot within this
EVENT_CONF = 0.3
TDEED_FPS = 25.0
OURS_C, OPP_C = "#d7263d", "#1b98e0"
PITCH_KW = dict(pitch_type="custom", pitch_length=L, pitch_width=W, pitch_color="#22312b", line_color="#efefef")


def vy(y):
    """mplsoccer draws y upwards; our y = 0 (the left touchline as we attack) goes on top."""
    return W - y


def load(run: str) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    det = pd.read_parquet(os.path.join(run, "detections.parquet"))
    frames = pd.read_parquet(os.path.join(run, "frames.parquet"))
    with open(os.path.join(run, "meta.json")) as f:
        meta = json.load(f)
    return det, frames, meta


def play_mask(frames: pd.DataFrame) -> pd.Series:
    """Open play: homography and enough people, smoothed over 20 s so short cut-aways stay in."""
    ok = frames["h00"].notna() & (frames["n_people"] >= PLAY_MIN_PEOPLE)
    return ok.astype(float).rolling(100, center=True, min_periods=1).mean() > 0.5


def periods(players: pd.DataFrame, ours: int) -> list[tuple[float, float, int]]:
    """Halves from the sides the teams defend: the sign of (our mean x - their mean x) over time.
    Returns [(t_start, t_end, sign)], sign +1 when we defend the right side (x must be flipped)."""
    per = players.groupby(["t", "team"]).px.mean().unstack().dropna()
    diff = (per[ours] - per[1 - ours]).rolling(240, center=True, min_periods=40).median().dropna()
    side = np.sign(diff)
    if side.empty:
        raise RuntimeError("no frames with both teams visible")
    change = side.ne(side.shift()).cumsum()
    runs = side.groupby(change).agg(["first", "size"])
    runs["t0"] = side.index.to_series().groupby(change.values).min().values
    runs["t1"] = side.index.to_series().groupby(change.values).max().values
    runs = runs[runs["size"] >= 300]  # a side held for ~1 minute of samples at least
    out: list[tuple[float, float, int]] = []
    for _, r in runs.iterrows():
        if out and out[-1][2] == r["first"]:
            out[-1] = (out[-1][0], r["t1"], out[-1][2])
        else:
            out.append((r["t0"], r["t1"], int(r["first"])))
    return out


def orient(df: pd.DataFrame, xcol: str, ycol: str, spans: list[tuple[float, float, int]]) -> pd.DataFrame:
    df = df.copy()
    df["period"] = 0
    for i, (t0, t1, sign) in enumerate(spans, start=1):
        m = (df.t >= t0) & (df.t <= t1)
        df.loc[m, "period"] = i
        if sign > 0:
            df.loc[m, xcol] = L - df.loc[m, xcol]
            df.loc[m, ycol] = W - df.loc[m, ycol]
    return df[df.period > 0]


def clock(t: float, kickoffs: list[float]) -> str:
    """'2т 12:34': half and time since its kick-off (video time before the first one)."""
    started = [k for k in kickoffs if k <= t]
    if not started:
        return f"видео {int(t // 60)}:{int(t % 60):02d}"
    s = t - started[-1]
    return f"{len(started)}т {int(s // 60)}:{int(s % 60):02d}"


def possession(frames: pd.DataFrame, players: pd.DataFrame, ours: int) -> pd.DataFrame:
    """Team on the ball per sampled frame: the side of the nearest player within NEAR_BALL_M;
    held until the other side touches it (ball in flight keeps the last team)."""
    f = frames[["t", "ball_px", "ball_py"]].dropna()
    m = players[["t", "px", "py", "team"]].merge(f, on="t")
    m["d"] = np.hypot(m.px - m.ball_px, m.py - m.ball_py)
    best = m[m.d <= NEAR_BALL_M].groupby(["t", "team"]).d.min().unstack()
    for team in (0, 1):
        if team not in best:
            best[team] = np.nan
    state = pd.Series(np.nan, index=frames.t.values)
    state.loc[best.index[best[ours].fillna(np.inf) < best[1 - ours].fillna(np.inf)]] = ours
    state.loc[best.index[best[1 - ours].fillna(np.inf) < best[ours].fillna(np.inf)]] = 1 - ours
    out = frames[["t", "period", "ball_px", "ball_py"]].copy()
    out["touch"] = state.values
    out["team_on_ball"] = state.ffill(limit=40).values  # 8 s at 5 fps
    return out


def shape(players: pd.DataFrame, poss: pd.DataFrame, ours: int) -> pd.DataFrame:
    """Per frame and team: block height (mean distance of outfield players from their own goal),
    width and length (10-90 percentile spread), last line (mean of the 4 deepest)."""
    p = players[players.cls == PLAYER]
    rows = []
    for (t, team), g in p.groupby(["t", "team"]):
        if len(g) < MIN_VISIBLE:
            continue
        depth = np.sort(g.px.values if team == ours else L - g.px.values)
        y = g.py.values
        rows.append({
            "t": t, "team": team, "n": len(g), "height": float(np.mean(depth)),
            "width": float(np.percentile(y, 90) - np.percentile(y, 10)),
            "length": float(np.percentile(depth, 90) - np.percentile(depth, 10)),
            "last_line": float(np.mean(depth[:4])) if len(g) >= WHOLE_TEAM else np.nan,
        })
    return pd.DataFrame(rows).merge(poss[["t", "period", "team_on_ball"]], on="t", how="left")


def pressure(players: pd.DataFrame, poss: pd.DataFrame) -> pd.DataFrame:
    """On frames where a team touches the ball: distance from the ball to the nearest opponent
    and opponents within 10 m."""
    f = poss[poss.touch.notna()][["t", "touch", "ball_px", "ball_py"]]
    m = players[players.cls != REFEREE].merge(f, on="t")  # players carry the period
    m = m[m.team != m.touch]
    m["d"] = np.hypot(m.px - m.ball_px, m.py - m.ball_py)
    g = m.groupby(["t", "period", "touch"]).d
    return pd.DataFrame({"nearest": g.min(), "within10": g.apply(lambda s: int((s <= 10).sum()))}).reset_index()


def turnovers(poss: pd.DataFrame) -> pd.DataFrame:
    """Changes of the team on the ball, with where and when they happened."""
    s = poss.dropna(subset=["team_on_ball"]).copy()
    s["prev"] = s.team_on_ball.shift()
    ch = s[(s.team_on_ball != s.prev) & s.prev.notna()]
    out = ch[["t", "period", "ball_px", "ball_py", "team_on_ball"]].rename(columns={"team_on_ball": "won_by"})
    out["lost_by"] = 1 - out.won_by
    back = []
    for _, r in out.iterrows():
        later = out[(out.t > r.t) & (out.won_by == r.lost_by)]
        back.append(float(later.t.iloc[0] - r.t) if len(later) else np.nan)
    out["regain_s"] = back  # time until the losing side has the ball again
    return out.reset_index(drop=True)


def speeds(players: pd.DataFrame) -> pd.DataFrame:
    """Speed of each track between consecutive samples, smoothed; jumps are dropped."""
    p = players.sort_values(["track", "t"]).copy()
    for c in ("px", "py"):
        p[c] = p.groupby("track")[c].transform(lambda s: s.rolling(5, center=True, min_periods=3).median())
    dt = p.groupby("track").t.diff()
    p["v"] = np.hypot(p.groupby("track").px.diff(), p.groupby("track").py.diff()) / dt
    return p[(dt > 0) & (dt <= 0.5) & (p.v < 10.5)]


def entries(poss: pd.DataFrame, team: int, ours: int) -> tuple[pd.Series, pd.Series]:
    """Times a team's possession reached the final third / the box (5 s apart = a new entry)."""
    s = poss[poss.team_on_ball == team].dropna(subset=["ball_px"])
    x = s.ball_px if team == ours else L - s.ball_px
    y = s.ball_py if team == ours else W - s.ball_py

    def starts(flag: pd.Series) -> pd.Series:
        t = s.t[flag]
        return t[t.diff().fillna(np.inf) > 5]

    return starts(x > 80), starts((x > L - BOX_X) & y.between(BOX_Y0, BOX_Y1))


def channels(poss: pd.DataFrame, team: int, ours: int) -> dict:
    """Where across the pitch a team has the ball in the final third, from its own view."""
    s = poss[poss.team_on_ball == team].dropna(subset=["ball_px"])
    x = s.ball_px if team == ours else L - s.ball_px
    y = s.ball_py if team == ours else W - s.ball_py
    c = pd.cut(y[x > 80], [-np.inf, W / 3, 2 * W / 3, np.inf], labels=["левый", "центр", "правый"]).value_counts(normalize=True)
    return {k: round(100 * float(v), 1) for k, v in c.items()}


def formation(players: pd.DataFrame, poss: pd.DataFrame, team: int, ours: int, with_ball: bool) -> tuple[pd.Series, pd.Series, int]:
    """Positions relative to the team's centre on frames where (almost) the whole team is
    visible, turned so the team attacks to the right."""
    p = players[(players.cls == PLAYER) & (players.team == team)].merge(poss[["t", "team_on_ball"]], on="t")
    p = p[p.team_on_ball == (team if with_ball else 1 - team)]
    p = p[p.groupby("t").px.transform("size") >= WHOLE_TEAM]
    rx = p.px - p.groupby("t").px.transform("mean")
    ry = p.py - p.groupby("t").py.transform("mean")
    if team != ours:
        rx, ry = -rx, -ry
    return rx, ry, int(p.t.nunique())


def load_events(path: str, poss: pd.DataFrame) -> pd.DataFrame:
    with open(path) as f:
        ev = pd.DataFrame(json.load(f)["predictions"])
    ev["t"] = ev.frame / TDEED_FPS
    ev = ev[ev.confidence >= EVENT_CONF].sort_values("t")
    ev = pd.merge_asof(ev, poss[["t", "period", "team_on_ball", "ball_px", "ball_py"]].sort_values("t"),
                       on="t", direction="nearest", tolerance=0.4)
    return ev.dropna(subset=["team_on_ball"]).assign(team_on_ball=lambda d: d.team_on_ball.astype(int))


def window(t: pd.Series, start: float) -> pd.Series:
    return ((t - start) // (WINDOW_MIN * 60)).astype(int)


def r1(v) -> float | None:
    return None if v is None or pd.isna(v) else round(float(v), 1)


def team_block(team, ours, sh, pr, to, sp, hsr) -> dict:
    s_in = sh[(sh.team == team) & (sh.team_on_ball == team)]
    s_out = sh[(sh.team == team) & (sh.team_on_ball == 1 - team)]
    prs = pr[pr.touch == 1 - team]  # pressure this team puts on the other's ball
    lost = to[to.lost_by == team]
    own_third = lost.ball_px < 40 if team == ours else lost.ball_px > 80
    v = 3.6 * sp[sp.team == team].v
    return {
        "block_height_m": {"with_ball": r1(s_in.height.median()), "without_ball": r1(s_out.height.median())},
        "width_m": {"with_ball": r1(s_in.width.median()), "without_ball": r1(s_out.width.median())},
        "length_m": {"with_ball": r1(s_in.length.median()), "without_ball": r1(s_out.length.median())},
        "last_line_m": {"with_ball": r1(s_in.last_line.median()), "without_ball": r1(s_out.last_line.median())},
        "pressure": {
            "nearest_to_their_ball_m": r1(prs.nearest.median()),
            "their_touches_under_3m_pct": r1(100 * (prs.nearest <= 3).mean()),
            "players_within_10m": round(float(prs.within10.mean()), 2) if len(prs) else None,
        },
        "turnovers": {
            "lost": int(len(lost)),
            "lost_own_third": int(own_third.sum()),
            "regained_within_5s_pct": r1(100 * (lost.regain_s <= 5).mean()),
            "median_regain_s": r1(lost.regain_s.median()),
        },
        "running": {"median_kmh": r1(v.median()), f"above_{hsr:g}kmh_pct": round(float(100 * (v > hsr).mean()), 2)},
    }


def draw_heat(players: pd.DataFrame, team: int, title: str, path: str) -> None:
    pitch = Pitch(line_zorder=2, **PITCH_KW)
    fig, ax = pitch.draw(figsize=(8, 5))
    p = players[(players.team == team) & (players.cls == PLAYER)]
    stat = pitch.bin_statistic(p.px, vy(p.py), statistic="count", bins=(24, 14), normalize=True)
    pitch.heatmap(stat, ax=ax, cmap="hot", edgecolors="#22312b")
    ax.annotate("", xy=(70, -3), xytext=(50, -3), arrowprops=dict(arrowstyle="->", color="black"), annotation_clip=False)
    ax.set_title(title, fontsize=13)
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)


def draw_ball_zones(poss: pd.DataFrame, path: str, ours_name: str) -> None:
    pitch = Pitch(line_zorder=2, **PITCH_KW)
    fig, ax = pitch.draw(figsize=(8, 5))
    b = poss.dropna(subset=["ball_px"])
    stat = pitch.bin_statistic(b.ball_px, vy(b.ball_py), statistic="count", bins=(6, 3), normalize=True)
    pitch.heatmap(stat, ax=ax, cmap="Greens", edgecolors="#22312b", alpha=0.85)
    pitch.label_heatmap(stat, ax=ax, str_format="{:.0%}", color="black", fontsize=14, ha="center", va="center")
    ax.set_title(f"Где был мяч (доля времени), {ours_name} атакует вправо →", fontsize=12)
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)


def draw_formation(players, poss, ours, names, path) -> dict:
    fig, axs = plt.subplots(2, 2, figsize=(12, 9))
    used = {}
    for row, team in enumerate((ours, 1 - ours)):
        for col, with_ball in enumerate((True, False)):
            ax = axs[row, col]
            rx, ry, n = formation(players, poss, team, ours, with_ball)
            used[f"{names[team]} {'с мячом' if with_ball else 'без мяча'}"] = n
            if n:
                ax.hist2d(rx, -ry, bins=(40, 30), range=[[-40, 40], [-30, 30]], cmap="magma")
            ax.set_facecolor("black")
            ax.axhline(0, color="grey", lw=0.5)
            ax.axvline(0, color="grey", lw=0.5)
            ax.set_xlim(-40, 40)
            ax.set_ylim(-30, 30)
            ax.set_aspect("equal")
            ax.set_title(f"{names[team]} {'с мячом' if with_ball else 'без мяча'} ({n} кадров)", fontsize=11)
            ax.set_xlabel("м от центра команды, атака →")
    fig.suptitle("Расстановка: где игроки относительно центра команды (кадры, где видна почти вся команда)")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return used


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--run", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--ours-team", type=int, required=True, help="team cluster (0/1) of our club, checked on team_gallery.py")
    a.add_argument("--ours-name", default="Кызылжар")
    a.add_argument("--opp-name", default="Соперник")
    a.add_argument("--events", default="")
    a.add_argument("--kickoffs", default="", help="video seconds of each half's kick-off; default: start of each detected half")
    a.add_argument("--hsr-kmh", type=float, default=19.8)
    args = a.parse_args()
    os.makedirs(args.out, exist_ok=True)
    ours, opp = args.ours_team, 1 - args.ours_team
    names = {ours: args.ours_name, opp: args.opp_name}

    det, frames, meta = load(args.run)
    frames = frames.copy()
    frames["play"] = play_mask(frames).values
    play_t = set(frames.t[frames.play])
    det = det[det.t.isin(play_t) & det.px.between(-3, L + 3) & det.py.between(-3, W + 3)]
    players = det[(det.cls != REFEREE) & (det.team >= 0)]
    spans = periods(players, ours)
    players = orient(players, "px", "py", spans)
    frames = orient(frames[frames.t.isin(play_t)], "ball_px", "ball_py", spans)
    kickoffs = [float(k) for k in args.kickoffs.split(",")] if args.kickoffs else [s[0] for s in spans]

    poss = possession(frames, players, ours)
    sh = shape(players, poss, ours)
    pr = pressure(players, poss)
    to = turnovers(poss)
    sp = speeds(players)
    ev = load_events(args.events, poss) if args.events else None

    held = poss.team_on_ball.value_counts(normalize=True)
    thirds = pd.cut(poss.ball_px, [-np.inf, 40, 80, np.inf], labels=["our_third", "middle", "their_third"]).value_counts(normalize=True)
    summary: dict = {
        "video": meta["video"],
        "periods": [{"t0": round(t0, 1), "t1": round(t1, 1), "kickoff_used": round(k, 1)} for (t0, t1, _), k in zip(spans, kickoffs)],
        "open_play_min": round(len(frames) / meta["sample_fps"] / 60, 1),
        "frames_with_ball_pct": r1(100 * frames.ball_px.notna().mean()),
        "possession_pct": {names[k]: r1(100 * float(held.get(k, 0))) for k in (ours, opp)},
        "ball_by_third_pct": {k: r1(100 * float(v)) for k, v in thirds.items()},
    }
    for team in (ours, opp):
        block = team_block(team, ours, sh, pr, to, sp, args.hsr_kmh)
        third, box = entries(poss, team, ours)
        block["entries"] = {"final_third": int(len(third)), "box": int(len(box))}
        block["final_third_channels_pct"] = channels(poss, team, ours)
        summary[names[team]] = block

    # The same numbers half by half: does anything fall off?
    by_half = {}
    for i in sorted(poss.period.unique()):
        h = {"possession_ours_pct": r1(100 * (poss[poss.period == i].team_on_ball == ours).sum() / max(1, poss[poss.period == i].team_on_ball.notna().sum()))}
        for team in (ours, opp):
            b = team_block(team, ours, sh[sh.period == i], pr[pr.period == i], to[to.period == i], sp[sp.period == i], args.hsr_kmh)
            h[names[team]] = {"block_height_without_ball_m": b["block_height_m"]["without_ball"],
                              "their_touches_under_3m_pct": b["pressure"]["their_touches_under_3m_pct"],
                              "lost": b["turnovers"]["lost"], "median_kmh": b["running"]["median_kmh"],
                              f"above_{args.hsr_kmh:g}kmh_pct": b["running"][f"above_{args.hsr_kmh:g}kmh_pct"]}
        by_half[f"half_{i}"] = h
    summary["by_half"] = by_half

    # Dangerous losses: we lose it and within DANGER_S they are in our box or shoot.
    their_box_t = poss[(poss.team_on_ball == opp) & (poss.ball_px < BOX_X) & poss.ball_py.between(BOX_Y0, BOX_Y1)].t.values
    their_shots_t = ev[(ev.label == "SHOT") & (ev.team_on_ball == opp)].t.values if ev is not None else np.array([])
    our_shots_t = ev[(ev.label == "SHOT") & (ev.team_on_ball == ours)].t.values if ev is not None else np.array([])
    to["dangerous"] = False
    for i, r in to[to.lost_by == ours].iterrows():
        nxt = lambda arr: arr[(arr > r.t) & (arr <= r.t + DANGER_S)]  # noqa: E731
        to.loc[i, "dangerous"] = bool(len(nxt(their_box_t)) or len(nxt(their_shots_t)))
    # ... and the mirror: our regains that lead to us in their box or a shot.
    our_box_t = poss[(poss.team_on_ball == ours) & (poss.ball_px > L - BOX_X) & poss.ball_py.between(BOX_Y0, BOX_Y1)].t.values
    to["led_to_chance"] = False
    for i, r in to[to.won_by == ours].iterrows():
        nxt = lambda arr: arr[(arr > r.t) & (arr <= r.t + DANGER_S)]  # noqa: E731
        to.loc[i, "led_to_chance"] = bool(len(nxt(our_box_t)) or len(nxt(our_shots_t)))
    summary[names[ours]]["turnovers"]["dangerous_losses"] = int(to[(to.lost_by == ours)].dangerous.sum())
    summary[names[ours]]["turnovers"]["regains_to_chance"] = int(to[(to.won_by == ours)].led_to_chance.sum())

    if ev is not None:
        counts = ev.groupby(["team_on_ball", "label"]).size().unstack(fill_value=0)
        summary[f"events_conf_{EVENT_CONF:g}"] = {names[int(k)]: {lab: int(v) for lab, v in row.items()} for k, row in counts.iterrows()}
        passes = ev[ev.label.isin(["PASS", "HIGH PASS", "CROSS"])]
        # PPDA (estimate): their passes in their own 60% per our regain there, and the mirror.
        their_passes = ((passes.team_on_ball == opp) & (passes.ball_px > 48)).sum()
        our_regains = ((to.won_by == ours) & (to.ball_px > 48)).sum()
        our_passes = ((passes.team_on_ball == ours) & (passes.ball_px < 72)).sum()
        their_regains = ((to.won_by == opp) & (to.ball_px < 72)).sum()
        summary["ppda_estimate"] = {names[ours]: r1(their_passes / our_regains) if our_regains else None,
                                    names[opp]: r1(our_passes / their_regains) if their_regains else None}
        ev.to_csv(os.path.join(args.out, "events.csv"), index=False)

    # Per 5-minute windows.
    t_start = frames.t.min()
    for d in (poss, sp, pr):
        d["w"] = window(d.t, t_start)
    tl = pd.DataFrame({
        "ours_possession_pct": 100 * poss.groupby("w").team_on_ball.apply(lambda s: (s == ours).sum() / max(1, s.notna().sum())),
        "ball_x_mean": poss.groupby("w").ball_px.mean(),
        "ours_pressure_3m_pct": 100 * pr[pr.touch == opp].groupby("w").nearest.apply(lambda s: (s <= 3).mean()),
        "ours_kmh": 3.6 * sp[sp.team == ours].groupby("w").v.mean(),
        "opp_kmh": 3.6 * sp[sp.team == opp].groupby("w").v.mean(),
        "ours_hsr_pct": 100 * sp[sp.team == ours].groupby("w").v.apply(lambda v: (3.6 * v > args.hsr_kmh).mean()),
        "opp_hsr_pct": 100 * sp[sp.team == opp].groupby("w").v.apply(lambda v: (3.6 * v > args.hsr_kmh).mean()),
    })
    tl.index = [clock(t_start + i * WINDOW_MIN * 60, kickoffs) for i in tl.index]
    summary["timeline_5min"] = tl.round(1).reset_index().rename(columns={"index": "from"}).to_dict(orient="records")

    # Figures.
    draw_heat(players, ours, f"{args.ours_name}: где были игроки (атака →)", os.path.join(args.out, "heat_ours.png"))
    draw_heat(players, opp, f"{args.opp_name}: где были игроки (атакует ←)", os.path.join(args.out, "heat_opp.png"))
    draw_ball_zones(poss, os.path.join(args.out, "ball_zones.png"), args.ours_name)
    summary["formation_frames"] = draw_formation(players, poss, ours, names, os.path.join(args.out, "formation.png"))

    pitch = Pitch(**PITCH_KW)
    fig, axs = pitch.draw(nrows=1, ncols=2, figsize=(14, 5))
    lost, won = to[to.lost_by == ours], to[to.won_by == ours]
    pitch.scatter(lost.ball_px, vy(lost.ball_py), ax=axs[0], s=35, color="#bbbbbb", edgecolors="black", alpha=0.7, label="потеря")
    d = lost[lost.dangerous]
    pitch.scatter(d.ball_px, vy(d.ball_py), ax=axs[0], s=70, color=OURS_C, edgecolors="black", label="за ней — их штрафная/удар за 15 с")
    pitch.scatter(won.ball_px, vy(won.ball_py), ax=axs[1], s=35, color="#bbbbbb", edgecolors="black", alpha=0.7, label="отбор")
    c = won[won.led_to_chance]
    pitch.scatter(c.ball_px, vy(c.ball_py), ax=axs[1], s=70, color="#ffd166", edgecolors="black", label="за ним — наша штрафная/удар за 15 с")
    axs[0].set_title(f"{args.ours_name} теряет мяч: {len(lost)}, опасно: {len(d)}", fontsize=12)
    axs[1].set_title(f"{args.ours_name} отбирает мяч: {len(won)}, с моментом: {len(c)}", fontsize=12)
    for ax in axs:
        ax.legend(loc="lower center", bbox_to_anchor=(0.5, -0.16), ncol=2, fontsize=9)
    fig.savefig(os.path.join(args.out, "turnovers.png"), dpi=130, bbox_inches="tight")
    plt.close(fig)

    if ev is not None:
        fig, ax = pitch.draw(figsize=(9, 6))
        for team, col in ((ours, OURS_C), (opp, OPP_C)):
            s = ev[(ev.label == "SHOT") & (ev.team_on_ball == team)]
            pitch.scatter(s.ball_px, vy(s.ball_py), ax=ax, s=80, color=col, edgecolors="black", label=f"{names[team]}: {len(s)}")
        ax.legend(loc="lower center", bbox_to_anchor=(0.5, -0.1), ncol=2)
        ax.set_title(f"Удары (модель T-DEED, уверенность ≥ {EVENT_CONF:g}); {args.ours_name} атакует →")
        fig.savefig(os.path.join(args.out, "shots.png"), dpi=130, bbox_inches="tight")
        plt.close(fig)

    fig, ax = plt.subplots(4, 1, figsize=(11, 10), sharex=True)
    x = np.arange(len(tl))
    ax[0].bar(x, tl.ours_possession_pct, color=OURS_C)
    ax[0].axhline(50, color="grey", lw=0.8)
    ax[0].set_ylabel(f"владение\n{args.ours_name}, %")
    ax[1].plot(x, tl.ball_x_mean, marker="o", color="black")
    ax[1].axhline(60, color="grey", lw=0.8)
    ax[1].set_ylabel("мяч по длине, м\n(120 = их ворота)")
    ax[2].plot(x, tl.ours_pressure_3m_pct, marker="o", color=OURS_C)
    ax[2].set_ylabel("их касания под\nнашим прессингом ≤3 м, %")
    ax[3].plot(x, tl.ours_hsr_pct, marker="o", color=OURS_C, label=args.ours_name)
    ax[3].plot(x, tl.opp_hsr_pct, marker="o", color=OPP_C, label=args.opp_name)
    ax[3].set_ylabel(f"доля бега\n> {args.hsr_kmh:g} км/ч, %")
    ax[3].legend()
    ax[3].set_xticks(x, tl.index, rotation=60)
    fig.suptitle("Ход матча по 5 минутам")
    fig.tight_layout()
    fig.savefig(os.path.join(args.out, "timeline.png"), dpi=130)
    plt.close(fig)

    # Moments worth a look.
    moments = []
    for _, r in to[(to.lost_by == ours) & to.dangerous].iterrows():
        moments.append({"t": round(float(r.t), 1), "kind": "наша потеря → их штрафная/удар", "x": r1(r.ball_px), "y": r1(r.ball_py)})
    for _, r in to[(to.won_by == ours) & to.led_to_chance].iterrows():
        moments.append({"t": round(float(r.t), 1), "kind": "наш отбор → наш момент", "x": r1(r.ball_px), "y": r1(r.ball_py)})
    if ev is not None:
        for _, r in ev[ev.label.isin(["SHOT", "GOAL"])].iterrows():
            moments.append({"t": round(float(r.t), 1), "kind": f"{r.label} ({names[int(r.team_on_ball)]})", "conf": round(float(r.confidence), 2)})
    for m in moments:
        m["clock"] = clock(m["t"], kickoffs)

    with open(os.path.join(args.out, "summary.json"), "w") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1, default=float)
    with open(os.path.join(args.out, "moments.json"), "w") as f:
        json.dump(sorted(moments, key=lambda m: m["t"]), f, ensure_ascii=False, indent=1)
    sh.to_csv(os.path.join(args.out, "shape.csv"), index=False)
    to.to_csv(os.path.join(args.out, "turnovers.csv"), index=False)
    print(json.dumps(summary, ensure_ascii=False, indent=1, default=float)[:4000])


if __name__ == "__main__":
    main()
