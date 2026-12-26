"""Le maschere: l'app vera lavora ridotta a icona, Jarvis ne ridisegna comandi e testi nella sua finestra."""

from __future__ import annotations

import ctypes
import logging
import os
import re
import subprocess
import threading
import time
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path
from urllib.parse import quote

import psutil

from .registry import ToolError
from .uia import Node, Uia, process_of

log = logging.getLogger("jarvis.masks")
user32 = ctypes.windll.user32
LEAVES = ("button", "link", "check", "radio", "tab", "combo", "field", "document", "text", "item")
# Qui si lavora sul contenuto, che una maschera non può rifare: si apre l'app vera.
REAL_ONLY = re.compile(r"\b(word|excel|powerpoint|onenote|outlook|publisher|access|visual studio|code|cursor|photoshop|illustrator|premiere|"
                       r"after effects|blender|gimp|inkscape|paint|foto|photos|clipchamp|obs|vlc|edge|chrome|firefox|opera|brave|"
                       r"terminale|terminal|powershell|prompt dei comandi|steam|epic games|claude)\b", re.I)
PRIVATE = re.compile(r"keepass|bitwarden|1password|lastpass|dashlane|nordpass|proton pass|credenziali|credential|sicurezza di windows|windows security|"
                     r"autenticator|authenticator|wallet|\bbanc[ao]|\bbank", re.I)
# Le app con tasti a simbolo li descrivono a parole: qui tornano simboli.
SYMBOLS = {name: sign for sign, names in {
    "0": "zero", "1": "uno one", "2": "due two", "3": "tre three", "4": "quattro four", "5": "cinque five", "6": "sei six", "7": "sette seven",
    "8": "otto eight", "9": "nove nine", "+": "più plus", "−": "meno minus", "×": "moltiplicazione multiply", "÷": "divisione divide",
    "=": "uguale equals", ",": "separatore_decimale decimal_separator", "±": "positivo_negativo positive_negative", "%": "percentuale percent",
    "C": "cancella clear", "CE": "cancella_voce clear_entry", "⌫": "backspace", "x²": "quadrato square", "√": "radice_quadrata square_root",
    "1/x": "reciproco reciprocal", "π": "pi_greco pi", "e": "numero_di_eulero euler's_number", "(": "parentesi_aperta left_parenthesis",
    ")": "parentesi_chiusa right_parenthesis", "n!": "fattoriale factorial", "log": "logaritmo log", "ln": "logaritmo_naturale natural_log",
    "mod": "modulo modulo", "|x|": "valore_assoluto absolute_value", "exp": "esponenziale exponential", "10ˣ": "10_elevato_all'esponente ten_to_the_exponent",
    "xʸ": "'x'_elevato_all'esponente 'x'_to_the_exponent", "2ⁿᵈ": "funzione_inversa inverse_function"}.items() for name in names.split()}
SYMBOLS = {name.replace("_", " "): sign for name, sign in SYMBOLS.items()}
# Chiavi e gettoni di accesso non vanno al modello, nemmeno se sono nel titolo di una scheda.
SECRET = re.compile(r"\b(sk|pk|rk|ghp|gho|xox[abp]|glpat|AIza|AKIA|eyJ)[-_]?[\w-]{14,}|\b(?=\w*\d)(?=\w*[a-zA-Z])\w{32,}\b")
_FRAME = re.compile(r"^(riduci a icona|minimize|minimizza)\b|^(sistema|system)$", re.I)     # i pulsanti della cornice
_PLAY = re.compile(r"^(riproduci|play|metti in pausa|pausa|pause)\b", re.I)


