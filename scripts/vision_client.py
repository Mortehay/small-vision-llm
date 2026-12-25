"""Sends camera frames to local-vision-service on the asset computer, and keeps the newest boxes that come back."""
import json
import os
import threading
import time

import cv2
import requests
import websocket

RETRY_SECONDS = 5
BOX_SECONDS = 1.0  # older boxes no longer match the picture


class VisionClient:
    def __init__(self, camera, logger, env=os.environ):
        self.url = env.get("VISION_URL", "").rstrip("/")
        self.token = env.get("VISION_TOKEN", "")
        self.enabled = bool(self.url and self.token)
        self.fps = float(env.get("VISION_FPS") or 10)
        self.session = {
            "camera": camera[:60] or "camera",
            "detector": env.get("VISION_DETECTOR") or "rfdetr-medium",
            "vlm": env.get("VISION_VLM") or "qwen3vl-4b",
            "task": env.get("VISION_TASK") or "describe",
            "text": env.get("VISION_TEXT", ""),
            "minutes": int(env.get("VISION_MINUTES") or 60),
        }
        self.log = logger
        self.headers = {"Authorization": f"Bearer {self.token}"}
        self.fresh = threading.Event()
        self.stopping = threading.Event()
        self.frame = None
        self.boxes, self.boxes_at = [], 0.0
        self.watching = False
        self.started = self.ours = False
        self.said = None

    def start(self):
        if not self.enabled:
            self.log.info("Vision: off. Set VISION_URL and VISION_TOKEN in .env to turn it on.")
            return
        threading.Thread(target=self._run, daemon=True).start()

    def offer(self, frame):
        """Never waits: if frames come faster than they can be sent, only the newest is kept."""
        if self.enabled:
            self.frame = frame
            self.fresh.set()

    def draw(self, frame):
        """The frame with the newest boxes, or the frame itself if there are none."""
        if not self.boxes or time.monotonic() - self.boxes_at > BOX_SECONDS:
            return frame
        out = frame.copy()
        height, width = out.shape[:2]
        for b in self.boxes:
            x, y, w, h = b["box"]
            left, top = int(x * width), int(y * height)
            cv2.rectangle(out, (left, top), (int((x + w) * width), int((y + h) * height)), (0, 212, 255), 2)
            label = f"{b['label']} {b['score']:.0%}"
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
            top = max(top, th + 6)
            cv2.rectangle(out, (left, top - th - 6), (left + tw + 4, top), (0, 212, 255), -1)
            cv2.putText(out, label, (left + 2, top - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
        return out

    def close(self):
        self.stopping.set()
        self.fresh.set()
        if self.ours:
            try:
                requests.post(f"{self.url}/api/live/stop", headers=self.headers, timeout=1.5)
            except requests.RequestException:
                pass  # the session ends by itself a minute after the last picture

    def _say(self, text):
        """One log line, and not the same one twice in a row."""
        text = " ".join(str(text).split())
        if text != self.said:
            self.said = text
            self.log.info(f"Vision: {text}")

    def _run(self):
        while not self.stopping.is_set():
            try:
                if not self._session():
                    return
                self._stream()
            except (requests.RequestException, websocket.WebSocketException, OSError, ValueError) as e:
                self._say(f"no connection to {self.url} ({type(e).__name__}); trying again")
            self.watching, self.boxes = False, []
            self.stopping.wait(RETRY_SECONDS)

    def _session(self):
        """Starts one session, or joins the one that is running. A session that has ended is not started again, so image generation gets its turn."""
        r = requests.get(f"{self.url}/api/live", headers=self.headers, timeout=5)
        if r.status_code in (401, 403):
            self._say(f"refused: {r.json().get('error')}")
            return False
        r.raise_for_status()
        if r.json()["state"] in ("waiting", "watching"):
            self.started = True
            return True
        if self.started:
            self._say(f"the session has ended. {r.json()['step']} Turn the camera off and on to start another.")
            return False
        r = requests.post(f"{self.url}/api/live", headers=self.headers, json=self.session, timeout=5)
        if not r.ok:
            self._say(f"can't start: {r.json().get('error')}")
            return False
        self.started = self.ours = True
        return True

    def _stream(self):
        ws = websocket.create_connection(self.url.replace("http", "ws", 1) + "/api/live/pictures", header=self.headers, suppress_origin=True, timeout=10)
        ws.settimeout(None)
        over = threading.Event()
        threading.Thread(target=self._listen, args=(ws, over), daemon=True).start()
        try:
            while not self.stopping.is_set() and not over.is_set():
                if not self.fresh.wait(1):
                    continue
                self.fresh.clear()
                ok, jpeg = cv2.imencode(".jpg", self.frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                if ok:
                    ws.send_binary(jpeg.tobytes())
                # Until the card is free, one picture a second is enough to stay in touch.
                over.wait(1 / self.fps if self.watching else 1)
        finally:
            ws.close()

    def _listen(self, ws, over):
        try:
            while message := ws.recv():
                m = json.loads(message)
                if "boxes" in m:
                    self.boxes, self.boxes_at = m["boxes"], time.monotonic()
                elif "error" in m:
                    self._say(m["error"])
                elif "state" in m:
                    self.watching = m["state"] == "watching"
                    self._say(m["step"])
                elif m.get("event", {}).get("text"):
                    self._say(m["event"]["text"])
        except (websocket.WebSocketException, OSError, ValueError):
            pass
        finally:
            over.set()
