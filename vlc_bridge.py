# -*- coding: utf-8 -*-
"""
Entente entre le lecteur du Launcher et VLC lancé sans fenêtre (--intf=dummy --extraintf http).

Les deux réagissent aux mêmes touches multimédia. Une seule règle : les touches vont au dernier des deux
qui a joué, et ils ne jouent jamais en même temps.
- Le Launcher démarre une musique : VLC est mis en pause.
- VLC redémarre (VLC_Ctrl, playlist...) : le Launcher se met en pause et rend les touches.
"""
import base64
import json
import threading
import urllib.request

from PyQt6.QtCore import QObject, pyqtSignal

VLC_STATUS_URL = "http://127.0.0.1:8080/requests/status.json"
VLC_PASSWORD = "vlc"
POLL_SECONDS = 0.7


def vlc_request(command: str = "", timeout: float = 0.4) -> str:
    """État de VLC ("playing" | "paused" | "stopped"), ou "" s'il n'est pas joignable."""
    url = VLC_STATUS_URL + (f"?command={command}" if command else "")
    token = base64.b64encode(f":{VLC_PASSWORD}".encode()).decode()
    try:
        req = urllib.request.Request(url, headers={"Authorization": f"Basic {token}"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return str(json.loads(resp.read().decode("utf-8", errors="ignore")).get("state") or "")
    except Exception:
        return ""


class VlcBridge(QObject):
    vlc_took_over = pyqtSignal()   # VLC vient de se remettre à jouer

    def __init__(self, request=vlc_request, parent=None):
        super().__init__(parent)
        self._request = request
        self._wake = threading.Event()
        self._stop = False
        self._claim = False
        self.owns_keys = False      # lu par le hook clavier : simple booléen, jamais bloquant
        self.vlc_state = ""
        self._thread = None

    def start(self):
        if not self._thread:
            self._thread = threading.Thread(target=self._loop, name="VlcBridge", daemon=True)
            self._thread.start()

    def stop(self):
        self._stop = True
        self._wake.set()

    def launcher_started(self):
        """Le Launcher joue : il prend les touches et VLC se tait."""
        self.owns_keys = True
        self._claim = True
        self._wake.set()

    def release(self):
        self.owns_keys = False

    def step(self):
        if self._claim:
            self._claim = False
            self.vlc_state = self._request()
            if self.vlc_state == "playing":
                self._request("pl_forcepause")
                self.vlc_state = "paused"
            return
        if not self.owns_keys:
            return
        state = self._request()
        if state == "playing" and not self._claim:
            self.owns_keys = False
            self.vlc_took_over.emit()
        self.vlc_state = state

    def _loop(self):
        while not self._stop:
            # Rien à surveiller tant que le Launcher n'a pas la main : aucun appel réseau
            self._wake.wait(POLL_SECONDS if self.owns_keys else None)
            self._wake.clear()
            if not self._stop:
                self.step()
