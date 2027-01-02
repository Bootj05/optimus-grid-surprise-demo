"""Calibrated virtual cameras, an occluder and a rolling sphere. No vision imports."""

from __future__ import annotations

from dataclasses import dataclass
from math import cos, sin, pi

import cv2
import numpy as np

W, H, F = 576, 324, 430
FPS, COUNT = 20, 101
R = .44
SCENES = ("pass", "bounce", "approach", "empty")


@dataclass(frozen=True)
class Truth:
    center: tuple[float, float] | None
    visible: float
    position: tuple[float, float] | None
    yaw: float
    light: int


def rotation(yaw, pitch):
    c, s, a, b = cos(yaw), sin(yaw), cos(pitch), sin(pitch)
    return np.array([[c, 0, -s], [-s*b, -a, -c*b], [s*a, -b, c*a]])


class Stage:
    """Rasterize two static depth layers with a pinhole projection at 2× resolution."""

    def __init__(self, origin, pitch, yaw):
        self.origin = origin
        self.view = rotation(yaw, pitch)
        self.k = np.array([[2*F, 0, W*1.6], [0, 2*F, H*1.35], [0, 0, 1]])
        self.image = np.full((int(H*2.7), int(W*3.2), 3), (49, 39, 31), np.uint8)

    def xy(self, points):
        q = (np.array(points) - self.origin) @ self.view.T @ self.k.T
        return np.rint(q[:, :2]/q[:, 2:]).astype(np.int32)

    def polygon(self, points, color):
        cv2.fillConvexPoly(self.image, self.xy(points), color, lineType=cv2.LINE_AA)

    def face(self, x, y, z, width, height, color):
        self.polygon([(x, y, z), (x+width, y, z), (x+width, y+height, z), (x, y+height, z)], color)

    def floor(self, x, z, width, length, color):
        self.polygon([(x, 0, z), (x+width, 0, z), (x+width, 0, z+length), (x, 0, z+length)], color)

    def case(self, x, y, z, w, h, depth, color):
        def shade(amount):
            return tuple(min(255, int(v*amount)) for v in color)
        self.polygon([(x, y+h, z), (x+w, y+h, z), (x+w, y+h, z+depth), (x, y+h, z+depth)], shade(1.34))
        side = x+w if x < self.origin[0] else x
        self.polygon([(side, y, z), (side, y+h, z), (side, y+h, z+depth), (side, y, z+depth)], shade(.64))
        self.face(x, y, z, w, h, color)

    def hangar(self, seed):
        rng = np.random.default_rng(seed)
        self.face(-30, 0, 17, 60, 12, (85, 74, 63))
        for x in range(-24, 25, 4):
            self.face(x, 0, 17, .14, 11, (51, 45, 37))
            for y in [4.6, 6.2, 7.8]:
                self.face(x+.2, y, 17, 3.65, 1.48, (167, 146, 118))
                for i in range(3):
                    self.face(x+.24+i*1.2, y+.08, 17, 1.14, 1.31, (217, 202, 177))
            self.face(x+.35, 3.85, 17, 3.25, .08, (234, 237, 224))
        for z in np.arange(16., .8, -.5):
            n = int(74 + z*2.7)
            self.floor(-30, z, 60, 1, (n+12, n+4, n-7))
        for x in range(-16, 17, 2):
            self.floor(x, 1, .023, 16, (69, 61, 54))
        for z in range(2, 17, 2):
            self.floor(-20, z, 40, .026, (64, 59, 52))
        for z in [4.4, 10.1]:
            self.floor(-16, z, 32, .1, (99, 192, 216))
            for x in range(-15, 16):
                self.floor(x+.1, z+.225, .5, .038, (173, 177, 175))
        for x in [-4, 4]:
            self.floor(x, 1, .08, 16, (175, 177, 166))
            for z in np.arange(2, 14, .7):
                self.floor(x-.1, z, .28, .04, (189, 195, 190))
        # Racking, inset crates, edge guards and luminaire strips give the two
        # cameras features at several depths instead of a flat texture card.
        for x in np.arange(-18., 18., 3.):
            for level in range(3):
                y = 1.52*level
                self.face(x, y+.05, 14, 3., 1.42, (44, 38, 35))
                for j in range(3):
                    if rng.random() < .18:
                        continue
                    a = x+.15+j*.92
                    h = rng.uniform(.72, 1.22)
                    color = [(116, 105, 88), (110, 91, 73), (84, 121, 145),
                             (83, 87, 85), (123, 111, 92)][int(rng.integers(5))]
                    self.case(a, y+.17, 13.1, .865, h, .8, color)
                    self.face(a+.35, y+.17, 13.1, .10, h, (142, 143, 138))
                    self.face(a+.05, y+h-.12, 13.1, .23, .17, (202, 200, 187))
                self.face(x, y+.03, 13, 3, .15, (53, 134, 184))
                self.face(x+.2, y+.07, 13, .32, .056, (196, 209, 218))
            self.case(x, 0, 12.96, .13, 4.76, 1.2, (76, 68, 51))
            self.face(x, .12, 12.95, .15, .55, (59, 177, 218))

    def barrier(self, bounce):
        # The bumper is behind the case from the low camera's point of view.
        if bounce:
            self.case(.44, 0, 7.05, .14, .84, 1.4, (60, 145, 177))
        self.case(-.75, .02, 5.25, 1.5, 1.64, 1.25, (85, 83, 62))
        self.face(-.68, .14, 5.24, 1.36, 1.39, (59, 62, 46))
        for i in range(8):
            self.face(-.647+i*.163, .19, 5.24, .12, 1.28, (80, 84, 64))
        for x in [-.756, .64]:
            self.case(x, .04, 5.22, .116, 1.61, .095, (51, 49, 42))
            for i in range(4):
                y = .22+i*.328
                self.polygon([(x, y, 5.2), (x+.115, y+.09, 5.2), (x+.115, y+.236, 5.2),
                              (x, y+.146, 5.2)], (62, 184, 225))
        self.face(-.74, 1.53, 5.21, 1.48, .091, (124, 129, 106))
        self.face(-.73, .04, 5.21, 1.46, .10, (33, 38, 32))
        self.face(-.50, 1.01, 5.21, .53, .3, (196, 203, 195))
        for i in range(6):
            self.face(-.46, 1.068+i*.028, 5.2, .19+.034*(i%3), .018, (84, 79, 67))
        self.face(.36, 1.10, 5.21, .17, .21, (87, 191, 226))


