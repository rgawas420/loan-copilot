// Under an AI response in New Chat or Document Chat: a status card linking to the support conversation about it, or,
// after a thumbs-down, an offer to ask support.
import { useEffect, useState } from "react";
import { api } from "../api.js";
import Icon from "./Icon.jsx";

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

// What the partner most wants to know at each stage: what is happening, and whether they need to do anything.
const STATES = {
  open: { tone: "open", icon: "chat", title: "Sent to our support team", hint: "We’ll reply in Help & Support." },
  in_progress: { tone: "open", icon: "chat", title: "Our team is working on this", hint: "We’ll reply in Help & Support." },
  waiting_user: { tone: "action", icon: "alert", title: "Support needs your reply", hint: "Open the conversation to continue." },
  resolved: { tone: "done", icon: "checks", title: "Support has resolved this", hint: "Open the conversation to see the reply." },
  closed: { tone: "done", icon: "checks", title: "This request is closed", hint: "Open the conversation to read it." },
};

export default function SupportNote({ link, offer, onAsk }) {
  if (link) {
    const state = STATES[link.status] || STATES.open;
    return (
      <a className={`support-card ${state.tone}`} href={`#/support/${link.id}`}
         aria-label={`${state.title}. Ticket ${link.number}, ${link.status_label}. View conversation.`}>
        <span className="support-card-icon" aria-hidden="true"><Icon name={state.icon} size={18} /></span>
        <span className="support-card-text">
          <b>{state.title}</b>
          <small>{state.hint}</small>
        </span>
        <span className="support-card-side">
          <span className="support-pill">{link.status_label}</span>
          <small>{link.number}</small>
        </span>
        <span className="support-card-go" aria-hidden="true"><Icon name="back" size={16} /></span>
      </a>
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
