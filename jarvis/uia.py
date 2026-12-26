"""Legge e comanda le altre app attraverso l'accessibilità di Windows, la stessa strada dei lettori di schermo."""

from __future__ import annotations

import ctypes
import logging
import queue
import threading
from concurrent.futures import Future
from ctypes import wintypes
from dataclasses import dataclass, field

log = logging.getLogger("jarvis.uia")
KINDS = {50000: "button", 50031: "button", 50011: "button", 50005: "link", 50002: "check", 50013: "radio", 50019: "tab", 50007: "item",
         50029: "item", 50024: "item", 50004: "field", 50030: "document", 50003: "combo", 50020: "text", 50015: "slider", 50028: "grid",
         50008: "list", 50037: "titlebar", 50026: "group", 50033: "pane", 50032: "window", 50006: "image", 50014: "scroll"}
_PROPS = {"type": 30003, "name": 30005, "id": 30000, "enabled": 30010, "rect": 30001, "password": 30019, "value": 30045, "readonly": 30046,
          "toggled": 30086, "selected": 30079, "has_value": 30043, "can_invoke": 30031, "can_toggle": 30041, "can_select": 30036, "can_expand": 30028,
          "role": 30101, "auto": 30011, "css": 30012}


@dataclass
class Node:
    kind: str
    name: str
    id: str
    raw: object = None
    enabled: bool = True
    rect: tuple = ()
    password: bool = False
    value: str = ""
    editable: bool = False
    on: bool | None = None
    active: bool = False        # si può premere
    role: str = ""              # ruolo ARIA, uguale in ogni lingua
    auto: str = ""
    css: str = ""
    shown: str = ""             # il testo come l'ha visto la persona nella maschera
    children: list["Node"] = field(default_factory=list)

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()

    def all(self, *kinds):
        return [n for n in self.walk() if n.kind in kinds]


class Uia:
    """Un filo solo parla con le altre app. Se una si blocca, il filo viene abbandonato e se ne apre un altro."""

    def __init__(self):
        self._jobs: queue.Queue | None = None
        self._lock = threading.Lock()

    def run(self, work, timeout=8):
        with self._lock:
            if self._jobs is None:
                self._jobs = queue.Queue()
                threading.Thread(target=self._serve, args=[self._jobs], daemon=True, name="maschere").start()
            jobs, answer = self._jobs, Future()
            jobs.put((work, answer))
        try:
            return answer.result(timeout)
        except TimeoutError:
            with self._lock:
                if self._jobs is jobs:
                    self._jobs = None
            jobs.put(None)
            raise TimeoutError("l'app non risponde") from None

    @staticmethod
    def _serve(jobs: queue.Queue) -> None:
        import comtypes
        import comtypes.client
        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass        # comtypes, importato qui per la prima volta, ha già preparato questo filo
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as lib
        ui = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=lib.IUIAutomation)
        while job := jobs.get():
            work, answer = job
            try:
                answer.set_result(work(ui, lib))
            except comtypes.COMError as e:      # l'elemento non c'è più, o l'app si è chiusa
                answer.set_exception(OSError(e.text or "l'app non risponde"))
            except BaseException as e:
                answer.set_exception(e)
            del work, answer, job

    def tree(self, hwnd: int, limit: int = 4000, timeout: float = 8) -> Node:
        def read(ui, lib):
            cache = ui.CreateCacheRequest()
            for p in _PROPS.values():
                cache.AddProperty(p)
            cache.TreeScope = lib.TreeScope_Subtree
            cache.TreeFilter = ui.ControlViewCondition
            left = [limit]

            def convert(e) -> Node:
                left[0] -= 1
                get = {k: e.GetCachedPropertyValue(p) for k, p in _PROPS.items()}
                kind = KINDS.get(get["type"], "other")
                on = get["toggled"] == 1 if get["can_toggle"] else bool(get["selected"]) if get["can_select"] else None
                node = Node(kind, (get["name"] or "").strip(), ".".join(map(str, get["id"] or ())), e, bool(get["enabled"]),
                            tuple(get["rect"] or ()), bool(get["password"]), "" if get["password"] else get["value"] or "",
                            bool(get["has_value"]) and not get["readonly"], on,
                            bool(get["can_invoke"] or get["can_toggle"] or get["can_select"] or get["can_expand"]),
                            role=get["role"] or "", auto=get["auto"] or "", css=get["css"] or "")
                kids = e.GetCachedChildren()
                for i in range(kids.Length if kids else 0):
                    if left[0] <= 0:
                        break
                    node.children.append(convert(kids.GetElement(i)))
                return node
            return convert(ui.ElementFromHandleBuildCache(hwnd, cache))
        return self.run(read, timeout)

    def press(self, node: Node) -> None:
        def do(ui, lib):
            e = node.raw
            if (e.CurrentName or "").strip() != node.name:
                raise LookupError("il pulsante è cambiato")
            for pattern, face, act in ((10000, lib.IUIAutomationInvokePattern, "Invoke"), (10015, lib.IUIAutomationTogglePattern, "Toggle"),
                                       (10010, lib.IUIAutomationSelectionItemPattern, "Select"), (10005, lib.IUIAutomationExpandCollapsePattern, "Expand"),
                                       (10018, lib.IUIAutomationLegacyIAccessiblePattern, "DoDefaultAction")):
                if found := e.GetCurrentPattern(pattern):
                    p = found.QueryInterface(face)
                    if act == "Expand" and p.CurrentExpandCollapseState == 1:
                        act = "Collapse"
                    getattr(p, act)()
                    return
            raise LookupError("questo elemento non si può premere")
        self.run(do)

    def write(self, node: Node, text: str) -> None:
        def do(ui, lib):
            if node.raw.CurrentIsPassword:
                raise PermissionError("password")
            box = node.raw.GetCurrentPattern(10002).QueryInterface(lib.IUIAutomationValuePattern)
            # In un'app a schede lo stesso riquadro può ormai mostrare un altro documento.
            if (box.CurrentValue or "") != node.value:
                raise LookupError("il testo è cambiato")
            box.SetValue(text)
        self.run(do)

    def scrolled(self, node: Node, to_end: bool = False) -> float:
        """A che punto è il riquadro che scorre attorno all'elemento, da 0 a 100. Con to_end lo porta in fondo."""
        def do(ui, lib):
            e = node.raw
            for _ in range(5):
                if e and e.GetCurrentPropertyValue(30034):
                    bar = e.GetCurrentPattern(10004).QueryInterface(lib.IUIAutomationScrollPattern)
                    if bar.CurrentVerticallyScrollable:
                        if to_end:
                            bar.SetScrollPercent(-1, 100)
                        return bar.CurrentVerticalScrollPercent
                e = ui.ControlViewWalker.GetParentElement(e) if e else None
            return 100.0
        return self.run(do)

    def focus(self, node: Node) -> bool:
        def do(ui, lib):
            node.raw.SetFocus()
            return bool(node.raw.CurrentHasKeyboardFocus)
        return self.run(do)

    def value(self, node: Node) -> str:
        return self.run(lambda ui, lib: node.raw.GetCurrentPattern(10002).QueryInterface(lib.IUIAutomationValuePattern).CurrentValue or "")

    def text(self, node: Node, limit: int = 6000) -> str:
        def do(ui, lib):
            found = node.raw.GetCurrentPattern(10014)
            return found.QueryInterface(lib.IUIAutomationTextPattern).DocumentRange.GetText(limit) if found else node.value
        return self.run(do)


def process_of(hwnd: int) -> int:
    pid = wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    return pid.value
