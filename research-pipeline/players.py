"""Players and ball from one COCO detector (RT-DETR, Apache-2.0), plus a playing-surface filter.

football-player-detection.pt and football-ball-detection.pt, trained on broadcast grass, find
0-5 players in 30 frames and the ball in 0-5 of 30 frames of a Brands League match (blue turf,
side cameras); on grass ~14 players per frame and the ball in 10 of 30. RT-DETR + the surface
filter: ~9-10 players per frame and the ball in 21-22 of 30 on the league, ~13 and 19 of 30 on
grass (diagnose_person_detector.py, diagnose_pitch_filter.py, diagnose_ball_rate.py).
"""

from __future__ import annotations

import cv2
import numpy as np
import supervision as sv
import torch
from transformers import AutoImageProcessor, RTDetrForObjectDetection

from config import (
    BALL_DETR_SCORE,
    PLAYER_DETR_MODEL,
    PLAYER_DETR_SCORE,
    SURFACE_CLOSE_PX,
    SURFACE_HUE_TOL,
    SURFACE_MIN_SAT,
    SURFACE_MIN_VAL,
)


def surface_hull(frame: np.ndarray) -> np.ndarray:
    """Outline of the playing surface: the colour of the bottom-middle of the frame, closed over
    lines and players, largest connected region, convex hull."""
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    h, w = hsv.shape[:2]
    sample = hsv[int(h * 0.70):int(h * 0.95), int(w * 0.30):int(w * 0.70)].reshape(-1, 3)
    hue = int(np.median(sample[:, 0]))
    diff = np.abs(hsv[:, :, 0].astype(int) - hue)
    diff = np.minimum(diff, 180 - diff)
    mask = ((diff <= SURFACE_HUE_TOL) & (hsv[:, :, 1] >= SURFACE_MIN_SAT) & (hsv[:, :, 2] >= SURFACE_MIN_VAL))
    mask = cv2.morphologyEx(
        mask.astype(np.uint8), cv2.MORPH_CLOSE,
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (SURFACE_CLOSE_PX, SURFACE_CLOSE_PX)),
    )
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    if n < 2:
        raise RuntimeError("no playing surface colour found in the frame")
    biggest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    points = np.column_stack(np.nonzero(labels == biggest))[:, ::-1]
    return cv2.convexHull(points.astype(np.int32))


def on_surface(boxes: np.ndarray, hull: np.ndarray) -> np.ndarray:
    """Whether the middle of each box's bottom edge (the feet) is on the playing surface."""
    return np.array(
        [cv2.pointPolygonTest(hull, (float((x1 + x2) / 2), float(y2)), False) >= 0 for x1, _, x2, y2 in boxes],
        dtype=bool,
    )


class CocoDetector:
    """RT-DETR on COCO: people on the playing surface, and the ball on image tiles."""

    def __init__(self, device: str):
        self._device = device
        self._processor = AutoImageProcessor.from_pretrained(PLAYER_DETR_MODEL)
        self._model = RTDetrForObjectDetection.from_pretrained(PLAYER_DETR_MODEL).to(device).eval()
        names = self._model.config.id2label
        self._person = next(i for i, n in names.items() if n == "person")
        self._ball = next(i for i, n in names.items() if n == "sports ball")

    def _detect(self, image: np.ndarray, label: int, score: float) -> sv.Detections:
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        inputs = self._processor(images=rgb, return_tensors="pt").to(self._device)
        with torch.no_grad():
            out = self._model(**inputs)
        res = self._processor.post_process_object_detection(out, target_sizes=[rgb.shape[:2]], threshold=score)[0]
        keep = res["labels"] == label
        boxes = res["boxes"][keep].cpu().numpy().reshape(-1, 4)
        return sv.Detections(xyxy=boxes, confidence=res["scores"][keep].cpu().numpy(),
                             class_id=np.zeros(len(boxes), dtype=int))

    def players(self, frame: np.ndarray) -> sv.Detections:
        people = self._detect(frame, self._person, PLAYER_DETR_SCORE)
        if len(people) == 0:
            return people
        return people[on_surface(people.xyxy, surface_hull(frame))]

    def ball(self, image_slice: np.ndarray) -> sv.Detections:
        """Callback for sv.InferenceSlicer: the ball is too small for the whole frame at 640 px."""
        return self._detect(image_slice, self._ball, BALL_DETR_SCORE)