class World:
    """Camera 0 sweeps in yaw. Camera 1 looks over the case from an elevated mount."""

    def __init__(self, scene="pass", camera=0, seed=7):
        if scene not in (*SCENES, "stop", "dual") or camera not in (0, 1):
            raise ValueError("unknown fixture")
        self.scene, self.camera = scene, camera
        self.origin = np.array([0., 1.58, 0.] if camera == 0 else [0., 13., 5.3])
        self.pitch, self.yaw = (.105, 0) if camera == 0 else (1.425, 0.)
        self.k = np.array([[F, 0, W/2], [0, F, H/2], [0, 0, 1]])
        stage = Stage(self.origin, self.pitch, self.yaw)
        stage.hangar(seed)
        if scene != "approach":
            stage.floor(-1.16, 4.9, 2.45, 1.95, (68, 60, 50))
            stage.floor(-.92, 5.12, 1.99, 1.45, (49, 43, 35))
        self.back = cv2.GaussianBlur(stage.image, (5, 5), .95)
        stage.image[:] = 0
        if scene != "approach":
            stage.barrier(scene in ("bounce", "dual"))
        self.front = stage.image
        self.mask = (self.front[:, :, 0] > 0).astype(np.uint8)*255
        self.reference = np.linalg.inv(stage.k @ stage.view)
        self.speed = 2.05 + .03 * (seed % 5)
        self.phase = (seed % 4) * .17

    def render(self, i):
        if not 0 <= i < COUNT:
            raise ValueError("frame outside experiment")
        t = i / FPS
        yaw = self.yaw if self.camera else .115*sin(2*pi*t/5 + self.phase)
        light = 44 if 16 <= i < 32 else 0
        lens = self.k @ rotation(yaw, self.pitch)
        warp = lens @ self.reference
        back = cv2.warpPerspective(self.back, warp, (W, H))
        front = cv2.warpPerspective(self.front, warp, (W, H))
        alpha = cv2.warpPerspective(self.mask, warp, (W, H))
        barrier = alpha > 127
        position, center, visible = None, None, 0.
        if self.scene != "empty":
            x, z = (t-2.5)*self.speed, 7.8
            if self.scene in ("bounce", "dual") and x > 0:
                x = -.88*x
            if self.scene == "stop":
                x = min(0., x)
            if self.scene == "approach":
                x, z = .55, 11.6 - 1.58*t
            position = (x, z)
            ball = np.array([x, R, z]) - self.origin
            point = lens @ ball
            center = tuple(float(v) for v in point[:2]/point[2])
            visible = _sphere(back, barrier, ball, center, lens, (x if self.scene != "approach" else z)/R,
                              self.scene == "approach")
        back = cv2.add(front, cv2.multiply(back, cv2.cvtColor(255-alpha, cv2.COLOR_GRAY2BGR), scale=1/255))
        if self.scene == "dual":
            # A second object rolls towards the camera in front of the case.
            near = np.array([1.54-.25*t, R, 4.65-.36*t]) - self.origin
            projected = lens @ near
            _sphere(back, np.zeros_like(barrier), near, projected[:2]/projected[2], lens, near[2]/R, True)
        if light:
            back = cv2.add(back, (light, light, light, 0))
        return back, Truth(center, visible, position, yaw, light)


