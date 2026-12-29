"""summary.json from analyze.py -> Markdown tables for the report (team vs team, halves, 5-minute timeline).

    python3 club/tables.py report/m2/summary.json --out report/m2/tables.md
"""

from __future__ import annotations

import argparse
import json

ROWS = [
    ("Владение (оценка), %", lambda s, t: s["possession_pct"][t]),
    ("Высота блока без мяча, м от своих ворот", lambda s, t: s[t]["block_height_m"]["without_ball"]),
    ("Высота блока с мячом, м", lambda s, t: s[t]["block_height_m"]["with_ball"]),
    ("Последняя линия без мяча, м", lambda s, t: s[t]["last_line_m"]["without_ball"]),
    ("Ширина без мяча / с мячом, м", lambda s, t: f'{s[t]["width_m"]["without_ball"]} / {s[t]["width_m"]["with_ball"]}'),
    ("Длина без мяча / с мячом, м", lambda s, t: f'{s[t]["length_m"]["without_ball"]} / {s[t]["length_m"]["with_ball"]}'),
    ("Касания соперника под прессингом ≤ 3 м, %", lambda s, t: s[t]["pressure"]["their_touches_under_3m_pct"]),
    ("Ближайший игрок к мячу соперника, м (медиана)", lambda s, t: s[t]["pressure"]["nearest_to_their_ball_m"]),
    ("Потери мяча", lambda s, t: s[t]["turnovers"]["lost"]),
    ("… из них в своей трети", lambda s, t: s[t]["turnovers"]["lost_own_third"]),
    ("Вернули мяч за 5 с после потери, %", lambda s, t: s[t]["turnovers"]["regained_within_5s_pct"]),
    ("Входы в финальную треть", lambda s, t: s[t]["entries"]["final_third"]),
    ("Входы в штрафную", lambda s, t: s[t]["entries"]["box"]),
    ("Атаки в финальной трети: левый / центр / правый, %",
     lambda s, t: " / ".join(str(s[t]["final_third_channels_pct"].get(k, 0)) for k in ("левый", "центр", "правый"))),
    ("Скорость, км/ч (медиана)", lambda s, t: s[t]["running"]["median_kmh"]),
]


def team_table(s: dict, ours: str, opp: str) -> str:
    hsr = next(k for k in s[ours]["running"] if k.startswith("above_"))
    rows = ROWS + [(f"Доля бега > {hsr[6:-7]} км/ч, %", lambda s, t: s[t]["running"][hsr])]
    out = [f"| Показатель | {ours} | {opp} |", "|---|---|---|"]
    for name, get in rows:
        out.append(f"| {name} | {get(s, ours)} | {get(s, opp)} |")
    return "\n".join(out)


def halves_table(s: dict, ours: str, opp: str) -> str:
    halves = sorted(s["by_half"])
    head = "| | " + " | ".join(f"{i + 1}-й тайм" for i in range(len(halves))) + " |"
    out = [head, "|---" * (len(halves) + 1) + "|"]
    get = [
        (f"Владение {ours}, %", lambda h: h["possession_ours_pct"]),
        (f"Высота блока {ours} без мяча, м", lambda h: h[ours]["block_height_without_ball_m"]),
        (f"Прессинг {ours} ≤ 3 м, %", lambda h: h[ours]["their_touches_under_3m_pct"]),
        (f"Потери {ours}", lambda h: h[ours]["lost"]),
        (f"Потери {opp}", lambda h: h[opp]["lost"]),
        (f"Скорость {ours}, км/ч", lambda h: h[ours]["median_kmh"]),
        (f"Скорость {opp}, км/ч", lambda h: h[opp]["median_kmh"]),
    ]
    for name, g in get:
        out.append(f"| {name} | " + " | ".join(str(g(s["by_half"][h])) for h in halves) + " |")
    return "\n".join(out)


def timeline_table(s: dict, ours: str, opp: str) -> str:
    out = [f"| Отрезок | Владение {ours}, % | Мяч по длине, м | Прессинг {ours} ≤ 3 м, % | Бег > порога {ours} / {opp}, % |",
           "|---|---|---|---|---|"]
    for r in s["timeline_5min"]:
        out.append(f'| {r["window"]} | {r.get("ours_possession_pct")} | {r.get("ball_x_mean")} | '
                   f'{r.get("ours_pressure_3m_pct")} | {r.get("ours_hsr_pct")} / {r.get("opp_hsr_pct")} |')
    return "\n".join(out)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("summary")
    p.add_argument("--out", required=True)
    a = p.parse_args()
    with open(a.summary) as f:
        s = json.load(f)
    ours, opp = list(s["possession_pct"])
    parts = ["**Командные показатели**", "", team_table(s, ours, opp), "", "**По таймам**", "", halves_table(s, ours, opp)]
    if "events_conf_0.3" in s:
        ev = s["events_conf_0.3"]
        labels = sorted({k for t in ev.values() for k in t})
        parts += ["", "**События с мячом (T-DEED, уверенность ≥ 0,3)**", "",
                  "| Событие | " + " | ".join(ev) + " |", "|---" * (len(ev) + 1) + "|"]
        parts += [f"| {lab} | " + " | ".join(str(ev[t].get(lab, 0)) for t in ev) + " |" for lab in labels]
    if s.get("ppda_estimate"):
        parts += ["", "PPDA (оценка): " + ", ".join(f"{k} {v}" for k, v in s["ppda_estimate"].items())]
    parts += ["", "**По 5 минутам**", "", timeline_table(s, ours, opp)]
    with open(a.out, "w", encoding="utf-8") as f:
        f.write("\n".join(parts) + "\n")
    print(a.out)


if __name__ == "__main__":
    main()
