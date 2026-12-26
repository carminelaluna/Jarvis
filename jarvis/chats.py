"""Discord e Claude: la struttura delle loro finestre, letta dai ruoli standard e non dalla lingua o dai colori."""

from __future__ import annotations

import re

from .uia import Node

_UNREAD = re.compile(r"^(unread|non lett\w*|da leggere|\d+ (mention|menzion|new|nuov))|\b\d+ (mentions?|menzion[ei])\b|in attesa del tuo intervento|awaiting|needs", re.I)
_TIME = re.compile(r"((?:(?:oggi|ieri|today|yesterday)\D{0,8}|\d{1,4}[/.-]\d{1,2}[/.-]\d{2,4},?\s*)?\d{1,2}[:.]\d{2}(?:\s?[AP]M)?)\s*$", re.I)
_CLAUDE = re.compile(r"^claude\b[^:]{0,30}:", re.I)
_PERMIT = re.compile(r"^(consenti|nega|autorizza|approva|rifiuta|allow|deny|approve|reject)\b", re.I)
_STOP = re.compile(r"^(interrompi|stop)\b", re.I)


_COUNT = re.compile(r"\b\d+\+? (unread|mentions?|menzion\w*|messagg\w* non lett\w*)|\bunread\b|non lett", re.I)


def _server(name: str) -> str:
    """Discord legge i server come «Nome, folder , 3 unread mentions»: resta il nome."""
    name = re.sub(r"\s*,?\s*\b\d+\+? (unread|mentions?|menzion|messagg).*$", "", name, flags=re.I)
    return re.sub(r"\s*,\s*(folder|cartella)\b[\s,]*$", "", name, flags=re.I).strip(" ,")[:80] or "Server"


LABELS = {"mute": "Microfono muto", "disattiva microfono": "Microfono muto", "deafen": "Audio spento", "silenzia audio": "Audio spento"}


def box(tree: Node) -> Node | None:
    """La casella in cui si scrive: l'ultimo campo di testo su più righe."""
    return next((n for n in reversed(list(tree.walk())) if n.role == "textbox" and n.kind in ("field", "document", "group") and n.editable), None)


def skip(node: Node, *roots: Node):
    """Tutti i nodi, senza entrare nei rami indicati."""
    if any(node is r for r in roots):
        return
    yield node
    for c in node.children:
        yield from skip(c, *roots)


