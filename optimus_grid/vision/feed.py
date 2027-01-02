"""One local video source. The UI can skip previews without blocking intake."""

from __future__ import annotations

from queue import Empty, Full, Queue
from threading import Event, Thread

from .stream import stream


class Feed:
    def __init__(self, path, limit, detector, native=False, motion=False, feedback=False, *,
                 predict=False, tiles=12, hz=5.):
        self.path = path
        self.limit = limit
        self.detector = detector
        self.native = native
        self.motion = motion or feedback or predict
        self.predict, self.tiles, self.hz = predict, tiles, hz
        self.feedback = feedback
        if native:
            from .native import kernel
            kernel()

    def packets(self, delay_ms):
        channel = Queue(maxsize=3)
        stop = Event()

        def run():
            skipped = 0

            def send(packet):
                nonlocal skipped
                while not stop.is_set():
                    try:
                        channel.put_nowait(dict(packet, skipped_previews=skipped))
                        return
                    except Full:
                        try:
                            channel.get_nowait()
                            skipped += 1
                        except Empty:
                            continue

            try:
                for packet in stream(self.path, self.limit, self.detector, delay_ms,
                                     previews=True, stop=stop, native=self.native, motion=self.motion,
                                     feedback=self.feedback, predict=self.predict, tiles=self.tiles, hz=self.hz):
                    send(packet)
            except Exception as exc:
                send(dict(type="error", error=str(exc)))

        producer = Thread(target=run, daemon=True, name="grid-input")
        producer.start()
        try:
            while producer.is_alive() or not channel.empty():
                try:
                    packet = channel.get(timeout=0.25)
                except Empty:
                    continue
                yield packet
                if packet["type"] != "frame":
                    return
        finally:
            stop.set()
            producer.join()