class Masks:
    """Una maschera alla volta. Ogni lettura e ogni azione passano dallo stesso lucchetto."""

    def __init__(self, player=None, uia: Uia | None = None):
        self.uia, self.player = uia or Uia(), player
        self.app, self.hwnd, self.kind = "", 0, ""
        self.nodes: dict[str, Node] = {}
        self.steady: set[str] = set()       # in Spotify, i comandi che funzionano anche da ridotto
        self.view: dict = {}
        self.places: dict[str, tuple] = {}
        self.agreed: dict[tuple, list[Node]] = {}
        self._lock = threading.RLock()

    # ---- aprire e chiudere

    def open(self, app: str, hwnd: int) -> dict:
        with self._lock:
            self.release()
            self.app, self.hwnd = app, hwnd
            self.kind = "spotify" if process_name(hwnd) == "spotify.exe" else "generica"
            try:
                end = time.monotonic() + (10 if self.kind == "spotify" else 4)
                while True:     # l'app può essere appena partita: si aspetta che abbia disegnato qualcosa
                    tree = self._tree()
                    enough = self._player(tree) is not None if self.kind == "spotify" else self._active(tree) >= 3
                    if enough or time.monotonic() > end:
                        break
                    time.sleep(.5)
                if not enough and self.kind == "generica":
                    raise ToolError(f"{app} non lascia leggere i suoi comandi: resta aperta la finestra vera.")
                self.places = {n.id: n.rect for n in tree.walk() if len(n.rect) == 4 and n.rect[2] > 0}
                self._hide(self._active(tree))
                return self.refresh()
            except ToolError:
                self.forget()
                raise

    def _hide(self, before: int) -> None:
        user32.ShowWindow(wintypes.HWND(self.hwnd), 6)
        if self.kind == "spotify":
            return
        time.sleep(.6)
        try:
            alive = self._active(self._tree(3)) >= before * .6
        except ToolError:
            alive = False
        if not alive:       # certe app da ridotte si addormentano: resta aperta, ma dietro a tutte
            user32.ShowWindow(wintypes.HWND(self.hwnd), 4)
            user32.SetWindowPos(wintypes.HWND(self.hwnd), wintypes.HWND(1), 0, 0, 0, 0, 0x13)
            time.sleep(.3)

    def show_real(self) -> str:
        app, hwnd = self._need(), self.hwnd
        self.release()
        user32.ShowWindow(wintypes.HWND(hwnd), 9)
        user32.keybd_event(0x12, 0, 0, 0)       # senza Alt premuto Windows rifiuta il primo piano
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(wintypes.HWND(hwnd))
        return app

    def release(self) -> None:
        """Chiude la maschera. L'app resta com'è, nella barra di Windows."""
        with self._lock:
            if self.kind == "spotify" and self.player:
                self.player.stop()
            self.forget()

    def forget(self) -> None:
        self.app, self.hwnd, self.kind = "", 0, ""
        self.nodes, self.view, self.places = {}, {}, {}
        self.agreed.clear()

    def _need(self) -> str:
        if not self.hwnd:
            raise ToolError("Non c'è nessuna maschera aperta.")
        return self.app

    # ---- leggere

    def _tree(self, timeout: float = 8) -> Node:
        if not user32.IsWindow(wintypes.HWND(self.hwnd)):
            raise ToolError(f"{self.app} è stata chiusa.")
        try:
            return self.uia.tree(self.hwnd, timeout=timeout)
        except (TimeoutError, OSError) as e:
            log.info("Lettura di %s: %s", self.app, e)
            raise ToolError(f"{self.app} non risponde.") from None

    @staticmethod
    def _active(tree: Node) -> int:
        return sum(n.active or n.editable for n in content(tree))

    def refresh(self) -> dict:
        with self._lock:
            app = self._need()
            tree = self._tree()
            self.nodes = {}
            body = self._spotify(tree) if self.kind == "spotify" else {"blocks": self._blocks(tree)}
            self.view = {"app": app, "kind": self.kind, **body}
            return self.view

    def _keep(self, node: Node) -> str:
        self.nodes[node.id] = node
        return node.id

    def _blocks(self, tree: Node, most: int = 220) -> list[dict]:
        """Ogni gruppo dell'app diventa un blocco; dentro, chi sta alla stessa altezza finisce sulla stessa riga."""
        blocks: list[tuple[str, list[Node]]] = [("", [])]

        def visit(node: Node, title: str) -> None:
            for c in node.children:
                if c.kind in ("titlebar", "scroll"):
                    continue
                if is_leaf(c):
                    if (c.name or c.value or c.editable or c.kind == "document") and not (c.kind == "text" and c.name in (title, self.app)):
                        blocks[-1][1].append(c)
                    continue
                inner = c.name if c.name != self.app else ""
                box = c.kind in ("group", "list", "grid", "pane", "window") and (c.name or c.kind in ("list", "grid"))
                if box:
                    blocks.append((inner, []))
                visit(c, inner if box else title)
                if box:
                    blocks.append((title, []))
        visit(tree, "")
        blocks = self._join(blocks)
        out, left, seen = [], most, ""
        for title, nodes in blocks:
            nodes = nodes[:left]
            if not nodes:
                continue
            left -= len(nodes)
            if all(self._spot(n) for n in nodes):
                nodes = by_height(nodes, self._spot)
            rows: list[list[Node]] = []
            for n in nodes:
                spot, last = self._spot(n), self._spot(rows[-1][-1]) if rows else None
                same = spot and last and abs(spot[1] + spot[3] / 2 - last[1] - last[3] / 2) < min(spot[3], last[3]) * .5 and spot[0] > last[0]
                if same:
                    rows[-1].append(n)
                else:
                    rows.append([n])
            rows = [r for r in rows if not any(_FRAME.match(n.name) for n in r)]
            if not rows:
                continue
            named = title if title != seen and not (len(nodes) == 1 and nodes[0].name == title) else ""
            seen = title or seen
            out.append({"title": named[:80], "rows": [[self._leaf(n) for n in r] for r in rows]})
        return out

    def _join(self, blocks: list) -> list:
        """Un tastierino diviso in gruppi affiancati (cifre, operatori) torna uno solo."""
        out: list[tuple[str, list[Node]]] = []
        for title, nodes in blocks:
            if not nodes:
                continue
            if out and all(n.kind == "button" and self._spot(n) for n in out[-1][1] + nodes):
                a, b = [[self._spot(n) for n in part] for part in (out[-1][1], nodes)]
                top, bottom = max(min(s[1] for s in a), min(s[1] for s in b)), min(max(s[1] + s[3] for s in a), max(s[1] + s[3] for s in b))
                if bottom - top > max(s[3] for s in b) * .5:
                    out[-1] = ("", out[-1][1] + nodes)
                    continue
            out.append((title, nodes))
        return out

    def _spot(self, n: Node):
        return self.places.get(n.id) or (n.rect if len(n.rect) == 4 and n.rect[2] > 0 and n.rect[0] > -30000 else None)

    def _leaf(self, n: Node) -> dict:
        kind = "text" if n.kind == "item" and not n.active else n.kind
        value = n.value
        if n.kind == "document" or n.kind == "field" and n.editable and not n.value and not n.password:
            try:
                value = self.uia.text(n) if n.kind == "document" else ""
            except Exception:
                value = ""
        node_text = n.shown = value[:6000]
        return {"id": self._keep(n), "kind": kind, "label": n.name[:200], "short": SYMBOLS.get(n.name.lower(), "") if n.kind == "button" else "", "value": node_text, "on": n.on if n.kind in ("check", "radio", "tab", "item", "button") else None,
                "enabled": n.enabled, "write": n.editable and not n.password, "secret": n.password, "lines": n.kind == "document"}

    # ---- Spotify

    @staticmethod
    def _player(tree: Node) -> Node | None:
        """Il gruppo più piccolo con cursore, ripetizione e almeno quattro pulsanti: non dipende dalla lingua."""
        best = None
        for n in tree.all("group"):
            if n.all("slider") and n.all("check") and len(n.all("button")) >= 4:
                best = n
        return best

    def _spotify(self, tree: Node) -> dict:
        now = dict(self.player.now()) if self.player else {}
        controls = self._player(tree)
        if controls is None:
            self.steady = set()
            return {"limited": True, "now": now, "keys": [], "query": "", "sections": [], "library": []}
        keys = [{"id": self._keep(n), "label": n.name, "on": n.on, "enabled": n.enabled} for n in controls.walk() if n.kind in ("button", "check")][:5]
        self.steady = {k["id"] for k in keys}
        # Il brano lo dice prima l'app: Windows, a ogni cambio, resta indietro di qualche istante.
        if song := [x.name for x in self._beside(tree, controls).all("link") if x.name]:
            now |= {"title": song[0], "artist": ", ".join(song[1:4])}
        grids = tree.all("grid")
        inside = {id(x) for g in grids for x in g.walk() if x is not g}
        grids = [g for g in grids if id(g) not in inside]
        sections = [{"title": g.name, "rows": rows} for i, g in enumerate(grids[1:9]) if (rows := self._rows(g, 10 if i else 50))]
        query = next((n.value for n in tree.all("combo") if n.editable), "").replace("+", " ")
        if query and sections:
            sections[0]["title"] = f"Risultati per «{query}»"
            for s in sections[1:]:
                s["title"] = {"Search results": "Altri brani"}.get(s["title"], s["title"])
        return {"limited": False, "now": now, "keys": keys, "query": query, "sections": sections, "library": self._rows(grids[0], 40) if grids else []}

    @staticmethod
    def _beside(tree: Node, controls: Node) -> Node:
        for n in tree.walk():
            if controls in n.children and (i := n.children.index(controls)):
                return n.children[i - 1]
        return Node("group", "", "")

    def _rows(self, grid: Node, most: int) -> list[dict]:
        rows: list[dict] = []
        found = [n for n in grid.children if n.kind == "item"] or [n for n in grid.walk() if n.kind == "item"]
        for item in found:
            buttons = [b for b in item.all("button") if b.name]
            play = next((b for b in buttons if _PLAY.match(b.name)), None)
            links = [x for x in item.all("link") if x.name]
            card = next((b for b in buttons if b is not play and item.name and b.name.startswith(item.name)), None)
            title = item.name if card or not links else links[0].name
            if not title or not (play or card or links):
                continue
            opener = card or links[0] if card or links else None
            # Nelle playlist il titolo non è un collegamento: lo dice il pulsante, «Riproduci Volare di Modugno».
            spoken = _PLAY.sub("", play.name).strip() if play and links and not card else ""
            if spoken and not spoken.startswith(title):
                for x in links:
                    spoken = re.sub(rf"\s+\S{{1,4}}\s+{re.escape(x.name)}.*$", "", spoken)
                title, links = spoken or title, [links[0], *links]
            sub = card.name[len(item.name):].strip() if card else ", ".join(dict.fromkeys(x.name for x in links[1:4]))
            if play:
                self.steady.add(play.id)
            rows.append({"title": title[:120], "sub": sub[:120], "play": self._keep(play) if play else "", "open": self._keep(opener) if opener else ""})
            if len(rows) >= most:
                break
        return rows

    def search(self, words: str) -> dict:
        """Spotify non accetta testo scritto da fuori: la ricerca passa dal suo indirizzo spotify:search."""
        with self._lock:
            self._need()
            if self.kind != "spotify":
                raise ToolError("La ricerca così funziona solo in Spotify: nelle altre app scrivi nel loro campo.")
            words = " ".join(re.sub(r"[^\w\s'’&.,-]", " ", words).split())[:120]
            if not words:
                raise ToolError("Cosa devo cercare?")
            if self.view.get("limited"):
                raise ToolError("Per cercare devo riavviare Spotify: premi «Riavvia Spotify» nella maschera.")
            # Da ridotto Spotify non cambia pagina: per un attimo torna aperto, ma trasparente.
            with unseen(self.hwnd):
                os.startfile("spotify:search:" + quote(words))
                end, found = time.monotonic() + 9, False
                while time.monotonic() < end and not found:
                    time.sleep(.25)
                    view = self.refresh()
                    found = view.get("query", "").lower() == words.lower() and any(s["rows"] for s in view["sections"])
                if found:
                    time.sleep(.6)      # gli ultimi risultati arrivano un attimo dopo i primi
                    view = self.refresh()
            if not found:
                raise ToolError("Spotify non ha risposto alla ricerca.")
            return view

    # ---- agire

    def find(self, target: str) -> Node:
        """Per nome esatto, poi per numero dell'elenco (#12), poi per parte del nome."""
        self._need()
        target = target.strip()
        usable = [n for n in self.nodes.values() if n.active or n.editable]
        low = target.lower()
        if m := re.fullmatch(r"#(\d+)", target):
            order = list(self.nodes.values())
            if 0 < int(m[1]) <= len(order):
                return order[int(m[1]) - 1]
        for test in (lambda n: n.name.lower() == low, lambda n: n.name.lower().startswith(low), lambda n: low in n.name.lower()):
            if low and (hits := [n for n in usable if test(n)]):
                return hits[0]
        raise ToolError(f"In {self.app} non trovo «{target}»: guarda l'elenco con read.")

    def press(self, node: Node) -> None:
        with self._lock:
            app = self._need()
            if not node.enabled:
                raise ToolError(f"«{node.name}» adesso è spento.")
            try:
                if self.kind == "spotify" and node.id not in self.steady:
                    before = self.view["sections"]
                    with unseen(self.hwnd):
                        user32.ShowWindow(wintypes.HWND(self.hwnd), 4)
                        time.sleep(.3)
                        self.uia.press(node)
                        end = time.monotonic() + 4
                        while time.monotonic() < end and self.refresh()["sections"] == before:
                            time.sleep(.3)
                        time.sleep(.5)
                        self.refresh()
                else:
                    self.uia.press(node)
            except LookupError as e:
                raise ToolError(f"In {app} {e}: guarda di nuovo l'elenco.") from None
            except (TimeoutError, OSError):
                raise ToolError(f"{app} non ha accettato il comando su «{node.name}».") from None

    def write(self, node: Node, text: str) -> None:
        with self._lock:
            app = self._need()
            if node.password:
                raise ToolError("Le password le scrivi tu, nell'app vera.")
            if not node.editable:
                raise ToolError(f"In «{node.name}» non si può scrivere da qui.")
            try:
                self.uia.write(node, text)
            except LookupError:
                raise ToolError(f"Il testo in {app} nel frattempo è cambiato: non ho scritto niente.") from None
            except (TimeoutError, OSError, PermissionError, ValueError):
                raise ToolError(f"{app} non accetta il testo da fuori: usa l'app vera.") from None

    def settle(self) -> dict:
        """Dopo un'azione si lascia all'app il tempo di ridisegnarsi, poi si rilegge."""
        time.sleep(.35)
        return self.refresh()

    def describe(self) -> str:
        """La maschera a parole, per il modello."""
        v, number = self.view, {id: i for i, id in enumerate(self.nodes, 1)}
        lines = [f"Maschera di {v['app']}"]
        if v["kind"] == "spotify":
            now = v["now"]
            lines.append(f"In riproduzione: {now['title']}, {now.get('artist', '')} ({'suona' if now.get('playing') else 'in pausa'})" if now.get("title") else "Non sta suonando niente")
            if v["limited"]:
                lines.append("Ricerca e playlist non disponibili finché la persona non preme «Riavvia Spotify» nella maschera.")
            for s in [*v["sections"], {"title": "Libreria", "rows": v["library"]}]:
                if s["rows"]:
                    lines.append(f"[{s['title']}]")
                lines += [f"{r['title']}{' - ' + r['sub'] if r['sub'] else ''} (suona: #{number.get(r['play'], '-')}, apri: #{number.get(r['open'], '-')})" for r in s["rows"][:12]]
        else:
            for b in v["blocks"]:
                if b["title"]:
                    lines.append(f"[{b['title']}]")
                for row in b["rows"]:
                    lines.append(" | ".join(leaf_text(x, number[x["id"]]) for x in row))
        return SECRET.sub("[chiave nascosta]", "\n".join(lines))[:5000]


