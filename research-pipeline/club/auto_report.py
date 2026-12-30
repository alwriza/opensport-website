"""One match's analysis outputs -> report.md, with no hand-written text.

    python3 club/auto_report.py --rep report/m --ours Кызылжар --opp Жайык --score 1:1 --date "30 декабря 2026"

Reads <rep>/summary.json (analyze.py), <rep>/deep.json (deep.py) and <rep>/moments.json, and expects
<rep>/tables.md (tables.py), <rep>/deep.md, the images analyze.py draws, <rep>/moments/*.jpg and
<rep>/clips/*.mp4 (named like render.py's strips: 055m30s). Every sentence is a fixed
template filled with a number; a "worth checking" line appears only when a difference passes a fixed
threshold. Nothing is interpreted beyond the numbers: that stays with the coach.
"""

from __future__ import annotations

import argparse
import json
import os

# A difference is called out only above these: smaller ones are inside the measurement noise.
PCT_GAP = 5.0   # percentage points
M_GAP = 5.0     # metres


def clock(t: float, halves: list[dict]) -> str:
    """Video second -> '2т 7:30' (half and minute of play), or the plain video time outside the halves."""
    for i, h in enumerate(halves, 1):
        if h["kickoff"] <= t <= h["end"]:
            s = int(t - h["kickoff"])
            return f"{i}т {s // 60}:{s % 60:02d}"
    s = int(t)
    return f"видео {s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def worst_zone(zones: dict) -> tuple[str, str, int, int]:
    """(third, channel, count, total) of the cell with the most losses."""
    cells = [(third, ch, n) for third, row in zones.items() for ch, n in row.items()]
    third, ch, n = max(cells, key=lambda c: c[2])
    return third, ch, n, sum(c[2] for c in cells)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--rep", required=True)
    p.add_argument("--ours", required=True)
    p.add_argument("--opp", required=True)
    p.add_argument("--score", default="")
    p.add_argument("--date", default="")
    p.add_argument("--video-note", default="", help="one line about the recording, shown under the title")
    a = p.parse_args()
    with open(os.path.join(a.rep, "summary.json"), encoding="utf-8") as f:
        s = json.load(f)
    with open(os.path.join(a.rep, "deep.json"), encoding="utf-8") as f:
        d = json.load(f)
    with open(os.path.join(a.rep, "moments.json"), encoding="utf-8") as f:
        moments = json.load(f)
    us, them = s[a.ours], s[a.opp]
    dus, dthem = d[a.ours], d[a.opp]
    halves = s["halves"]
    half_min = sum(h["end"] - h["kickoff"] for h in halves) / 60
    mapped = s["open_play_min"]

    lines = [f"# {a.ours} – {a.opp}{f', {a.score}' if a.score else ''}: разбор матча", ""]
    lines += [f"**OPENsport** · автоматический разбор{f' · {a.date}' if a.date else ''}", ""]
    if a.video_note:
        lines += [a.video_note, ""]
    lines += [f"Все цифры посчитали модели компьютерного зрения, люди ничего не размечали. Модели привязали картинку "
              f"к полю на {mapped:.0f} минутах игры из {half_min:.0f}, мяч найден на {s['frames_with_ball_pct']:.0f}% кадров."]
    if mapped < 0.6 * half_min:
        lines += ["", f"> Привязано меньше 60% игрового времени, поэтому цифры позиций по этому матчу — грубая оценка. "
                      f"Обычно так бывает при зуме и крупных планах; лучше всего модели работают с одной неподвижной "
                      f"камерой на всё поле или его половину."]
    lines += ["", "У каждого момента стоит время, чтобы тренер мог открыть запись и проверить.", ""]

    # --- The main numbers, each as a fixed sentence ---------------------------------------------
    pos_us, pos_them = s["possession_pct"][a.ours], s["possession_pct"][a.opp]
    bh_us, bh_them = us["block_height_m"]["without_ball"], them["block_height_m"]["without_ball"]
    to_us = us["turnovers"]
    cp_us, cp_them = (dus["counter_press_nearest_m"]["3s_within_5m_pct"], dthem["counter_press_nearest_m"]["3s_within_5m_pct"])
    tr_us, tr_them = (dus["transition_after_regain"]["to_final_third_in_15s_pct"],
                      dthem["transition_after_regain"]["to_final_third_in_15s_pct"])
    sp_us, sp_them = dus["possession_spells"], dthem["possession_spells"]
    ch = us["final_third_channels_pct"]
    main_ch = max(ch, key=ch.get)

    facts = [
        f"**Владение:** {a.ours} {pos_us}%, {a.opp} {pos_them}%.",
        f"**Блок без мяча:** {a.ours} в среднем в {bh_us} м от своих ворот, {a.opp} — в {bh_them} м.",
        f"**Потери:** {to_us['lost']}, из них {to_us['lost_own_third']} в своей трети. После {to_us['dangerous_losses']} "
        f"соперник за 15 секунд дошёл до нашей штрафной или ударил.",
        f"**Сразу после потери:** через 3 секунды наш игрок ближе 5 м к мячу в {cp_us}% случаев, у соперника — в {cp_them}%. "
        f"Мяч вернули за 5 секунд в {to_us['regained_within_5s_pct']}% потерь.",
        f"**После отбора:** вне финальной трети до неё за 15 секунд доходим в {tr_us}% случаев, {a.opp} — в {tr_them}%.",
        f"**Владения:** медиана {sp_us['median_s']} с, до финальной трети доходят {sp_us['reached_final_third_pct']}% "
        f"(у соперника {sp_them['median_s']} с и {sp_them['reached_final_third_pct']}%).",
        f"**Атаки в финальной трети:** чаще всего по каналу «{main_ch}» — {ch[main_ch]}%.",
    ]
    if "dangerous" in d.get("loss_zones", {}):
        third, chan, n, total = worst_zone(d["loss_zones"]["dangerous"])
        facts.append(f"**Опасные потери:** больше всего — {third}, {chan} канал: {n} из {total}.")
    rd = dus.get("rest_defence")
    if rd and rd["losses_with_6plus_visible"] >= 20:
        facts.append(f"**Страховка:** при опасных потерях позади мяча было в среднем {rd['behind_ball_dangerous']} наших "
                     f"полевых, при остальных — {rd['behind_ball_safe']}.")
    lines += ["## Главное в цифрах", ""] + [f"- {x}" for x in facts] + [""]

    # --- Worth checking: only differences above the thresholds ----------------------------------
    checks = []
    if bh_us < bh_them - M_GAP:
        checks.append(f"Без мяча {a.ours} стоял на {bh_them - bh_us:.0f} м ниже соперника: посмотреть, сознательно ли это.")
    if cp_us < cp_them - PCT_GAP:
        checks.append("Первые секунды после потери: соперник оказывается у мяча быстрее нас.")
    if tr_us < tr_them - PCT_GAP:
        checks.append("После отбора мы реже соперника быстро доходим до финальной трети.")
    if to_us["lost"] and to_us["lost_own_third"] / to_us["lost"] > 0.3:
        checks.append(f"Почти треть потерь и больше — в своей трети ({to_us['lost_own_third']} из {to_us['lost']}): выход из обороны.")
    if rd and rd["losses_with_6plus_visible"] >= 20 and rd["behind_ball_dangerous"] < rd["behind_ball_safe"] - 0.7:
        checks.append("Опасные потери случаются, когда за мячом меньше наших игроков: страховка при атаке.")
    if checks:
        lines += ["## Что стоит проверить по видео", "",
                  "Только то, где разница с соперником больше погрешности. Это вопросы к записи, а не выводы.", ""]
        lines += [f"- {x}" for x in checks] + [""]

    # --- Tables and pictures --------------------------------------------------------------------
    lines += ["## Цифры матча", "", "{{include tables.md}}", ""]
    lines += ["## Где играли", "", "Атака всегда слева направо. Камера показывает зону вокруг мяча, поэтому карты описывают "
              "эту зону, а не всех одиннадцать игроков.", "",
              f"![{a.ours}: тепловая карта](heat_ours.png)", f"![{a.opp}: тепловая карта](heat_opp.png)",
              "![Где был мяч](ball_zones.png)", ""]
    lines += ["## Потери и отборы", "", "Слева — наши потери, красные — опасные. Справа — наши отборы, жёлтые — те, после "
              "которых мы за 15 секунд дошли до их штрафной или ударили.", "", "![Потери и отборы](turnovers.png)", ""]
    if os.path.exists(os.path.join(a.rep, "shots.png")):
        lines += ["## Удары по модели событий", "", "![Удары](shots.png)", ""]
    lines += ["## Расстановка", "", "![Расстановка с мячом и без](formation.png)", ""]
    lines += ["## Ход матча по 5 минутам", "", "![Ход матча](timeline.png)", ""]
    lines += ["## Переходы, потери и страховка", "", "{{include deep.md}}", ""]

    # --- Key moments: pipeline.py rendered a strip (and maybe a clip) for each chosen moment -----
    shown = []
    for m in moments:
        stem = f"{int(m['t'] // 60):03d}m{int(m['t'] % 60):02d}s"  # render.py's file name
        strip = os.path.join("moments", f"{stem}.jpg")
        if os.path.exists(os.path.join(a.rep, strip)):
            shown.append((m, stem, strip))
    if shown:
        lines += ["## Ключевые моменты", "", "Выбраны автоматически: голы и удары по модели событий и самые опасные "
                  "потери. Кадры от −6 до +2 секунд, на мини-карте — положение игроков.", ""]
        for m, stem, strip in shown:
            lines += [f"**{m['kind']}, {clock(m['t'], halves)}** (видео {int(m['t']) // 60}:{int(m['t']) % 60:02d})", "",
                      f"![{m['kind']}]({strip})", ""]
            clip = os.path.join("clips", f"{stem}.mp4")
            if os.path.exists(os.path.join(a.rep, clip)):
                lines += [f'<video controls width="100%" src="{clip}"></video>', ""]
    lines += ["{{include method.md}}", ""]

    with open(os.path.join(a.rep, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"{a.rep}/report.md: {len(facts)} facts, {len(checks)} checks, {len(shown)} moments")


if __name__ == "__main__":
    main()