class Page:
    """Il contenuto di un messaggio in blocchi: paragrafi, titoli, elenchi, codice, tabelle, attività."""

    def __init__(self):
        self.blocks: list[dict] = []
        self._low = None        # dove finisce l'ultimo testo, per capire quando comincia un altro paragrafo

    def text(self, name: str, rect=(), style: str = "") -> None:
        if not name:
            return
        top, low = (rect[1], rect[1] + rect[3]) if len(rect) == 4 and rect[3] > 0 else (None, None)
        last = self.blocks[-1] if self.blocks else None
        if last and last["t"] == "p" and not last.get("closed"):
            before = last["runs"][-1][1]
            if top is not None and self._low is not None:
                fresh = top > self._low + 5 or top < self._low - 400
            else:
                fresh = before[-1:] in ".!?:" and name[:1].isupper()
        else:
            fresh = True
        if fresh:
            self.open("p")
        self.run(name, style)
        self._low = low

    def open(self, kind: str) -> None:
        if self.blocks:
            self.blocks[-1]["closed"] = True
        self.blocks.append({"t": kind, "runs": []})
        self._low = None

    def run(self, name: str, style: str = "") -> None:
        runs = self.blocks[-1]["runs"]
        if runs and runs[-1][1][-1:] not in " (\n«“" and name[0] not in " .,;:!?)»”\n":
            if style:
                runs[-1][1] += " "      # lo spazio sta fuori dal riquadro del codice
            else:
                name = " " + name
        runs.append([style, name])

    def inline(self, node: Node) -> None:
        for c in node.children:
            if c.kind == "text" and not c.children:
                if c.name:
                    self.run(c.name)
            elif c.role == "code":
                self.run(" ".join(x.name for x in c.walk() if x is not c and x.name) or c.name or " ", "code")
            elif c.kind == "link" and c.name:
                self.run(c.name, "link")
            elif c.role == "list":
                self.read(c)
            elif c.kind != "button":
                self.inline(c)

    def read(self, node: Node) -> None:
        for c in node.children:
            self.take(c)

    def take(self, c: Node) -> None:
        if c.role in ("toolbar", "time", "separator") or "sr-only" in c.css:
            return
        if c.kind == "group" and c.name and len(c.all("button")) > 2:
            return      # la barretta che Discord mostra passando sopra un messaggio
        if "group/status" in c.css:
            said = next((x.name for s in c.walk() if s.role == "status" for x in s.walk() if x.name), "") or next((x.name for x in c.walk() if x.name), "")
            if said:
                self.open("act")
                self.run(said[:160])
        elif c.role == "heading":
            self.open("h")
            self.run(c.name) if c.name else self.inline(c)
        elif c.role == "listitem":
            self.open("li")
            self.inline(c)
            if not self.blocks[-1]["runs"] and c.name:
                self.run(c.name)
        elif c.role == "row":
            cells = [" ".join(x.name for x in cell.walk() if x.name and not x.children) or cell.name for cell in c.children]
            if any(cells):
                self.open("tr")
                self.blocks[-1]["runs"] = [["", x.strip()] for x in cells]
        elif c.role == "code":
            inside = [x for x in c.walk() if x is not c and x.name and not x.children] or [c]
            whole = "".join(x.name for x in inside)
            if "\n" in whole or len(c.rect) == 4 and c.rect[3] > 34:
                self.open("code")
                self.blocks[-1]["runs"] = [["", whole.strip("\n")[:4000]]]
            else:
                self.text(whole, c.rect, "code")
        elif c.kind == "text" and not c.children:
            self.text(c.name, c.rect)
        elif c.kind == "link" and c.name:
            self.text(c.name, c.rect, "link")
        elif c.kind == "image" and c.name:
            small = len(c.rect) == 4 and 0 < c.rect[3] < 40
            self.text(c.name if small else f"[immagine: {c.name}]", c.rect)
        elif c.kind != "button":
            self.read(c)

    def done(self) -> list[dict]:
        return [{"t": b["t"], "runs": b["runs"]} for b in self.blocks if any(r[1].strip() for r in b["runs"])]


def plain(blocks: list[dict]) -> str:
    """Lo stesso messaggio come testo semplice, per il modello."""
    lines = []
    for b in blocks:
        sep = " | " if b["t"] == "tr" else ""
        lines.append({"li": "• ", "act": "[attività] "}.get(b["t"], "") + sep.join(r[1] for r in b["runs"]).strip())
    return "\n".join(lines)


def discord(mask, tree: Node) -> dict | None:
    items = [n for n in tree.walk() if n.kind == "item" and n.auto.startswith("chat-messages-")]
    entry = box(tree)
    holders = [n for n in tree.all("list") if n.role == "list"]
    talk = next((n for n in holders if any(i is c for i in items for c in n.children)), None)
    servers = [n for n in tree.walk() if n.role == "treeitem" and n.name]
    if not servers and not talk:
        return None
    before = []
    for n in tree.walk():
        if n is talk:
            break
        if any(n is h for h in holders):
            before.append(n)
    rows = []
    for item in (before[0].walk() if before else ()):
        if item.kind == "item" and (door := next((x for x in item.walk() if x is not item and x.kind in ("link", "button") and x.name), None)):
            if not rows or rows[-1]["id"] != door.id:
                rows.append({"id": mask._keep(door), "label": (item.name or door.name)[:80], "new": bool(_UNREAD.search(door.name)), "on": None})
    messages, who = [], ""
    for i in items[-60:]:
        head = next((n for n in i.walk() if n.role == "heading"), None)
        when = ""
        if head:
            author = next((b.name for b in head.all("button") if b.name), "") or head.name
            who, when = author, (m[1] if (m := _TIME.search(head.name)) else "")
        body = [n for n in i.children] if not i.children or i.children[0].role != "article" else i.children[0].children
        page = Page()
        for b in body:
            if b is not head:
                page.take(b)
        if blocks := page.done():
            messages.append({"who": who, "mine": False, "when": when, "text": plain(blocks)[:3000], "blocks": blocks[:60]})
    document = next((d.name for d in tree.all("document") if d.name), "")
    title = " · ".join(p.strip() for p in document.split("|")[1:]) or document
    talk_keys = [n for n in skip(tree, *([talk] if talk else [])) if n.kind == "button" and n.on is not None and n.editable][:2]
    return pack(mask, title, [{"title": "Conversazioni e canali", "rows": rows[:80]},
                              {"title": "Server", "rows": [{"id": mask._keep(n), "label": _server(n.name), "new": bool(_COUNT.search(n.name)), "on": None} for n in servers[:80]]}],
                messages, entry, talk_keys)


