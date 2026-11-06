"""The shared layer over New Chat, Document Chat and recommendations (AI_INTELLIGENCE_ENGINE_PROMPT.md).

It sits beside the three flows and does not move them. AI_ENGINE=off (the default) does nothing; shadow records what
each turn was about in the flow's existing trace and changes no answer."""
from app.intelligence.context import (active, chat_intent, document_intent, for_document_answer, for_recommendation,
                                      mode, traced, TurnContext)

__all__ = ["active", "chat_intent", "document_intent", "for_document_answer", "for_recommendation", "mode", "traced",
           "TurnContext"]
