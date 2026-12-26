"""Discord e Claude finti, con la stessa struttura di quelli veri e persone inventate."""

from jarvis.uia import Node


def n(kind, name="", *children, role="", **more):
    more.setdefault("active", kind in ("button", "link", "item", "radio"))
    return Node(kind, name, more.pop("id", f"{kind}:{role}:{name}"), role=role, children=list(children), **more)


def said(i, who, when, text, first=True):
    head = [n("text", f"{who} {when}", n("button", who), role="heading")] if first else []
    actions = n("group", "Message Actions", *[x for w in ("Add Reaction", "Reply", "Forward") for x in (n("button", w), n("text", w, role="description"))], role="group")
    return n("item", "", n("group", "", *head, n("text", text, role="description"), actions, role="article"), auto=f"chat-messages-1-{i}", id=f"msg{i}")


def discord(messages, title="Discord | #osservazioni | Astrofili", draft=""):
    room = lambda name, note="": n("item", name, n("link", note + name), role="listitem", id="riga " + name)
    return n("window", "", n("document", title,
        n("group", "Servers", n("item", "Astrofili, folder , 3 unread mentions", role="treeitem"), n("item", "Cucina di quartiere, folder", role="treeitem")),
        n("list", "Canali", room("osservazioni"), room("strumenti", "unread, "), room("foto del cielo"), room("Altair"), room("Vega", "unread, "), role="list"),
        n("button", "Mute", editable=True, on=False), n("button", "Deafen", editable=True, on=False),
        n("list", "Messages", *messages, role="list"),
        n("field", "Message #osservazioni", role="textbox", editable=True, value=draft)))


NIGHT = [said(1, "Vega", "26/12/2026 21:02", "Stasera il cielo è limpido, niente nuvole fino all’una."),
         said(2, "Altair", "26/12/2026 21:04", "Porto io il telescopio. Ci vediamo al parcheggio del bosco?"),
         said(3, "", "", "Ho anche due sedie in più.", first=False),
         said(4, "Rigel", "26/12/2026 21:11", "Arrivo per le dieci. Giove dovrebbe essere già alto.")]


def head(text):
    return n("text", text, role="heading", css="sr-only select-none", id="h" + text)


def claude(*extra, busy=False, ask=False, title="Orto sul balcone - Claude"):
    feed = n("group", "Messaggi della chat",
             n("button", "Carica i messaggi precedenti", css="sr-only"),
             n("group", "Messaggio 1", head("Hai detto: Cosa pianto a gennaio?"), n("text", "Cosa pianto a gennaio sul balcone, a Bologna?", role="description"), role="article"),
             n("group", "Messaggio 2", head("Claude ha risposto: A gennaio"), n("text", "A gennaio conviene restare sul riparato. Tre scelte sicure:", role="description"), role="article"),
             n("list", "", *[n("item", x, n("text", x, role="description"), role="listitem", active=False) for x in ("Aglio, direttamente nel vaso", "Fave, se le notti restano sopra lo zero", "Lattuga da taglio, dietro un vetro")], role="list"),
             n("text", "Quando seminare", role="heading"),
             n("group", "", *[n("other", "", *[n("other", "", n("text", x, id=f"t{x}")) for x in r], role="row") for r in (("Pianta", "Mese", "Vaso"), ("Aglio", "gennaio", "20 cm"), ("Fave", "febbraio", "30 cm"))], role="table"),
             n("group", "", n("other", "", n("text", "Creato un file, letto un file"), role="status"), css="group/status flex"),
             n("text", "Ho salvato il promemoria in", role="description", rect=(0, 100, 200, 20)), n("text", "", n("text", "orto.txt"), role="code", rect=(200, 102, 60, 16)), n("text", ", così lo ritrovi.", role="description", rect=(260, 100, 90, 20)),
             n("text", "", n("text", "aglio: 12 gennaio\nfave: 3 febbraio"), role="code", rect=(0, 140, 400, 60)),
             n("other", "Azioni messaggio", n("button", "Copia"), role="toolbar"),
             n("group", "Messaggio 3", head("Hai detto: E i pomodori?"), n("text", "E i pomodori?", role="description"), role="article"),
             n("group", "Messaggio in streaming", n("text", "I pomodori si seminano in casa da fine febbraio, e fuori vanno solo dopo le ultime gelate.", role="description"), role="article"),
             *extra, role="feed")
    return n("window", "", n("document", title,
        n("radio", "Chat", on=True), n("radio", "Code", on=False),
        n("group", "Navigazione", n("button", "Nuovo"), n("button", "Progetti"), n("link", "Orto sul balcone"), n("link", "Viaggio a Trieste"), n("link", "Ripasso di inglese"), role="navigation"),
        feed, *([n("button", "Consenti una volta")] if ask else []), *([n("button", "Interrompi")] if busy else []),
        n("field", "Prompt", role="textbox", editable=True)))
