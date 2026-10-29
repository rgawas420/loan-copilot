// Under an AI response in New Chat or Document Chat: "Sent to support · SUP-000123 · Open" (a link to the support
// conversation about it), or, after a thumbs-down, an offer to ask support.
import { useEffect, useState } from "react";
import { api } from "../api.js";

/** The user's support conversations about this chat's messages: {message id: {id, number, status_label}}.
 *  chat: { conversation_id } or { doc_session_id }; fetched once per chat. */
export function useSupportLinks(chat) {
  const key = chat.conversation_id || chat.doc_session_id || "";
  const [links, setLinks] = useState({});
  useEffect(() => {
    setLinks({});
    if (!key) return undefined;
    let live = true;
    api.supportLinks(chat).then((r) => live && setLinks(r.links)).catch(() => {});
    return () => { live = false; };
  }, [key]);   // eslint-disable-line react-hooks/exhaustive-deps
  return links;
}

export default function SupportNote({ link, offer, onAsk }) {
  if (link) {
    return (
      <p className="ad-note support-note">
        Sent to support · <a href={`#/support/${link.id}`}>{link.number} · {link.status_label}</a>
      </p>
    );
  }
  if (offer && onAsk) {
    return (
      <p className="ad-note support-note">Need a reply from the team?{" "}
        <button className="link small" onClick={onAsk}>Ask support about this answer</button></p>
    );
  }
  return null;
}