def leaf_text(x: dict, n: int) -> str:
    if x["kind"] == "text":
        return x["label"] or x["value"]
    state = " (acceso)" if x["on"] else ""
    value = " = password, la scrive la persona" if x["secret"] else f" = {x['value'][:1500]}" if x["value"] not in ("", x["label"]) else ""
    return f"#{n} {x['label'] or x['kind']}{state}{value}"


def is_leaf(n: Node) -> bool:
    if n.kind not in LEAVES:
        return False
    return n.kind != "item" or not any(c.active or c.editable for c in n.walk() if c is not n)


def by_height(nodes: list[Node], spot) -> list[Node]:
    """Come si legge una pagina: dall'alto in basso e, sulla stessa altezza, da sinistra a destra."""
    lines: list[list[Node]] = []
    for n in sorted(nodes, key=lambda n: spot(n)[1] + spot(n)[3] / 2):
        s, last = spot(n), spot(lines[-1][0]) if lines else None
        if last and abs(s[1] + s[3] / 2 - last[1] - last[3] / 2) < min(s[3], last[3]) * .5:
            lines[-1].append(n)
        else:
            lines.append([n])
    return [n for line in lines for n in sorted(line, key=lambda n: spot(n)[0])]


def content(tree: Node):
    for c in tree.children:
        if c.kind != "titlebar":
            yield c
            yield from content(c)


