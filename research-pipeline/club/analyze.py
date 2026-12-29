"""Team analytics for the club report from club/track.py output (+ T-DEED events).

    python3 club/analyze.py --run out/m1 --out report/m1 --ours-color red [--events m1_events.json]
        [--ours-name Кызылжар --opp-name Жайык] [--hsr-kmh 19.8]

Everything is per team, never per player: players are tracked only while they are on
screen, so identities break. Coordinates are metres on a 120 x 70 pitch, turned so that
our team always attacks to the right (x grows towards the opponent's goal).

Writes <out>/summary.json (all numbers the report quotes), <out>/moments.json (moments
worth a look, with times in the source video) and figures <out>/*.png.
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
NEAR_BALL_M = 2.5          # a player this close to the ball is on it
MIN_VISIBLE = 4            # players of a team on a frame to count its shape at all
PLAY_MIN_PEOPLE = 8        # frames with fewer people visible are not open play
WINDOW_MIN = 5
COLORS = {"ours": "#d7263d", "opp": "#1b98e0"}
TDEED_FPS = 25.0


def load(run: str) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    det = pd.read_parquet(os.path.join(run, "detections.parquet"))
    frames = pd.read_parquet(os.path.join(run, "frames.parquet"))
    with open(os.path.join(run, "meta.json")) as f:
        meta = json.load(f)
    return det, frames, meta


def team_colour_lab(det: pd.DataFrame, run: str) -> None:
    """Not available without crops; kept for the CLI contract (team chosen by --ours-team)."""


def play_mask(frames: pd.DataFrame) -> pd.Series:
    """Open play: homography and enough people, smoothed over 20 s so short cut-aways stay in."""
    ok = frames["h00"].notna() & (frames["n_people"] >= PLAY_MIN_PEOPLE) if "h00" in frames else frames["n_people"] < 0
    return ok.astype(float).rolling(100, center=True, min_periods=1).mean() > 0.5


def periods(players: pd.DataFrame, ours: int) -> list[tuple[float, float, int]]:
    """Halves from the sides the teams defend: the sign of (our mean x - their mean x) over time.
    Returns [(t_start, t_end, sign)], sign +1 when we defend the right side (x must be flipped)."""
    per = players.groupby(["t", "team"]).px.mean().unstack()
    per = per.dropna()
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


def possession(frames: pd.DataFrame, players: pd.DataFrame, ours: int) -> pd.DataFrame:
    """Team on the ball per sampled frame: the side of the nearest player within NEAR_BALL_M;
    held until the other side touches it (ball in flight keeps the last team)."""
    f = frames[["t", "ball_px", "ball_py", "period"]].dropna().copy()
    p = players[["t", "px", "py", "team"]]
    m = p.merge(f, on="t")
    m["d"] = np.hypot(m.px - m.ball_px, m.py - m.ball_py)
    near = m[m.d <= NEAR_BALL_M]
    best = near.sort_values("d").groupby(["t", "team"]).d.first().unstack()
    state = pd.Series(np.nan, index=frames.t)
    if ours in best:
        state.loc[best.index[best[ours].notna() & (best.get(1 - ours, pd.Series(np.inf, index=best.index)).fillna(np.inf) > best[ours])]] = ours
    if (1 - ours) in best:
        state.loc[best.index[best[1 - ours].notna() & (best.get(ours, pd.Series(np.inf, index=best.index)).fillna(np.inf) > best[1 - ours])]] = 1 - ours
    held = state.ffill(limit=40)  # 8 s at 5 fps
    out = frames[["t", "period", "ball_px", "ball_py"]].copy()
    out["touch"] = state.values
    out["team_on_ball"] = held.values
    return out


def shape(players: pd.DataFrame, poss: pd.DataFrame, ours: int) -> pd.DataFrame:
    """Per frame and team: block height (mean x of outfield players), width and length
    (10-90 percentile spread), last line (mean of the 4 deepest outfield players)."""
    p = players[players.cls == PLAYER]
    rows = []
    for (t, team), g in p.groupby(["t", "team"]):
        if len(g) < MIN_VISIBLE:
            continue
        x, y = g.px.values, g.py.values
        own_goal_left = team == ours  # after orientation we attack right; they attack left
        depth = np.sort(x) if own_goal_left else np.sort(L - x)
        rows.append({
            "t": t, "team": team, "n": len(g), "height": float(np.mean(depth)),
            "width": float(np.percentile(y, 90) - np.percentile(y, 10)),
            "length": float(np.percentile(depth, 90) - np.percentile(depth, 10)),
            "last_line": float(np.mean(depth[:4])) if len(g) >= 8 else np.nan,
        })
    s = pd.DataFrame(rows)
    return s.merge(poss[["t", "team_on_ball"]], on="t", how="left")


def pressure(players: pd.DataFrame, poss: pd.DataFrame, ours: int) -> pd.DataFrame:
    """On frames where a team touches the ball: distance from the ball to the nearest
    opponent and opponents within 10 m."""
    f = poss[poss.touch.notna()][["t", "touch", "ball_px", "ball_py"]]
    m = players[players.cls != REFEREE].merge(f, on="t")
    m = m[m.team != m.touch]
    m["d"] = np.hypot(m.px - m.ball_px, m.py - m.ball_py)
    g = m.groupby(["t", "touch"]).d
    out = pd.DataFrame({"nearest": g.min(), "within10": g.apply(lambda s: int((s <= 10).sum()))}).reset_index()
    return out


def turnovers(poss: pd.DataFrame, ours: int) -> pd.DataFrame:
    """Changes of the team on the ball, with where and when they happened."""
    s = poss.dropna(subset=["team_on_ball"]).copy()
    s["prev"] = s.team_on_ball.shift()
    ch = s[(s.team_on_ball != s.prev) & s.prev.notna()]
    out = ch[["t", "period", "ball_px", "ball_py", "team_on_ball"]].rename(columns={"team_on_ball": "won_by"})
    out["lost_by"] = 1 - out.won_by
    # Time until the losing side has the ball again.
    back = []
    for _, r in out.iterrows():
        later = out[(out.t > r.t) & (out.won_by == r.lost_by)]
        back.append(float(later.t.iloc[0] - r.t) if len(later) else np.nan)
    out["regain_s"] = back
    return out


def speeds(players: pd.DataFrame) -> pd.DataFrame:
    """Speed of each track between consecutive samples, smoothed; jumps are dropped."""
    p = players.sort_values(["track", "t"]).copy()
    for c in ("px", "py"):
        p[c] = p.groupby("track")[c].transform(lambda s: s.rolling(5, center=True, min_periods=3).median())
    dt = p.groupby("track").t.diff()
    dx = p.groupby("track").px.diff()
    dy = p.groupby("track").py.diff()
    p["v"] = np.hypot(dx, dy) / dt
    p = p[(dt > 0) & (dt <= 0.5) & (p.v < 10.5)]
    return p


def window(t: pd.Series, start: float) -> pd.Series:
    return ((t - start) // (WINDOW_MIN * 60)).astype(int)


def draw_heat(players: pd.DataFrame, team: int, title: str, color: str, path: str) -> None:
    pitch = Pitch(pitch_type="custom", pitch_length=L, pitch_width=W, line_zorder=2, pitch_color="#22312b", line_color="#efefef")
    fig, ax = pitch.draw(figsize=(8, 5))
    p = players[(players.team == team) & (players.cls == PLAYER)]
    stat = pitch.bin_statistic(p.px, p.py, statistic="count", bins=(24, 14), normalize=True)
    pitch.heatmap(stat, ax=ax, cmap="hot", edgecolors="#22312b")
    ax.annotate("", xy=(70, -3), xytext=(50, -3), arrowprops=dict(arrowstyle="->", color="white"), annotation_clip=False)
    ax.set_title(title, color="black", fontsize=13)
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--run", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--ours-team", type=int, required=True, help="team cluster (0/1) of our club, checked on qa frames")
    a.add_argument("--ours-name", default="Кызылжар")
    a.add_argument("--opp-name", default="Соперник")
    a.add_argument("--events", default="")
    a.add_argument("--hsr-kmh", type=float, default=19.8)
    args = a.parse_args()
    os.makedirs(args.out, exist_ok=True)
    ours, opp = args.ours_team, 1 - args.ours_team

    det, frames, meta = load(args.run)
    frames = frames.copy()
    frames["play"] = play_mask(frames).values
    play_t = set(frames.t[frames.play])
    det = det[det.t.isin(play_t) & det.px.between(-3, L + 3) & det.py.between(-3, W + 3)]
    players = det[(det.cls != REFEREE) & (det.team >= 0)]
    spans = periods(players, ours)
    players = orient(players, "px", "py", spans)
    frames = orient(frames[frames.t.isin(play_t)], "ball_px", "ball_py", spans)

    poss = possession(frames, players, ours)
    sh = shape(players, poss, ours)
    pr = pressure(players, poss, ours)
    to = turnovers(poss, ours)
    sp = speeds(players)

    names = {ours: args.ours_name, opp: args.opp_name}
    played_min = len(frames) / meta["sample_fps"] / 60
    held = poss.team_on_ball.value_counts(normalize=True)
    thirds = pd.cut(poss.ball_px, [-np.inf, 40, 80, np.inf], labels=["own", "middle", "final"]).value_counts(normalize=True)
    summary: dict = {
        "periods": [{"t0": round(t0, 1), "t1": round(t1, 1)} for t0, t1, _ in spans],
        "open_play_min": round(played_min, 1),
        "frames_with_ball_pct": round(100 * frames.ball_px.notna().mean(), 1),
        "possession_pct": {names[k]: round(100 * float(held.get(k, 0)), 1) for k in (ours, opp)},
        "ball_by_third_pct": {k: round(100 * float(v), 1) for k, v in thirds.items()},
    }
    for team in (ours, opp):
        s_in = sh[(sh.team == team) & (sh.team_on_ball == team)]
        s_out = sh[(sh.team == team) & (sh.team_on_ball == 1 - team)]
        prs = pr[pr.touch == 1 - team]  # pressure this team puts on the other's ball
        lost = to[to.lost_by == team]
        v = sp[sp.team == team]
        summary[names[team]] = {
            "block_height_m": {"with_ball": round(s_in.height.median(), 1), "without_ball": round(s_out.height.median(), 1)},
            "width_m": {"with_ball": round(s_in.width.median(), 1), "without_ball": round(s_out.width.median(), 1)},
            "length_m": {"with_ball": round(s_in.length.median(), 1), "without_ball": round(s_out.length.median(), 1)},
            "last_line_m": {"with_ball": round(s_in.last_line.median(), 1), "without_ball": round(s_out.last_line.median(), 1)},
            "pressure": {
                "nearest_opponent_to_ball_m": round(prs.nearest.median(), 1),
                "ball_under_pressure_within_3m_pct": round(100 * (prs.nearest <= 3).mean(), 1),
                "players_within_10m": round(prs.within10.mean(), 2),
            },
            "turnovers": {
                "lost": int(len(lost)),
                "lost_own_third": int((lost.ball_px.apply(lambda x: x < 40 if team == ours else x > 80)).sum()),
                "regained_within_5s_pct": round(100 * (lost.regain_s <= 5).mean(), 1),
                "median_regain_s": round(lost.regain_s.median(), 1),
            },
            "running": {
                "median_speed_kmh": round(3.6 * v.v.median(), 1),
                f"share_above_{args.hsr_kmh:g}kmh_pct": round(100 * (3.6 * v.v > args.hsr_kmh).mean(), 2),
            },
        }

    # Per 5-minute windows: possession, ball position, pressure, running.
    t_start = frames.t.min()
    poss["w"] = window(poss.t, t_start)
    sp["w"] = window(sp.t, t_start)
    pr["w"] = window(pr.t, t_start)
    tl = pd.DataFrame({
        "ours_possession_pct": 100 * poss.groupby("w").team_on_ball.apply(lambda s: (s == ours).sum() / max(1, s.notna().sum())),
        "ball_x_mean": poss.groupby("w").ball_px.mean(),
        "ours_pressure_3m_pct": 100 * pr[pr.touch == opp].groupby("w").nearest.apply(lambda s: (s <= 3).mean()),
        "ours_speed_kmh": 3.6 * sp[sp.team == ours].groupby("w").v.mean(),
        "opp_speed_kmh": 3.6 * sp[sp.team == opp].groupby("w").v.mean(),
    })
    tl.index = [f"{int((t_start + i * WINDOW_MIN * 60) // 60)}'" for i in tl.index]
    summary["timeline_5min"] = tl.round(1).reset_index().rename(columns={"index": "video_min"}).to_dict(orient="records")

    # Figures.
    draw_heat(players, ours, f"{args.ours_name}: где были игроки (атака вправо)", COLORS["ours"], os.path.join(args.out, "heat_ours.png"))
    draw_heat(players, opp, f"{args.opp_name}: где были игроки (атакует влево)", COLORS["opp"], os.path.join(args.out, "heat_opp.png"))

    pitch = Pitch(pitch_type="custom", pitch_length=L, pitch_width=W, pitch_color="#22312b", line_color="#efefef")
    fig, axs = pitch.draw(nrows=1, ncols=2, figsize=(14, 5))
    for ax, who, title in ((axs[0], ours, f"{args.ours_name} теряет мяч"), (axs[1], opp, f"{args.ours_name} отбирает мяч")):
        d = to[to.lost_by == who]
        pitch.scatter(d.ball_px, d.ball_py, ax=ax, s=40, color=COLORS["ours"] if who == ours else "#ffd166", edgecolors="black", alpha=0.8)
        ax.set_title(f"{title} ({len(d)})", fontsize=12)
    fig.savefig(os.path.join(args.out, "turnovers.png"), dpi=130, bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(3, 1, figsize=(11, 8), sharex=True)
    ax[0].bar(tl.index, tl.ours_possession_pct, color=COLORS["ours"])
    ax[0].axhline(50, color="grey", lw=0.8)
    ax[0].set_ylabel("владение, %")
    ax[1].plot(tl.index, tl.ball_x_mean, marker="o", color="black")
    ax[1].axhline(60, color="grey", lw=0.8)
    ax[1].set_ylabel("мяч по длине, м\n(120 = ворота соперника)")
    ax[2].plot(tl.index, tl.ours_speed_kmh, marker="o", color=COLORS["ours"], label=args.ours_name)
    ax[2].plot(tl.index, tl.opp_speed_kmh, marker="o", color=COLORS["opp"], label=args.opp_name)
    ax[2].set_ylabel("ср. скорость, км/ч")
    ax[2].legend()
    plt.xticks(rotation=60)
    fig.suptitle("Ход матча по 5 минутам (время видео)")
    fig.tight_layout()
    fig.savefig(os.path.join(args.out, "timeline.png"), dpi=130)
    plt.close(fig)

    # Moments worth a look: our losses in our own third, their long spells near our box.
    moments = []
    for _, r in to[(to.lost_by == ours) & (to.ball_px < 40)].iterrows():
        moments.append({"t": round(float(r.t), 1), "kind": "потеря в своей трети", "x": round(float(r.ball_px), 1), "y": round(float(r.ball_py), 1)})
    near_box = poss[(poss.team_on_ball == opp) & (poss.ball_px < 18) & poss.ball_py.between(14, 56)]
    if len(near_box):
        g = (near_box.t.diff() > 3).cumsum()
        for _, s in near_box.groupby(g):
            if s.t.max() - s.t.min() >= 2:
                moments.append({"t": round(float(s.t.min()), 1), "kind": "соперник в нашей штрафной", "seconds": round(float(s.t.max() - s.t.min()), 1)})
    if args.events:
        with open(args.events) as f:
            ev = pd.DataFrame(json.load(f)["predictions"])
        ev["t"] = ev.frame / TDEED_FPS
        ev = ev[ev.t.isin(set()) | True]
        ev = pd.merge_asof(ev.sort_values("t"), poss[["t", "team_on_ball", "ball_px", "ball_py"]].sort_values("t"), on="t", direction="nearest", tolerance=0.4)
        ev = ev.dropna(subset=["team_on_ball"])
        counts = ev[ev.confidence >= 0.3].groupby(["team_on_ball", "label"]).size().unstack(fill_value=0)
        summary["events_conf_0.3"] = {names[int(k)]: {lab: int(v) for lab, v in row.items()} for k, row in counts.iterrows()}
        for _, r in ev[(ev.label.isin(["SHOT", "GOAL"])) & (ev.confidence >= 0.3)].iterrows():
            moments.append({"t": round(float(r.t), 1), "kind": f"{r.label} ({names[int(r.team_on_ball)]})", "conf": round(float(r.confidence), 2)})
        ev.to_csv(os.path.join(args.out, "events.csv"), index=False)

    with open(os.path.join(args.out, "summary.json"), "w") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1, default=float)
    with open(os.path.join(args.out, "moments.json"), "w") as f:
        json.dump(sorted(moments, key=lambda m: m["t"]), f, ensure_ascii=False, indent=1)
    sh.to_csv(os.path.join(args.out, "shape.csv"), index=False)
    to.to_csv(os.path.join(args.out, "turnovers.csv"), index=False)
    print(json.dumps(summary, ensure_ascii=False, indent=1, default=float)[:3000])


if __name__ == "__main__":
    main()
