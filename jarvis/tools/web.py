"""Ricerca sul web, per i cervelli che non ce l'hanno già dentro."""

from ..registry import ToolError, tool


@tool("web_search", "Ricerca web", "Cerca sul web fatti recenti, notizie, prezzi, orari e tutto ciò che può essere cambiato.",
      {"question": {"type": "string", "description": "La domanda completa, con luoghi e date utili"}},
      ["question"], timeout=45)
def web_search(ctx, question):
    from ..chatgpt import search
    answer = search(ctx.config, question)
    if not answer.strip():
        raise ToolError("La ricerca non ha dato risultati.")
    return answer