@contextmanager
def unseen(hwnd: int):
    """Finché dura, la finestra c'è ma non si vede; alla fine torna ridotta a icona e com'era."""
    h = wintypes.HWND(hwnd)
    style = user32.GetWindowLongW(h, -20)
    user32.SetWindowLongW(h, -20, style | 0x80000)
    user32.SetLayeredWindowAttributes(h, 0, 0, 2)
    try:
        yield
    finally:
        user32.ShowWindow(h, 6)
        user32.SetLayeredWindowAttributes(h, 0, 255, 2)
        user32.SetWindowLongW(h, -20, style)


def process_name(hwnd: int) -> str:
    try:
        return psutil.Process(process_of(hwnd)).name().lower()
    except psutil.Error:
        return ""


# ---- avviare Spotify in modo che si lasci leggere

def spotify_exe() -> Path | None:
    exe = Path(os.environ.get("APPDATA", "")) / "Spotify" / "Spotify.exe"
    return exe if exe.exists() else None


def spotify_processes() -> list[psutil.Process]:
    return [p for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "spotify.exe"]


def start_spotify() -> None:
    subprocess.Popen([str(spotify_exe()), "--force-renderer-accessibility"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def restart_spotify(hwnd: int) -> None:
    """Chiude Spotify come farebbe la persona, poi lo riapre leggibile. Solo se è la persona a chiederlo."""
    if not spotify_exe():
        raise ToolError("Questa versione di Spotify non si può riaprire in questo modo.")
    user32.PostMessageW(wintypes.HWND(hwnd), 0x10, 0, 0)
    _, alive = psutil.wait_procs(spotify_processes(), 3)
    for p in alive:     # con «riduci nell'area di notifica» la finestra si chiude ma il programma resta
        try:
            p.terminate()
        except psutil.Error:
            pass
    psutil.wait_procs(alive, 3)
    start_spotify()