def _sphere(image, barrier, ball, center, lens, angle, forward):
    """Ray/sphere intersections, a rolling seam, directional light and contact shadow."""
    cx, cy = center
    margin = int(F*R/np.linalg.norm(ball)*2.1)+3
    x0, y0 = max(0, int(cx)-margin), max(0, int(cy)-margin)
    x1, y1 = min(W, int(cx)+margin), min(H, int(cy)+margin)
    if x0 >= x1 or y0 >= y1:
        return 0.
    yy, xx = np.mgrid[y0:y1, x0:x1]
    patch = image[y0:y1, x0:x1]
    rays = np.stack((xx, yy, np.ones_like(xx)), axis=2) @ np.linalg.inv(lens).T
    floor = rays * ((ball[1]-R) / np.minimum(-.0001, rays[:, :, 1:2]))
    shadow = ((floor[:, :, 0]-ball[0]-.06)/.52)**2 + ((floor[:, :, 2]-ball[2])/.43)**2
    patch[:] = patch * (1 - .63*np.exp(-shadow[:, :, None]*1.3))
    b = rays @ ball
    a = np.sum(rays*rays, axis=2)
    disc = b*b - a*(ball @ ball - R*R)
    hits = disc > 0
    normals = (rays[hits] * ((b[hits]-np.sqrt(disc[hits])) / a[hits])[:, None] - ball)/R
    diffuse = np.maximum(0., normals @ [-.37, .82, -.44])
    light = .61 + .39*diffuse
    albedo = np.tile([22, 105, 250], (len(light), 1))
    axis = [.32, -sin(angle), cos(angle)] if forward else [cos(angle), -sin(angle), .32]
    seam = np.abs(normals @ axis)
    albedo[seam < .058] = [167, 228, 249]
    shine = np.maximum(0., normals @ [-.23, .46, -.855])**28
    patch[hits] = np.clip(albedo * light[:, None] + shine[:, None]*100, 0, 255)
    total = hits.sum()
    # The denominator also includes pixels beyond the sensor boundary.
    if min(x0, y0, W-x1, H-y1) == 0:
        ys, xs = np.mgrid[int(cy)-margin:int(cy)+margin, int(cx)-margin:int(cx)+margin]
        all_rays = np.stack((xs, ys, np.ones_like(xs)), axis=2) @ np.linalg.inv(lens).T
        total = np.sum((all_rays @ ball)**2 > np.sum(all_rays**2, axis=2)*(ball @ ball - R*R))
    return float((hits & ~barrier[y0:y1, x0:x1]).sum()/max(1, total))