def claude(mask, tree: Node) -> dict | None:
    feed = next((n for n in tree.walk() if n.role == "feed"), None)
    entry = box(tree)
    if not feed and not entry:
        return None
    nav = next((n for n in tree.walk() if n.role == "navigation" and n.all("link")), None) or \
        next((n for n in tree.walk() if n.kind == "group" and re.match(r"navigazione|navigation", n.name, re.I) and n.all("link")), None)
    rows, top = [], []
    for n in nav.walk() if nav else ():
        if n.kind == "link" and n.name:
            rows.append({"id": mask._keep(n), "label": n.name[:80], "new": bool(_UNREAD.search(n.name)), "on": None})
        elif n.kind == "button" and not rows and len(top) < 3 and len(n.name) < 20:
            top.append(n)
    messages, older = [], ""
    page = Page()

    def start(mine: bool) -> None:
        nonlocal page
        page = Page()
        messages.append({"who": "Tu" if mine else "Claude", "mine": mine, "when": "", "page": page})

    def read(node: Node) -> None:
        nonlocal older
        for c in node.children:
            if c.role == "heading" and "sr-only" in c.css and ":" in c.name:
                start(not _CLAUDE.match(c.name))
            elif c.kind == "button":
                if "sr-only" in c.css and not messages and not older and feed:
                    older = mask._keep(c)
            elif c.role == "article":
                read(c)
                if messages and messages[-1]["mine"]:
                    start(False)        # dopo un messaggio della persona parla Claude, anche senza intestazione
            elif messages and (c.kind != "group" or "group/status" in c.css or not c.children):
                page.take(c)
            else:
                read(c)
    read(feed or Node("group", "", "", children=[c for c in tree.children]))
    messages = [{**{k: v for k, v in m.items() if k != "page"}, "text": plain(blocks)[-6000:], "blocks": blocks[-120:]}
                for m in messages if (blocks := m["page"].done())][-40:]
    outside = list(skip(tree, *[x for x in (feed, nav) if x]))
    title = next((d.name for d in reversed(tree.all("document")) if d.name), "Claude")
    modes = [n for n in outside if n.kind == "radio" and n.name][:4]
    stop = [n for n in outside if n.kind == "button" and _STOP.match(n.name)][:1]
    view = pack(mask, re.sub(r"\s+[-–]\s+Claude.*$", "", title), [{"title": "", "rows": [{"id": mask._keep(n), "label": n.name, "new": False, "on": None} for n in top]},
                                                               {"title": "Recenti", "rows": rows[:80]}], messages, entry, [*modes, *stop])
    # I permessi si leggono per intero e si danno nella finestra di Claude: qui non hanno pulsanti.
    asks = any(n.kind == "button" and _PERMIT.match(n.name) for n in tree.walk())
    mask.talk = feed
    return view | {"older": older, "newer": bool(feed) and not mask.at_end(), "busy": bool(stop), "asks": asks}


def pack(mask, title, places, messages, entry, keys) -> dict:
    mask.steady = {k.id for k in keys}
    here = title.split(" · ")[0].lstrip("#@ ").casefold()
    for p in places:
        for r in p["rows"]:
            label = r["label"].lstrip("#@ ").casefold()
            # Claude mette lo stato accanto al titolo: «In corso, Titolo».
            r["on"] = bool(here) and (label == here[:80] or len(here) > 7 and mask.kind == "claude" and here[:60] in label)
    return {"title": title[:120], "places": [p for p in places if p["rows"]], "messages": messages, "older": "", "newer": False, "busy": False, "asks": False,
            "keys": [{"id": mask._keep(k), "label": LABELS.get(k.name.lower(), k.name.split(",")[0][:40]), "on": k.on, "enabled": k.enabled, "stop": bool(_STOP.match(k.name))} for k in keys],
            "entry": {"id": mask._keep(entry), "label": entry.name[:120], "draft": entry.value.strip("\n\ufeff ")} if entry else None}


READERS = {"discord": discord, "claude": claude}
