#!/bin/bash
# Assemble the club report on Kaggle: analysis outputs of both matches + report.md -> one HTML file.
#   bash club/build_report.sh     (after analyze.py wrote /kaggle/temp/rep/m1 and /kaggle/temp/rep/m2)
set -euo pipefail
cd /kaggle/working/opensport/research-pipeline
R=/kaggle/temp/report
rm -rf "$R" && mkdir -p "$R"
for m in m1 m2; do
  cp -r /kaggle/temp/rep/$m "$R/$m"
  python club/tables.py "$R/$m/summary.json" --out "$R/$m/tables.md"
done
cp club/report.md "$R/report.md"
cp club/report_method.md "$R/method.md"
mkdir -p /kaggle/working/report
python club/to_html.py "$R/report.md" --out /kaggle/working/report/kyzylzhar_report.html
