"""Il browser di Jarvis: una finestra con schede, barra a tema e il motore di Edge già presente in Windows.

Gira in un programma a parte. Riceve una richiesta JSON per riga e risponde allo stesso modo; se Jarvis si chiude,
il browser resta aperto e si usa a mano.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import threading
from pathlib import Path
from urllib.parse import quote_plus, urlsplit

import clr

LIB = Path(importlib.util.find_spec("webview").origin).parent / "lib"
for assembly in ("System.Windows.Forms", "System.Drawing", str(LIB / "Microsoft.Web.WebView2.Core.dll"),
                 str(LIB / "Microsoft.Web.WebView2.WinForms.dll")):
    clr.AddReference(assembly)

import System  # noqa: E402
import System.Windows.Forms as Forms  # noqa: E402
from Microsoft.Web.WebView2 import Core  # noqa: E402
from Microsoft.Web.WebView2.WinForms import CoreWebView2CreationProperties, WebView2  # noqa: E402
from System import Action, String  # noqa: E402
from System.Drawing import Bitmap, Color, Graphics, Icon, Pen, Point, Size  # noqa: E402
from System.Threading.Tasks import Task  # noqa: E402

from .tools.theme import frame  # noqa: E402

PAGES = Path(__file__).parent.parent / "web" / "browser"
SCRIPT = (PAGES / "page.js").read_text("utf-8")
DARK = (PAGES / "dark.js").read_text("utf-8")
NIGHT = Color.FromArgb(11, 24, 38)
BAR = 88


def icon():
    """Il cerchio turchese di Jarvis, disegnato al momento."""
    image = Bitmap(32, 32)
    brush = Graphics.FromImage(image)
    brush.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias
    glow = Color.FromArgb(92, 232, 228)
    brush.DrawEllipse(Pen(glow, 3.0), 9, 9, 14, 14)
    brush.DrawArc(Pen(glow, 2.0), 2, 2, 28, 28, -60, 200)
    return Icon.FromHandle(image.GetHicon())


def address(text: str) -> str:
    """Quello che si scrive nella barra: un indirizzo, oppure parole da cercare."""
    text = text.strip()
    if text.lower().startswith(("http://", "https://")):
        return text
    if " " not in text and "." in text.strip(".") and "://" not in text and ":" not in text.split("/")[0]:
        return "https://" + text
    return "https://www.google.com/search?q=" + quote_plus(text)


class Tab:
    def __init__(self, view):
        self.view, self.title, self.url, self.loading = view, "Nuova scheda", "", False
        self.settled = threading.Event()


class Window:
    def __init__(self, data: str, hidden: bool):
        self.data, self.tabs, self.current, self.waiting = data, [], None, []
        self.light_file = Path(data) / "siti-chiari"      # c'è solo se la persona non vuole i siti scuri
        self.dark = not self.light_file.exists()
        self.form = Forms.Form()
        self.form.Text = "Jarvis Browser"
        self.form.Icon = icon()
        self.form.BackColor = NIGHT
        self.form.MinimumSize = Size(560, 420)
        self.form.Size = Size(1280, 860)
        self.form.StartPosition = Forms.FormStartPosition.CenterScreen
        self.form.AutoScaleMode = Forms.AutoScaleMode.Dpi
        if hidden:      # per le prove: fuori dallo schermo, senza disturbare
            self.form.StartPosition = Forms.FormStartPosition.Manual
            self.form.Location, self.form.ShowInTaskbar = Point(-6000, 0), False
        self.bar = self._view(web=False)
        self.bar.CoreWebView2InitializationCompleted += self._bar_ready
        self.form.Resize += lambda s, e: self._arrange()
        self.form.Shown += lambda s, e: self._start()
        self.full = False

    def _view(self, web: bool):
        view = WebView2()
        properties = CoreWebView2CreationProperties()
        properties.UserDataFolder = self.data
        view.CreationProperties = properties
        view.DefaultBackgroundColor = NIGHT
        self.form.Controls.Add(view)
        return view

    def _start(self) -> None:
        frame(self.form.Handle.ToInt64())
        self._arrange()
        self.bar.EnsureCoreWebView2Async(None)

    def _arrange(self) -> None:
        w, h = self.form.ClientSize.Width, self.form.ClientSize.Height
        top = 0 if self.full else BAR * self.form.DeviceDpi // 96
        self.bar.SetBounds(0, 0, w, top)
        if self.current:
            self.current.view.SetBounds(0, top, w, max(0, h - top))

    def _bar_ready(self, sender, e) -> None:
        if not e.IsSuccess:
            say({"event": "failed", "error": str(e.InitializationException.Message)})
            self.form.Close()
            return
        core = self.bar.CoreWebView2
        core.Settings.AreDevToolsEnabled = core.Settings.AreDefaultContextMenusEnabled = False
        core.WebMessageReceived += lambda s, a: self._from_bar(json.loads(a.WebMessageAsJson))
        core.NavigationCompleted += lambda s, a: self._ready()
        core.NavigateToString((PAGES / "bar.html").read_text("utf-8"))

    def _ready(self) -> None:
        if not self.tabs:
            self.new_tab()
        self.show_state()

    # Schede

    def new_tab(self, url: str = "") -> Tab:
        tab = Tab(self._view(web=True))
        self.tabs.append(tab)
        tab.view.CoreWebView2InitializationCompleted += lambda s, e: self._tab_ready(tab, url, e)
        tab.view.KeyDown += lambda s, e: self._key(e)
        self.select(tab)
        tab.view.EnsureCoreWebView2Async(None)
        return tab

    def _tab_ready(self, tab: Tab, url: str, e) -> None:
        if not e.IsSuccess:
            tab.title = "Scheda non riuscita"
            tab.settled.set()
            return
        core = tab.view.CoreWebView2
        core.Settings.IsWebMessageEnabled = False       # le pagine non parlano con la barra né con Jarvis
        core.Profile.PreferredColorScheme = Core.CoreWebView2PreferredColorScheme.Dark

        def changed(*_):
            tab.title, tab.url = core.DocumentTitle or "Nuova scheda", core.Source if core.Source.startswith("http") else ""
            self.show_state()

        def starting(_, a):
            # Le pagine possono andare solo sul web: niente file del computer.
            if a.Uri.split(":")[0].lower() not in ("http", "https", "about", "data", "blob"):
                a.Cancel = a.Uri.lower().startswith("file:")
                return
            tab.loading = True
            tab.settled.clear()
            self.show_state()

        def finished(*_):
            tab.loading = False
            self._shade(tab)        # alcuni siti mettono lo sfondo solo alla fine
            tab.settled.set()
            changed()

        def popup(_, a):
            a.Handled = True
            if a.Uri.startswith(("http://", "https://")):
                self.new_tab(a.Uri)

        def fullscreen(*_):
            self.full = core.ContainsFullScreenElement
            self.form.FormBorderStyle = getattr(Forms.FormBorderStyle, "None") if self.full else Forms.FormBorderStyle.Sizable
            self.form.WindowState = Forms.FormWindowState.Maximized if self.full else Forms.FormWindowState.Normal
            self._arrange()

        core.DocumentTitleChanged += changed
        core.SourceChanged += changed
        core.NavigationStarting += starting
        core.NavigationCompleted += finished
        core.DOMContentLoaded += lambda s, e: self._shade(tab)
        core.NewWindowRequested += popup
        core.ContainsFullScreenElementChanged += fullscreen
        if url:
            core.Navigate(url)
        else:
            core.NavigateToString((PAGES / "start.html").read_text("utf-8"))

    def _shade(self, tab: Tab) -> None:
        core = tab.view.CoreWebView2
        if core and tab in self.tabs:
            core.ExecuteScriptAsync(f"({DARK})({str(self.dark).lower()})")

    def set_dark(self, on: bool) -> None:
        self.dark = on
        self.light_file.unlink(missing_ok=True) if on else self.light_file.touch()
        for tab in self.tabs:
            self._shade(tab)
        self.show_state()

    def select(self, tab: Tab) -> None:
        self.current = tab
        self._arrange()
        for other in self.tabs:
            other.view.Visible = other is tab
        self.show_state()

    def close_tab(self, tab: Tab) -> None:
        at = self.tabs.index(tab)
        self.tabs.remove(tab)
        self.form.Controls.Remove(tab.view)
        tab.view.Dispose()
        if not self.tabs:
            self.form.Close()
        elif tab is self.current:
            self.select(self.tabs[min(at, len(self.tabs) - 1)])
        else:
            self.show_state()

    def go(self, text: str) -> None:
        url = address(text)
        if self.current and self.current.view.CoreWebView2:
            self.current.settled.clear()
            self.current.view.CoreWebView2.Navigate(url)
        else:
            self.new_tab(url)

    def show_state(self) -> None:
        core = self.bar.CoreWebView2
        if core is None:
            return
        page = self.current and self.current.view.CoreWebView2
        self.form.Text = f"{self.current.title} - Jarvis Browser" if self.current else "Jarvis Browser"
        core.PostWebMessageAsJson(json.dumps({
            "tabs": [{"title": t.title, "on": t is self.current, "loading": t.loading} for t in self.tabs],
            "url": self.current.url if self.current else "", "dark": self.dark,
            "back": bool(page and page.CanGoBack), "forward": bool(page and page.CanGoForward)}))

    def _from_bar(self, m: dict) -> None:
        what, at = m.get("do"), m.get("n", 0)
        if what == "go" and m.get("text", "").strip():
            self.go(m["text"])
            self.current.view.Focus()
        elif what == "new":
            self.new_tab()
            self._address()
        elif what in ("select", "close") and 0 <= at < len(self.tabs):
            (self.select if what == "select" else self.close_tab)(self.tabs[at])
        elif what == "dark":
            self.set_dark(not self.dark)
        elif what in ("back", "forward", "reload"):
            self.step(what)

    def step(self, what: str) -> None:
        core = self.current.view.CoreWebView2
        if core:
            {"back": core.GoBack, "forward": core.GoForward, "reload": core.Reload}[what]()

    def _address(self) -> None:
        self.bar.Focus()
        self.bar.CoreWebView2.PostWebMessageAsJson('{"focus": true}')

    def _key(self, e) -> None:
        action = {Forms.Keys.T: self.new_tab, Forms.Keys.W: lambda: self.close_tab(self.current),
                  Forms.Keys.L: self._address}.get(e.KeyCode) if e.Control else None
        if action:
            e.Handled = True
            self.form.BeginInvoke(Action(action))

    # Richieste di Jarvis: arrivano da un altro filo

    def ui(self, work, timeout=15):
        """Esegue nel filo della finestra e aspetta il risultato."""
        box, done = [], threading.Event()

        def run():
            try:
                box.append((True, work()))
            except Exception as e:
                box.append((False, e))
            done.set()
        self.form.BeginInvoke(Action(run))
        if not done.wait(timeout):
            raise TimeoutError("la finestra non risponde")
        ok, value = box[0]
        if not ok:
            raise value
        return value

    def script(self, call: str, timeout=10):
        box, done = [], threading.Event()

        def finished(task):
            box.append(None if task.IsFaulted else task.Result)
            done.set()

        def begin():
            core = self.current.view.CoreWebView2
            task = core.ExecuteScriptAsync(f"({SCRIPT})({call})")
            task.ContinueWith(Action[Task[String]](finished))
            return task     # il riferimento resta vivo finché non finisce
        self.ui(begin)
        if not done.wait(timeout):
            raise TimeoutError("la pagina non risponde")
        return json.loads(box[0] or "null")

    def settle(self, timeout=12) -> dict:
        tab = self.ui(lambda: self.current)
        tab.settled.wait(timeout)
        return {"title": tab.title, "url": tab.url, "loading": not tab.settled.is_set()}

    def request(self, m: dict):
        what = m["do"]
        if what == "open":
            self.ui(lambda: self.new_tab(address(m["text"])) if m.get("new") and self.current.url else self.go(m["text"]))
            self.ui(self._front)
            return self.settle()
        if what in ("back", "forward", "reload"):
            self.ui(lambda: self.step(what))
            threading.Event().wait(.4)
            return self.settle()
        if what == "tabs":
            return self.ui(lambda: [{"title": t.title, "on": t is self.current} for t in self.tabs])
        if what in ("select", "close_tab"):
            def pick():
                at = m.get("n") or self.tabs.index(self.current) + 1
                if not 1 <= at <= len(self.tabs):
                    raise ValueError(f"Le schede sono {len(self.tabs)}.")
                (self.select if what == "select" else self.close_tab)(self.tabs[at - 1])
            return self.ui(pick)
        if what == "new_tab":
            return self.ui(lambda: self.new_tab() and None)
        if what in ("dark_on", "dark_off"):
            return self.ui(lambda: self.set_dark(what == "dark_on"))
        if what == "quit":
            return self.ui(self.form.Close)
        if what == "page":
            return {**(self.script(json.dumps(m["call"])) or {}), "host": urlsplit(self.current.url).hostname or ""}
        raise ValueError("Richiesta sconosciuta")

    def _front(self) -> None:
        if self.form.WindowState == Forms.FormWindowState.Minimized:
            self.form.WindowState = Forms.FormWindowState.Normal
        self.form.TopMost = True    # porta davanti senza rubare la tastiera
        self.form.TopMost = False


_out = threading.Lock()


def say(message: dict) -> None:
    try:
        with _out:
            sys.stdout.write(json.dumps(message, ensure_ascii=True) + "\n")
            sys.stdout.flush()
    except (OSError, ValueError, AttributeError):
        pass    # Jarvis non c'è più: il browser continua


def main() -> None:
    window = Window(sys.argv[1], "--fuori-schermo" in sys.argv)

    def listen():
        while not (window.tabs and window.tabs[0].settled.wait(.2)):
            if window.form.IsDisposed:
                return
            threading.Event().wait(.1)
        say({"event": "ready"})
        for line in sys.stdin or []:
            m = json.loads(line)
            try:
                answer = {"ok": True, "value": window.request(m)}
            except Exception as e:
                answer = {"ok": False, "error": str(e)}
            say({"id": m["id"], **answer})
    threading.Thread(target=listen, daemon=True).start()
    Forms.Application.Run(window.form)


if __name__ == "__main__":
    ui = System.Threading.Thread(System.Threading.ThreadStart(main))
    ui.SetApartmentState(System.Threading.ApartmentState.STA)
    ui.Start()
    ui.Join()
