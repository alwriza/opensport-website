"""Fine-tune T-DEED (SoccerNetBall_challenge1) on our gold set, then compare it with the original
on the held-out matches. Runs on a GPU machine (Kaggle); see kaggle/README.md for the notebook.

    python3 finetune.py --data <dir of export_training.py's tar> --tdeed <T-DEED dir> --work <scratch dir>

1. Frames of the train and val clips, as T-DEED reads them: <work>/frames/<match>/frame<k>.jpg.
2. The published checkpoint, with both of its heads (SoccerNet Ball + SoccerNet). Only the
   SoccerNet Ball head gets a loss: every clip is marked as dataset 1, the way T-DEED's joint
   training marks SoccerNet Ball clips.
3. Training as in T-DEED's train_tdeed.py (AdamW, warm-up + cosine, mixup); the epoch with the
   lowest validation loss is kept, saved in the same format as the original, as model
   SoccerNetBall_opensport, so inference.py and process.py load it the same way.
4. Both models through T-DEED's own inference.py on every test clip, scored with metrics.py
   (the same matching as evaluate.py). Printed, and written to <work>/comparison.json.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
from collections import defaultdict
from types import SimpleNamespace

PIPELINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPELINE)

from config import CLASS_MAP, TDEED_FPS, TDEED_FRAME_WH, TDEED_MODEL, TDEED_THRESHOLD  # noqa: E402
from metrics import CLASSES, Label, Pred, match, prf  # noqa: E402

FINETUNED_MODEL = "SoccerNetBall_opensport"
TOLERANCES_S = [0.48, 1.0]
THRESHOLDS = [0.2, 0.3, 0.4, 0.5]


def extract_frames(clip: str, out_dir: str) -> int:
    if os.path.isdir(out_dir):  # already extracted by an earlier run sharing this frames folder
        return len(os.listdir(out_dir))
    os.makedirs(out_dir)
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-i", clip, "-q:v", "3", "-start_number", "0",
         os.path.join(out_dir, "frame%d.jpg")],
        check=True,
    )
    return len(os.listdir(out_dir))


def model_paths(tdeed: str, model: str) -> tuple[str, str]:
    group = model.split("_")[0]
    return (
        os.path.join(tdeed, "config", group, f"{model}.json"),
        os.path.join(tdeed, "checkpoints", group, model, "checkpoint_best.pt"),
    )


def build_args(config: dict, work: str, lr: float, epochs: int, epoch_frames: int) -> SimpleNamespace:
    crop = config["crop_dim"]
    return SimpleNamespace(
        frame_dir=os.path.join(work, "frames"), store_dir=os.path.join(work, "store"), store_mode="store",
        batch_size=config["batch_size"], clip_len=config["clip_len"], crop_dim=None if crop <= 0 else crop,
        dataset=config["dataset"], radi_displacement=config["radi_displacement"], epoch_num_frames=epoch_frames,
        feature_arch=config["feature_arch"], learning_rate=lr, mixup=config["mixup"], modality=config["modality"],
        num_classes=config["num_classes"], num_epochs=epochs, warm_up_epochs=max(1, epochs // 10),
        temporal_arch=config["temporal_arch"], n_layers=config["n_layers"], sgp_ks=config["sgp_ks"],
        sgp_r=config["sgp_r"], num_workers=config["num_workers"], pretrain=config["pretrain"],
    )


def train(data: str, tdeed: str, work: str, split: dict, lr: float, epochs: int, epoch_frames: int, acc_grad: int,
          keep: str) -> None:
    import numpy as np
    import torch
    from torch.utils.data import DataLoader

    from dataset.frame import ActionSpotDataset
    from model.model import TDEEDModel
    from util.dataset import load_classes
    from torch.optim.lr_scheduler import ChainedScheduler, CosineAnnealingLR, LinearLR

    class SoccerNetBallOnly(torch.utils.data.Dataset):
        """Marks every clip as dataset 1, so only the SoccerNet Ball head gets a loss."""

        def __init__(self, inner):
            self._inner = inner

        def __getitem__(self, i):
            item = self._inner[i]
            item["dataset"] = 1
            return item

        def __len__(self):
            return len(self._inner)

    snb = os.path.join(tdeed, "data", "soccernetball")
    for name in ("train", "val"):
        videos = [
            {"video": m, "num_frames": extract_frames(os.path.join(data, "clips", f"{m}.mp4"), os.path.join(work, "frames", m))}
            for m in split[name]
        ]
        with open(os.path.join(snb, f"{name}.json"), "w") as f:
            json.dump(videos, f)
        print(f"{name}: {videos}", flush=True)
    with open(os.path.join(snb, "labels_path.txt"), "w") as f:
        f.write(os.path.join(data, "labels"))

    base_config_path, base_ckpt = model_paths(tdeed, TDEED_MODEL)
    with open(base_config_path) as f:
        config = json.load(f)
    args = build_args(config, work, lr, epochs, epoch_frames)

    classes = load_classes(os.path.join(snb, "class.txt"))
    pretrain_classes = load_classes(os.path.join(tdeed, "data", "soccernet", "class.txt"))
    common = dict(stride=2, overlap=0.9, radi_displacement=args.radi_displacement, dataset=args.dataset)
    dataset_len = args.epoch_num_frames // args.clip_len
    train_data = SoccerNetBallOnly(ActionSpotDataset(
        classes, os.path.join(snb, "train.json"), args.frame_dir, args.store_dir, "store",
        args.modality, args.clip_len, dataset_len, mixup=args.mixup, **common))
    val_data = SoccerNetBallOnly(ActionSpotDataset(
        classes, os.path.join(snb, "val.json"), args.frame_dir, args.store_dir, "store",
        args.modality, args.clip_len, dataset_len // 4, mixup=False, **common))
    def seed_worker(_):
        # The datasets sample clips with random/numpy; without this every worker repeats the same clips.
        seed = torch.initial_seed() % 2**32
        random.seed(seed)
        np.random.seed(seed)

    # Clips per step = batch_size / acc_grad; the rest is gradient accumulation, as train_tdeed.py does.
    # A 15 GB T4 needs acc_grad = batch_size (one clip per step); a 48 GB card fits more.
    if args.batch_size % acc_grad:
        raise SystemExit(f"--acc-grad {acc_grad} must divide the config batch size {args.batch_size}")
    loader = dict(batch_size=args.batch_size // acc_grad, pin_memory=True, num_workers=args.num_workers, prefetch_factor=2,
                  persistent_workers=True, worker_init_fn=seed_worker)
    train_loader = DataLoader(train_data, shuffle=False, **loader)
    val_loader = DataLoader(val_data, shuffle=False, **loader)

    model = TDEEDModel(device=os.environ["DEVICE"], args=args)
    n_classes = [len(classes) + 1, len(pretrain_classes) + 1]
    model._model.update_pred_head(n_classes)
    model._num_classes = int(np.array(n_classes).sum())
    model.load(torch.load(base_ckpt, map_location=os.environ["DEVICE"]))

    optimizer, scaler = model.get_optimizer({"lr": args.learning_rate})
    steps = len(train_loader) // acc_grad
    scheduler = ChainedScheduler([
        LinearLR(optimizer, start_factor=0.01, end_factor=1.0, total_iters=args.warm_up_epochs * steps),
        CosineAnnealingLR(optimizer, steps * (args.num_epochs - args.warm_up_epochs)),
    ])

    config_path, ckpt = model_paths(tdeed, FINETUNED_MODEL)
    os.makedirs(os.path.dirname(ckpt), exist_ok=True)
    shutil.copy(base_config_path, config_path)

    before = model.epoch(val_loader)
    print(f"val loss before fine-tuning: {before:.5f}", flush=True)
    best = before
    torch.save(model.state_dict(), ckpt)
    history = [{"epoch": -1, "val": before}]
    for epoch in range(args.num_epochs):
        train_loss = model.epoch(train_loader, optimizer, scaler, lr_scheduler=scheduler, acc_grad_iter=acc_grad)
        val_loss = model.epoch(val_loader)
        better = val_loss < best
        if better:
            best = val_loss
            torch.save(model.state_dict(), ckpt)
        history.append({"epoch": epoch, "train": train_loss, "val": val_loss})
        print(f"epoch {epoch}: train {train_loss:.5f} val {val_loss:.5f}{'  best' if better else ''}", flush=True)
    with open(os.path.join(work, "history.json"), "w") as f:
        json.dump(history, f, indent=1)
    if keep == "last":
        # Learning curves: the single validation match is too noisy to pick the epoch (on 8 matches no epoch
        # beat the untrained model on it, so "best" kept the original weights and the test measured nothing).
        torch.save(model.state_dict(), ckpt)
        print(f"kept the last epoch (val {val_loss:.5f}) at {ckpt}", flush=True)
        return
    print(f"kept val loss {best:.5f} at {ckpt}", flush=True)


def run_inference(tdeed: str, model: str, clip: str) -> list[dict]:
    out = os.path.join(tdeed, "inference_output", "results_inference.json")
    if os.path.exists(out):
        os.remove(out)
    subprocess.run(
        [sys.executable, "inference.py", "--model", model, "--video_path", clip,
         "--frame_width", str(TDEED_FRAME_WH[0]), "--frame_height", str(TDEED_FRAME_WH[1]),
         "--inference_threshold", str(TDEED_THRESHOLD)],
        cwd=tdeed, check=True,
    )
    with open(out) as f:
        return json.load(f)["predictions"]


def compare(data: str, tdeed: str, work: str, split: dict) -> None:
    gold = {}
    for m in split["test"]:
        with open(os.path.join(data, "gold", f"{m}.json")) as f:
            gold[m] = [Label(l["t"], l["class"], l["team"]) for l in json.load(f)]

    preds: dict = {}
    for model in (TDEED_MODEL, FINETUNED_MODEL):
        preds[model] = {}
        for m in split["test"]:
            events = run_inference(tdeed, model, os.path.join(data, "clips", f"{m}.mp4"))
            preds[model][m] = [
                Pred(e["frame"] / TDEED_FPS, CLASS_MAP[e["label"]], float(e["confidence"]), None)
                for e in events if CLASS_MAP[e["label"]] is not None
            ]

    report: dict = {}
    for model, by_match in preds.items():
        report[model] = {}
        for tol in TOLERANCES_S:
            for thr in THRESHOLDS:
                counts: dict = defaultdict(lambda: [0, 0, 0])
                per_match = {}
                for m, labels in gold.items():
                    kept = [p for p in by_match[m] if p.confidence >= thr]
                    mc = [0, 0, 0]
                    for label, pred, extra in match(labels, kept, tol):
                        i, cls = (0, label.cls) if pred else (1, extra.cls) if extra else (2, label.cls)
                        counts[cls][i] += 1
                        mc[i] += 1
                    per_match[m] = prf(*mc)
                report[model][f"tol{tol}_thr{thr}"] = {
                    "all": prf(*(sum(counts[c][i] for c in CLASSES) for i in range(3))),
                    "classes": {c: prf(*counts[c]) for c in CLASSES},
                    "matches": per_match,
                }

    with open(os.path.join(work, "comparison.json"), "w") as f:
        json.dump(report, f, indent=1)
    print(f"\n=== held-out matches {split['test']}: F1 (precision / recall) ===")
    for key in report[TDEED_MODEL]:
        line = []
        for model in (TDEED_MODEL, FINETUNED_MODEL):
            a = report[model][key]["all"]
            line.append(f"{a['f1']:.3f} ({a['precision']:.2f}/{a['recall']:.2f})")
        print(f"{key:<16} original {line[0]:<22} fine-tuned {line[1]}")
    key = "tol1.0_thr0.3"
    print(f"\n{key} per match, original -> fine-tuned:")
    for m in split["test"]:
        print(f"  {m}: {report[TDEED_MODEL][key]['matches'][m]['f1']:.3f} -> {report[FINETUNED_MODEL][key]['matches'][m]['f1']:.3f}")
    print(f"{key} per class, original -> fine-tuned:")
    for c in CLASSES:
        print(f"  {c:<9}: {report[TDEED_MODEL][key]['classes'][c]['f1']:.3f} -> {report[FINETUNED_MODEL][key]['classes'][c]['f1']:.3f}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True, help="the opensport/ dir from export_training.py's tar")
    parser.add_argument("--tdeed", required=True, help="T-DEED checkout, patched, with the original checkpoint")
    parser.add_argument("--work", required=True, help="scratch dir for frames and outputs")
    parser.add_argument("--lr", type=float, default=2e-4)
    parser.add_argument("--epochs", type=int, default=10)  # ~20 min each on a T4
    parser.add_argument("--acc-grad", type=int, default=4, help="gradient accumulation steps; batch_size/acc_grad clips per step")
    parser.add_argument("--keep", choices=["best", "last"], default="best", help="checkpoint: lowest val loss, or the last epoch")
    parser.add_argument("--train-matches", type=int, help="train on only the first N training matches (learning curve)")
    parser.add_argument("--epoch-frames", type=int, default=200000, help="frames sampled per epoch")
    a = parser.parse_args()
    if a.epochs < 2:
        raise SystemExit("--epochs must be at least 2 (warm-up, then cosine decay)")

    data, tdeed, work = (os.path.abspath(p) for p in (a.data, a.tdeed, a.work))
    with open(os.path.join(data, "split.json")) as f:
        split = json.load(f)
    if a.train_matches:
        if a.train_matches > len(split["train"]):
            raise SystemExit(f"--train-matches {a.train_matches}: only {len(split['train'])} training matches")
        split["train"] = split["train"][:a.train_matches]
    print(f"split {split}", flush=True)
    os.makedirs(work, exist_ok=True)
    os.chdir(tdeed)  # T-DEED reads data/<dataset>/... relative to its own folder
    sys.path.insert(0, tdeed)
    train(data, tdeed, work, split, a.lr, a.epochs, a.epoch_frames, a.acc_grad, a.keep)
    # The comparison runs inference.py as a subprocess; on a 24 GB card it ran out of memory while this
    # process still held ~20 GB of cached training memory. Release it first.
    import gc
    import torch
    gc.collect()
    torch.cuda.empty_cache()
    compare(data, tdeed, work, split)


if __name__ == "__main__":
    main()
