"""NanoDet-Plus 416 CPU adapter. Model spec and attribution in docs/vision/README.md."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
import onnxruntime as ort

from .assets import DIGEST, WEIGHTS, checksum
from .grid import Snapshot


CLASSES = (
    "person,bicycle,car,motorcycle,airplane,bus,train,truck,boat,traffic light,fire hydrant,stop sign,"
    "parking meter,bench,bird,cat,dog,horse,sheep,cow,elephant,bear,zebra,giraffe,backpack,umbrella,"
    "handbag,tie,suitcase,frisbee,skis,snowboard,sports ball,kite,baseball bat,baseball glove,skateboard,"
    "surfboard,tennis racket,bottle,wine glass,cup,fork,knife,spoon,bowl,banana,apple,sandwich,orange,"
    "broccoli,carrot,hot dog,pizza,donut,cake,chair,couch,potted plant,bed,dining table,toilet,tv,laptop,"
    "mouse,remote,keyboard,cell phone,microwave,oven,toaster,sink,refrigerator,book,clock,vase,scissors,"
    "teddy bear,hair drier,toothbrush"
).split(",")


@dataclass(frozen=True)
class Detection:
    label: str
    confidence: float
    box: tuple[int, int, int, int]


class NanoDet:
    threshold = 0.50

    def __init__(self):
        if not WEIGHTS.is_file() or checksum(WEIGHTS) != DIGEST:
            raise ValueError("Voer eerst python3 demo.py vision-setup uit voor NanoDet.")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.log_severity_level = 3  # Old graph initializers generate warnings.
        self.net = ort.InferenceSession(str(WEIGHTS), options, providers=["CPUExecutionProvider"])
        self.name = self.net.get_inputs()[0].name

    def __call__(self, snapshot: Snapshot) -> tuple[Detection, ...]:
        if not isinstance(snapshot, Snapshot):
            raise TypeError("recognition requires an immutable model snapshot")
        h, w = snapshot.height, snapshot.width
        scale = 416 / max(h, w)
        rw, rh = max(1, round(w * scale)), max(1, round(h * scale))
        left, top = (416 - rw) // 2, (416 - rh) // 2
        rgb = np.zeros((416, 416, 3), np.float32)
        rgb[top:top + rh, left:left + rw] = cv2.resize(snapshot.image(), (rw, rh))[:, :, ::-1]
        rgb -= (103.53, 116.28, 123.675)
        rgb /= (57.375, 57.12, 58.395)
        inputs = np.ascontiguousarray(rgb.transpose(2, 0, 1)[None])
        outs = self.net.run(None, {self.name: inputs})
        # Match heads by shape, independent of ONNX output ordering.
        heads = {a.shape[1:]: a[0] for a in outs}
        boxes, scores, classes = [], [], []
        for stride in (8, 16, 32):
            side = 416 // stride
            labels = heads[(side * side, 80)]
            anchors = np.flatnonzero(labels.max(axis=1) > self.threshold)
            if not len(anchors):
                continue
            logits = heads[(side * side, 32)][anchors].reshape(-1, 4, 8)
            probs = np.exp(logits - logits.max(axis=2, keepdims=True))
            distances = (probs @ np.arange(8, dtype=np.float32)) / probs.sum(axis=2) * stride
            xy = np.column_stack((anchors % side, anchors // side)) * stride + (stride - 1) / 2
            corners = np.column_stack((xy - distances[:, :2], xy + distances[:, 2:]))
            corners -= (left, top, left, top)
            corners *= (w / rw, h / rh, w / rw, h / rh)
            corners = np.rint(np.clip(corners, 0, (w, h, w, h))).astype(int)
            for row, (x, y, x2, y2) in zip(labels[anchors], corners.tolist()):
                if x < x2 and y < y2:
                    boxes.append([x, y, x2 - x, y2 - y])
                    scores.append(float(row.max()))
                    classes.append(int(row.argmax()))
        if not boxes:
            return ()
        keep = cv2.dnn.NMSBoxesBatched(boxes, scores, classes, self.threshold, 0.6)
        return tuple(Detection(CLASSES[classes[i]], round(scores[i], 4), (x, y, x + width, y + height))
                     for i in keep for x, y, width, height in [boxes[i]])
