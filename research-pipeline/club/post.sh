#!/bin/bash
# After run_match.sh: team analytics, key-moment strips and tracking clips for one match.
#   bash club/post.sh m2 1 984-3790,4732-7650 Окжетпес "3183,4814,5848,5867,6356,6667" "3165-3190,4795-4825,5828-5872,6340-6362,6650-6672"
# args: match, our team cluster (see out/<m>/teams.jpg), halves, opponent, key moments (video s), clip ranges (video s)
set -euo pipefail
m=$1; ours=$2; halves=$3; opp=$4; moments=$5; clips=$6
cd /kaggle/working/opensport/research-pipeline
o=/kaggle/temp/out/$m; r=/kaggle/temp/rep/$m; v=/kaggle/temp/v/$m.mp4
mkdir -p "$r/moments" "$r/clips"
python club/analyze.py --run "$o" --out "$r" --ours-team "$ours" --halves "$halves" --opp-name "$opp" --events "$o/events.json"
python club/render.py --run "$o" --video "$v" --ours-team "$ours" --out "$r/moments" --times "$moments"
for c in ${clips//,/ }; do
  python club/clip.py --run "$o" --video "$v" --ours-team "$ours" --start "${c%-*}" --end "${c#*-}" --out "$r/clips/${c%-*}.mp4"
done
echo "post $m done"
