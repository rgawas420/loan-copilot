// Sources are for admins only: app/services/source_policy.py keeps them off the wire for everyone else, who gets
// the whole answer and only the public web pages it came from. The markers of the sources they do not get ([S1]
// knowledge base, [A1] own attachment, [D1] Document Chat passage, also [S1, S2], [Source: S1] and 【S1】) are
// hidden for them too; [W1] stays with its web card. Only what is shown changes; the stored answer is kept as it is.
const CITE_MARKERS = /\s?(?:\[\s*(?:sources?\s*:\s*)?[SAD]\d+(?:\s*(?:[,;&]|and)?\s*[SAD]?\d+)*\s*\]|【\s*[SAD]\d+[^】]{0,20}】)/gi;

export const withoutCites = (text) => (text || "").replace(CITE_MARKERS, "");
