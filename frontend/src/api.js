// Thin client for the FastAPI backend. Every function throws an Error with a readable message.
// The login session is an HttpOnly cookie, sent automatically on same-origin requests.
import { screenLanguage } from "./i18n.js";

let onUnauthorized = () => {};
export const setUnauthorizedHandler = (fn) => { onUnauthorized = fn; };

/** An Error from a failed response. A structured detail ({code, message, ...}) is kept as err.code / err.data,
 *  e.g. code "quota_exceeded" with the plan, limit and usage. */
function httpError(status, detail) {
  const err = new Error(typeof detail === "string" ? detail : detail?.message || `Request failed (${status})`);
  err.status = status;
  if (detail && typeof detail === "object" && !Array.isArray(detail)) { err.code = detail.code; err.data = detail; }
  return err;
}

async function request(path, { body, method, headers } = {}) {
  const res = await fetch(path, {
    method: method || (body !== undefined ? "POST" : "GET"),
    credentials: "same-origin",
    headers: { ...(body !== undefined && !(body instanceof FormData) ? { "Content-Type": "application/json" } : {}), ...headers },
    body: body instanceof FormData ? body : body !== undefined ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && !path.startsWith("/api/auth/")) onUnauthorized();
  if (!res.ok) throw httpError(res.status, data.detail);
  return data;
}

const adminHeaders = (key) => (key ? { "X-Admin-Key": key } : {});
/** A query string from the filters that are set (empty and null ones are left out). */
const qs = (filters) => new URLSearchParams(Object.entries(filters).filter(([, v]) => v !== "" && v != null)).toString();

export const api = {
  health: () => request("/api/health"),
  // language (MULTILINGUAL): the screens' (hi / mr); the server also follows an answer typed in Hindi or Marathi
  next: (caseData) => request("/api/questionnaire/next", { body: { case: caseData, language: screenLanguage() } }),
  loanChecklist: (caseData) => request("/api/checklist", { body: { case: caseData } }),
  // confirm: the partner checked an unusual answer (422 code "confirm_answer") and sends it again
  answer: (caseData, key, value, confirm = false) =>
    request("/api/questionnaire/answer", { body: { case: caseData, key, value: String(value), confirm,
                                                   language: screenLanguage() } }),
  intake: (caseData, text, conversationId, usePlan = false) =>
    request("/api/intake", { body: { case: caseData, text, conversation_id: conversationId || null, use_plan: usePlan } }),
  // "Fill the form" (QUESTION_TEMPLATES=on): the template as a form; answers saved through the chat's validation
  caseForm: (caseData) => request("/api/questionnaire/form", { body: { case: caseData, language: screenLanguage() } }),
  caseFormSave: (caseData, answers, confirm = []) =>
    request("/api/questionnaire/form/save", { body: { case: caseData, answers, confirm, language: screenLanguage() } }),
  // a case's documents (stage 6): partners upload per row; admins verify
  caseDocs: (caseRef) => request(`/api/case-documents?case_ref=${encodeURIComponent(caseRef)}`),
  caseDocUpload: (caseRef, docKey, file, conversationId) => {
    const fd = new FormData();
    fd.append("file", file); fd.append("case_ref", caseRef); fd.append("doc_key", docKey);
    if (conversationId) fd.append("conversation_id", conversationId);
    return request("/api/case-documents", { body: fd });
  },
  caseDocRemove: (id) => request(`/api/case-documents/${encodeURIComponent(id)}`, { method: "DELETE" }),
  caseDocUrl: (id) => `/api/case-documents/${encodeURIComponent(id)}/file`,
  adminCaseDocs: (status = "pending") => request(`/api/admin/case-documents?status=${encodeURIComponent(status)}`),
  adminCaseDocReview: (id, status, reason = "") =>
    request(`/api/admin/case-documents/${encodeURIComponent(id)}/review`, { body: { status, reason } }),
  // a chat loan case's details into the case sheet (the questionnaire checks them; existing answers are kept)
  caseToSheet: (conversationId, caseId, caseData) =>
    request(`/api/conversations/${encodeURIComponent(conversationId)}/cases/${encodeURIComponent(caseId)}/to-sheet`,
            { body: { case: caseData } }),
  // the 21-point checklist of a loan case typed in the chat (owner only)
  caseChecklist: (conversationId, caseId) =>
    request(`/api/conversations/${encodeURIComponent(conversationId)}/cases/${encodeURIComponent(caseId)}/checklist`),
  pin: (pin) => request(`/api/pin/${encodeURIComponent(pin)}`),
  loadCase: (caseId, token) =>
    request(`/api/case/${encodeURIComponent(caseId)}`, { headers: { "X-Case-Token": token || "" } }),
  chat: (caseData, result, question, history) =>
    request("/api/chat", { body: { case: caseData, result, question, history } }),
  askKb: (question, loanType, history) =>
    request("/api/kb/ask", { body: { question, loan_type: loanType || null, history } }),
  // "Show more bankers": the next page of the app's ranking (search: the answer state's more_bankers; no AI call)
  moreBankers: (search, offset) =>
    request("/api/bankers/more", { body: { products: search.products, city: search.city, lenders: search.lenders,
                                           exclude: search.exclude, offset } }),

  // accounts
  me: () => request("/api/auth/me"),
  authConfig: () => request("/api/auth/config"),
  // Banking Partner registration (BANKING_PARTNER): the draft is an httpOnly cookie, never in the URL
  bankerConfig: () => request("/api/banker/config"),
  bankerApplication: () => request("/api/banker/application"),
  bankerStart: (credential) => request("/api/banker/start", { body: credential ? { credential } : {} }),
  bankerDiscard: () => request("/api/banker/discard", { body: {} }),
  bankerContacts: (body) => request("/api/banker/contacts", { method: "PUT", body }),
  bankerSendCode: (channel) => request("/api/banker/code", { body: { channel } }),
  bankerVerify: (channel, code) => request("/api/banker/verify", { body: { channel, code } }),
  bankerPin: (pin) => request(`/api/banker/pin/${encodeURIComponent(pin)}`),
  bankerProfessional: (body) => request("/api/banker/professional", { method: "PUT", body }),
  bankerProducts: (products, benefits, policy_answers) => request("/api/banker/products", {
    method: "PUT", body: { products, benefits, policy_answers },
  }),
  bankerRemoveFile: () => request("/api/banker/file", { method: "DELETE" }),
  bankerFileUrl: "/api/banker/file",
  bankerSubmit: (authorised) => request("/api/banker/submit", { body: { authorised } }),
  // The Banking Partner portal (stage 5): approved bankers only. A newer policy is sent with uploadSupportFile
  // (bankerPolicyPath, with products and benefits as fields) and waits for an admin.
  bankerPortal: () => request("/api/banker/portal"),
  bankerPolicyPath: "/api/banker/portal/policy",
  bankerPolicyWithdraw: (id) => request(`/api/banker/portal/policy/${encodeURIComponent(id)}`, { method: "DELETE" }),
  bankerPolicyFileUrl: (id) => `/api/banker/portal/policy/${encodeURIComponent(id)}/file`,
  bankerPortalFileUrl: "/api/banker/portal/file",
  bankerProfile: (full_name, work_email) => request("/api/banker/portal/profile", { method: "PUT", body: { full_name, work_email } }),
  bankerMobileCode: (mobile) => request("/api/banker/portal/mobile/code", { body: { mobile } }),
  bankerMobileVerify: (mobile, code) => request("/api/banker/portal/mobile/verify", { body: { mobile, code } }),
  // A Channel Partner applicant's own application, and a General User applying (stage 4); any account's mobile
  partnerApplication: () => request("/api/partner/application"),
  partnerUpdate: (details) => request("/api/partner/application", { method: "PUT", body: details }),
  partnerResubmit: () => request("/api/partner/application/submit", { method: "POST" }),
  partnerApply: (details) => request("/api/partner/apply", { body: details }),
  setMobile: (mobile) => request("/api/account/mobile", { method: "PUT", body: { mobile } }),
  // Admin > Channel Partners (CHANNEL_PARTNER_APPROVAL_PROMPT.md stage 3): Support Managers look, admins decide
  adminPartners: (status = "pending", q = "") =>
    request(`/api/admin/partners?status=${encodeURIComponent(status)}&q=${encodeURIComponent(q)}`),
  adminPartner: (id) => request(`/api/admin/partners/${encodeURIComponent(id)}`),
  adminPartnerDecide: (id, status, note = "") =>
    request(`/api/admin/partners/${encodeURIComponent(id)}/decision`, { body: { status, note } }),
  adminPartnerActive: (id, active, note = "") =>
    request(`/api/admin/partners/${encodeURIComponent(id)}/active`, { body: { active, note } }),
  adminBankerUpdates: (status = "pending") => request(`/api/admin/banker-updates?status=${encodeURIComponent(status)}`),
  adminBankerUpdateFileUrl: (id) => `/api/admin/banker-updates/${encodeURIComponent(id)}/file`,
  adminBankerUpdateDecide: (id, status, note = "") =>
    request(`/api/admin/banker-updates/${encodeURIComponent(id)}/decision`, { body: { status, note } }),
  adminBankerUpdateToKb: (id, folder = "") =>
    request(`/api/admin/banker-updates/${encodeURIComponent(id)}/kb`, { body: { folder } }),
  // Admin > Banking Partners (stage 4): Support Managers may look, only admins decide
  // KNOWLEDGE_GAPS: lender policy verification requests (admins and Support Managers; 404 while off)
  kgRequests: (q = {}) => request(`/api/admin/kg/requests?${new URLSearchParams(q)}`),
  kgRequestsMeta: () => request("/api/admin/kg/requests/meta"),
  kgRequest: (id) => request(`/api/admin/kg/requests/${encodeURIComponent(id)}`),
  kgRequestCreate: (body) => request("/api/admin/kg/requests", { body }),
  kgRequestAssign: (id, body) => request(`/api/admin/kg/requests/${encodeURIComponent(id)}/assign`, { body }),
  kgRequestResponse: (id, response) => request(`/api/admin/kg/requests/${encodeURIComponent(id)}/response`, { body: { response } }),
  kgRequestFile: (id, file) => { const fd = new FormData(); fd.append("file", file, file.name); return request(`/api/admin/kg/requests/${encodeURIComponent(id)}/files`, { body: fd }); },
  kgRequestFileUrl: (id, fid) => `/api/admin/kg/requests/${encodeURIComponent(id)}/files/${encodeURIComponent(fid)}`,
  kgRequestStatus: (id, body) => request(`/api/admin/kg/requests/${encodeURIComponent(id)}/status`, { body }),
  kgRegression: () => request("/api/admin/kg/regression"),
  kgSummary: (f = {}) => request(`/api/admin/kg/summary?${new URLSearchParams(f)}`),
  kgGaps: (f = {}) => request(`/api/admin/kg/gaps?${new URLSearchParams(f)}`),
  kgGap: (id) => request(`/api/admin/kg/gaps/${id}`),
  kgGapStatus: (id, status, note = "") => request(`/api/admin/kg/gaps/${id}/status`, { body: { status, note } }),
  kgGapConvert: (id, kind) => request(`/api/admin/kg/gaps/${id}/convert`, { body: { kind } }),
  kgGapDiagnose: (id) => request(`/api/admin/kg/gaps/${id}/diagnose`, { method: "POST" }),
  adminBankers: (status = "pending") => request(`/api/admin/bankers?status=${encodeURIComponent(status)}`),
  adminBanker: (id) => request(`/api/admin/bankers/${encodeURIComponent(id)}`),
  adminBankerFileUrl: (id) => `/api/admin/bankers/${encodeURIComponent(id)}/file`,
  adminBankerDecide: (id, status, note = "") =>
    request(`/api/admin/bankers/${encodeURIComponent(id)}/decision`, { body: { status, note } }),
  adminBankerToKb: (id, folder = "") => request(`/api/admin/bankers/${encodeURIComponent(id)}/kb`, { body: { folder } }),
  login: (email, password) => request("/api/auth/login", { body: { email, password } }),
  // accountType: "partner" or "customer", chosen at sign-up when account types are on (else left out).
  // details: { mobile, pin, city, district, state, firm_name, referred_by } (the mobile on every sign-up; the rest
  // only from a Channel Partner applicant, PARTNER_APPROVAL=on).
  register: (email, name, password, accountType, details = {}) =>
    request("/api/auth/register", { body: { email, name, password, ...details, ...(accountType ? { account_type: accountType } : {}) } }),
  // OTP_AUTH=on (OTP_AUTH.md): channel "email" | "sms"; purpose "signup" | "login"
  otpSend: (channel, target, purpose) => request("/api/auth/otp/send", { body: { channel, target, purpose } }),
  otpVerify: (channel, target, code) => request("/api/auth/otp/verify", { body: { channel, target, code } }),
  otpLogin: (channel, target, code) => request("/api/auth/otp/login", { body: { channel, target, code } }),
  logout: () => request("/api/auth/logout", { method: "POST" }),
  changePassword: (current, next) => request("/api/auth/password", { body: { current, new: next } }),

  // Document Chat (the server only ever returns the logged-in user's own chats and files)
  docConfig: () => request("/api/doc-chat/config"),
  docSessions: () => request("/api/doc-chat/sessions"),
  docCreate: (title = "") => request("/api/doc-chat/sessions", { body: { title } }),
  docSession: (sid) => request(`/api/doc-chat/sessions/${encodeURIComponent(sid)}`),
  docRename: (sid, title) => request(`/api/doc-chat/sessions/${encodeURIComponent(sid)}`, { method: "PATCH", body: { title } }),
  docDelete: (sid) => request(`/api/doc-chat/sessions/${encodeURIComponent(sid)}`, { method: "DELETE" }),
  docMessages: (sid) => request(`/api/doc-chat/sessions/${encodeURIComponent(sid)}/messages`),
  docFeedback: (sid, mid, rating) =>
    request(`/api/doc-chat/sessions/${encodeURIComponent(sid)}/messages/${encodeURIComponent(mid)}/feedback`, { body: { rating } }),
  // one answer as a branded PDF report: { blob, name }
  docAnswerPdf: async (sid, mid) => {
    const res = await fetch(`/api/doc-chat/sessions/${encodeURIComponent(sid)}/messages/${encodeURIComponent(mid)}/pdf`,
                            { credentials: "same-origin" });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      if (res.status === 401) onUnauthorized();
      throw httpError(res.status, data.detail);
    }
    const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "")?.[1] || "9paisa-report.pdf";
    return { blob: await res.blob(), name };
  },
  // a New Chat answer as a branded PDF report, from the saved chat: { blob, name }
  chatAnswerPdf: async (cid, mid) => {
    const res = await fetch(`/api/conversations/${encodeURIComponent(cid)}/messages/${encodeURIComponent(mid)}/pdf`,
                            { credentials: "same-origin" });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      if (res.status === 401) onUnauthorized();
      throw httpError(res.status, data.detail);
    }
    const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "")?.[1] || "9paisa-report.pdf";
    return { blob: await res.blob(), name };
  },
  // Tools (TOOLS_PAGE): the tools this account can open, and the calculators (code only, no charge)
  tools: () => request("/api/tools"),
  toolCalc: (tool, data) => request(`/api/tools/calc/${encodeURIComponent(tool)}`, { body: data }),
  toolPdf: async (tool, data) => {                 // { blob, name }
    const res = await fetch(`/api/tools/calc/${encodeURIComponent(tool)}/pdf`, {
      method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      if (res.status === 401) onUnauthorized();
      throw httpError(res.status, body.detail);
    }
    const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "")?.[1] || "9paisa-calculator.pdf";
    return { blob: await res.blob(), name };
  },
  // 9paisa Knowledge Series (TOOL_KNOWLEDGE): published lessons in the screen language (English when not translated)
  knowledge: (q = "") => request(`/api/tools/knowledge?${qs({ lang: screenLanguage(), q })}`),
  knowledgeLesson: (slug) => request(`/api/tools/knowledge/${encodeURIComponent(slug)}?${qs({ lang: screenLanguage() })}`),
  // admins: write, translate, approve (readers see only the approved version), hide, order
  adminKnowledgeStatus: () => request("/api/admin/knowledge/status"),
  adminKnowledge: () => request("/api/admin/knowledge"),
  adminKnowledgeCreate: (data) => request("/api/admin/knowledge", { body: data }),
  adminKnowledgeSave: (id, data) => request(`/api/admin/knowledge/${id}`, { method: "PUT", body: data }),
  adminKnowledgeAct: (id, action) => request(`/api/admin/knowledge/${id}/${action}`, { method: "POST" }),  // approve / hide / show
  adminKnowledgeDelete: (id) => request(`/api/admin/knowledge/${id}`, { method: "DELETE" }),
  adminKnowledgeReorder: (ids) => request("/api/admin/knowledge/reorder", { body: { ids } }),
  adminKnowledgeVersions: (id) => request(`/api/admin/knowledge/${id}/versions`),
  adminKnowledgePreview: (id, lang) => request(`/api/admin/knowledge/${id}/preview?${qs({ lang })}`),
  // Company Category Check (TOOL_COMPANY_CATEGORY, partners): each lender's approved list on an employer
  companyCheck: (company, salary) => request("/api/tools/company", { body: { company, salary: salary || null } }),
  // Bank-wise PIN Code List (TOOL_PINCODE, partners): each lender's PIN lists on one PIN, and one lender's PINs by place
  pincodeOptions: (product) => request(`/api/tools/pincode/options${product ? `?product=${encodeURIComponent(product)}` : ""}`),
  pincodeCheck: (pin, product) => request("/api/tools/pincode", { body: { pin, product } }),
  pincodeLender: (lender, product, q) => request("/api/tools/pincode/lender", { body: { lender, product, q } }),
  // CIBIL Check (TOOL_CIBIL; Rs 100 + GST): details -> consent + OTP -> payment -> report. Nothing moves without the server.
  cibil: () => request("/api/tools/cibil"),
  cibilStart: (details) => request("/api/tools/cibil", { body: details }),
  cibilGet: (id) => request(`/api/tools/cibil/${encodeURIComponent(id)}`),
  cibilConsent: (id, agree) => request(`/api/tools/cibil/${encodeURIComponent(id)}/consent`, { body: { agree } }),
  cibilOtp: (id, code) => request(`/api/tools/cibil/${encodeURIComponent(id)}/otp`, { body: { code } }),
  cibilPayVerify: (id, payload) => request(`/api/tools/cibil/${encodeURIComponent(id)}/pay/verify`, { body: payload }),
  cibilPayMock: (id, outcome) => request(`/api/tools/cibil/${encodeURIComponent(id)}/pay/mock`, { body: { outcome } }),
  cibilPdf: async (id) => {                        // { blob, name }
    const res = await fetch(`/api/tools/cibil/${encodeURIComponent(id)}/pdf`, { credentials: "same-origin" });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      if (res.status === 401) onUnauthorized();
      throw httpError(res.status, body.detail);
    }
    const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "")?.[1] || "9paisa-CIBIL-Check.pdf";
    return { blob: await res.blob(), name };
  },
  // Admin > CIBIL checks: masked pulls, monthly figures; opening one is logged
  adminCibilStatus: () => request("/api/admin/cibil/status"),
  adminCibilList: (limit = 100) => request(`/api/admin/cibil?limit=${limit}`),
  adminCibilRefund: (id) => request(`/api/admin/cibil/${encodeURIComponent(id)}/refund`, { method: "POST" }),
  adminCibil: () => request("/api/admin/cibil"),
  adminCibilGet: (id) => request(`/api/admin/cibil/${encodeURIComponent(id)}`),
  adminCibilRefund: (id) => request(`/api/admin/cibil/${encodeURIComponent(id)}/refund`, { method: "POST" }),
  // Admin > Lender lists: import (upload or KB file), preview, draft, approve, versions
  adminListsStatus: () => request("/api/admin/lender-lists/status"),
  adminLists: (listType = "company") => request(`/api/admin/lender-lists?list_type=${listType}`),
  adminListUpload: (file, listType = "company") => { const fd = new FormData(); fd.append("file", file); return request(`/api/admin/lender-lists/upload?list_type=${listType}`, { body: fd }); },
  adminListPreview: (data) => request("/api/admin/lender-lists/preview", { body: data }),
  adminListImport: (data) => request("/api/admin/lender-lists/import", { body: data }),
  adminList: (id) => request(`/api/admin/lender-lists/${id}`),
  adminListSave: (id, data) => request(`/api/admin/lender-lists/${id}`, { method: "PUT", body: data }),
  adminListAct: (id, action) => request(`/api/admin/lender-lists/${id}/${action}`, { method: "POST" }),  // approve / reject / restore / withdraw / copy
  // Admin > Lender rules (LENDER_RULES: screening rules and the lender lists they name)
  adminRulesStatus: () => request("/api/admin/lender-rules/status"),
  adminRules: () => request("/api/admin/lender-rules"),
  adminRulesSeed: () => request("/api/admin/lender-rules/seed", { method: "POST" }),
  adminRule: (id) => request(`/api/admin/lender-rules/items/${id}`),
  adminRuleCreate: (data) => request("/api/admin/lender-rules/items", { body: data }),
  adminRuleSave: (id, data) => request(`/api/admin/lender-rules/items/${id}`, { method: "PUT", body: data }),
  adminRuleAct: (id, action) => request(`/api/admin/lender-rules/items/${id}/${action}`, { method: "POST" }),  // approve / reject / restore / withdraw / copy
  adminRulesTry: (caseAnswers, useDrafts) => request("/api/admin/lender-rules/try", { body: { case: caseAnswers, use_drafts: useDrafts } }),
  adminRulesRuns: (offset = 0) => request(`/api/admin/lender-rules/runs?offset=${offset}`),
  docPage: (sid, fid, order) =>
    request(`/api/doc-chat/sessions/${encodeURIComponent(sid)}/files/${encodeURIComponent(fid)}/page?order=${encodeURIComponent(order)}`),
  docUpload: (sid, file) => {
    const fd = new FormData();
    fd.append("file", file);
    return request(`/api/doc-chat/sessions/${encodeURIComponent(sid)}/files`, { body: fd });
  },
  docRemoveFile: (sid, fid) =>
    request(`/api/doc-chat/sessions/${encodeURIComponent(sid)}/files/${encodeURIComponent(fid)}`, { method: "DELETE" }),
  docRetain: (sid, fid, retain) =>
    request(`/api/doc-chat/sessions/${encodeURIComponent(sid)}/files/${encodeURIComponent(fid)}/retain`, { body: { retain } }),
  // a newer copy replaces an older file (kept, not used) / adds to it / a replaced file used again
  docReplaces: (sid, fid, other) =>
    request(`/api/doc-chat/sessions/${encodeURIComponent(sid)}/files/${encodeURIComponent(fid)}/replaces`, { body: { other } }),
  docKeepBoth: (sid, fid, other) =>
    request(`/api/doc-chat/sessions/${encodeURIComponent(sid)}/files/${encodeURIComponent(fid)}/keep-both`, { body: { other } }),
  docSameCase: (sid, fid, other) =>
    request(`/api/doc-chat/sessions/${encodeURIComponent(sid)}/files/${encodeURIComponent(fid)}/same-case`, { body: { other } }),
  docUseAgain: (sid, fid) =>
    request(`/api/doc-chat/sessions/${encodeURIComponent(sid)}/files/${encodeURIComponent(fid)}/use-again`, { method: "POST" }),
  docRetry: (sid, fid) =>
    request(`/api/doc-chat/sessions/${encodeURIComponent(sid)}/files/${encodeURIComponent(fid)}/retry`, { method: "POST" }),
  docLibrary: () => request("/api/doc-chat/library"),
  docAttachSaved: (sid, fid) =>
    request(`/api/doc-chat/sessions/${encodeURIComponent(sid)}/saved/${encodeURIComponent(fid)}`, { method: "POST" }),
  docDeleteSaved: (fid) => request(`/api/doc-chat/library/${encodeURIComponent(fid)}`, { method: "DELETE" }),
  docAdminStorage: () => request("/api/doc-chat/admin/storage"),
  docAdminCleanup: () => request("/api/doc-chat/admin/cleanup", { method: "POST" }),
  docAdminSettings: () => request("/api/doc-chat/admin/settings"),
  // the financial institution registry (Admin > Institutions)
  aiRules: (kind) => request(`/api/admin/ai-rules?kind=${encodeURIComponent(kind)}`),
  aiRuleCatalogue: () => request("/api/admin/ai-rules/catalogue"),
  aiRuleTemplates: () => request("/api/admin/ai-rules/templates"),
  aiRuleQuality: (kind, days = 30) => request(`/api/admin/ai-rules/quality?kind=${encodeURIComponent(kind)}&days=${days}`),
  aiRuleShadow: (id, days) => request(`/api/admin/ai-rules/${encodeURIComponent(id)}/shadow`, { body: { days } }),
  aiRuleShadowStop: (id) => request(`/api/admin/ai-rules/${encodeURIComponent(id)}/shadow`, { method: "DELETE" }),
  aiRuleStats: () => request("/api/admin/ai-rules/stats"),
  aiRuleSeed: () => request("/api/admin/ai-rules/seed", { method: "POST" }),
  aiRuleCheck: (body) => request("/api/admin/ai-rules/check", { body }),
  aiRuleCreate: (body) => request("/api/admin/ai-rules", { body }),
  aiRuleSaveDraft: (id, body) => request(`/api/admin/ai-rules/${encodeURIComponent(id)}/draft`, { method: "PUT", body }),
  aiRuleDiscardDraft: (id) => request(`/api/admin/ai-rules/${encodeURIComponent(id)}/draft`, { method: "DELETE" }),
  aiRulePublish: (id, version, revision) => request(`/api/admin/ai-rules/${encodeURIComponent(id)}/publish`, { body: { version, revision } }),
  aiRuleDeactivate: (id) => request(`/api/admin/ai-rules/${encodeURIComponent(id)}/deactivate`, { method: "POST" }),
  aiRuleRollback: (id, version) => request(`/api/admin/ai-rules/${encodeURIComponent(id)}/rollback`, { body: { version } }),
  aiRuleHistory: (id) => request(`/api/admin/ai-rules/${encodeURIComponent(id)}/history`),
  reportPatterns: () => request("/api/admin/report-patterns"),
  reportPattern: (id) => request(`/api/admin/report-patterns/${encodeURIComponent(id)}`),
  reportPatternSync: () => request("/api/admin/report-patterns/sync", { method: "POST" }),
  reportPatternApprove: (id, version) => request(`/api/admin/report-patterns/${encodeURIComponent(id)}/approve`, { body: { version } }),
  reportPatternRollback: (id, version) => request(`/api/admin/report-patterns/${encodeURIComponent(id)}/rollback`, { body: { version } }),
  reportPatternDeactivate: (id) => request(`/api/admin/report-patterns/${encodeURIComponent(id)}/deactivate`, { method: "POST" }),
  reportPatternPreview: (body) => request("/api/admin/report-patterns/preview", { body }),
  reportAssumptions: () => request("/api/admin/report-patterns/assumptions"),
  reportAssumptionSave: (family, key, value) =>
    request(`/api/admin/report-patterns/assumptions/${encodeURIComponent(family)}/${encodeURIComponent(key)}`, { method: "PUT", body: { value } }),
  reportAssumptionReset: (family, key) =>
    request(`/api/admin/report-patterns/assumptions/${encodeURIComponent(family)}/${encodeURIComponent(key)}`, { method: "DELETE" }),
  aiPlaygroundEstimate: () => request("/api/admin/ai-rules/playground/estimate"),
  aiPlayground: (body) => request("/api/admin/ai-rules/playground", { body }),
  institutions: () => request("/api/admin/institutions"),
  institution: (id) => request(`/api/admin/institutions/${encodeURIComponent(id)}`),
  institutionAdd: (body) => request("/api/admin/institutions", { body }),
  institutionUpdate: (id, body) => request(`/api/admin/institutions/${encodeURIComponent(id)}`, { method: "PUT", body }),
  institutionDelete: (id) => request(`/api/admin/institutions/${encodeURIComponent(id)}`, { method: "DELETE" }),
  institutionAddDomain: (id, domain, note) =>
    request(`/api/admin/institutions/${encodeURIComponent(id)}/domains`, { body: { domain, note } }),
  institutionRemoveDomain: (id, domain, note) =>
    request(`/api/admin/institutions/${encodeURIComponent(id)}/domains/remove`, { body: { domain, note } }),
  institutionSourceAdd: (id, body) => request(`/api/admin/institutions/${encodeURIComponent(id)}/sources`, { body }),
  institutionSourceUpdate: (sid, body) =>
    request(`/api/admin/institutions/sources/${encodeURIComponent(sid)}`, { method: "PUT", body }),
  institutionScan: (id) => request(`/api/admin/institutions/${encodeURIComponent(id)}/scan`, { method: "POST" }),
  institutionDiscover: (id) => request(`/api/admin/institutions/${encodeURIComponent(id)}/discover`, { method: "POST" }),
  institutionCandidates: (id) => request(`/api/admin/institutions/${encodeURIComponent(id)}/candidates`),
  institutionCandidateAdd: (cid, body = {}) =>
    request(`/api/admin/institutions/candidates/${encodeURIComponent(cid)}/add`, { body }),
  institutionCandidateIgnore: (cid) =>
    request(`/api/admin/institutions/candidates/${encodeURIComponent(cid)}/ignore`, { method: "POST" }),
  institutionJobs: (id) => request(`/api/admin/institutions/jobs${id ? `?institution_id=${encodeURIComponent(id)}` : ""}`),
  institutionSourceScan: (sid) => request(`/api/admin/institutions/sources/${encodeURIComponent(sid)}/scan`, { method: "POST" }),
  institutionExtract: (sid) => request(`/api/admin/institutions/sources/${encodeURIComponent(sid)}/extract`, { method: "POST" }),
  institutionAddToKb: (sid, snapshotId) => request(`/api/admin/institutions/sources/${encodeURIComponent(sid)}/kb`,
    { body: { snapshot_id: snapshotId || null } }),
  institutionVersions: (sid) => request(`/api/admin/institutions/sources/${encodeURIComponent(sid)}/versions`),
  institutionVersionText: (vid) => request(`/api/admin/institutions/versions/${encodeURIComponent(vid)}/text`),
  institutionSourceDelete: (sid) => request(`/api/admin/institutions/sources/${encodeURIComponent(sid)}`, { method: "DELETE" }),
  docAdminSaveSettings: (values) => request("/api/doc-chat/admin/settings", { method: "PUT", body: values }),
  toolsAdminSettings: () => request("/api/admin/tools/settings"),
  toolsAdminSave: (values) => request("/api/admin/tools/settings", { method: "PUT", body: values }),
  toolsAdminReset: () => request("/api/admin/tools/settings", { method: "DELETE" }),
  chatAdminSettings: () => request("/api/chat-admin/settings"),
  chatAdminSaveSettings: (values) => request("/api/chat-admin/settings", { method: "PUT", body: values }),
  chatAdminResetSettings: () => request("/api/chat-admin/settings", { method: "DELETE" }),
  chatAdminMetrics: (hours = 24) => request(`/api/chat-admin/metrics?hours=${hours}`),
  docAdminMetrics: (hours = 24) => request(`/api/doc-chat/admin/metrics?hours=${hours}`),
  docAdminCleanupLog: () => request("/api/doc-chat/admin/cleanup-log"),
  docAdminFormulas: () => request("/api/doc-chat/admin/formulas"),
  docAdminApproveFormula: (fid, version, note = "") =>
    request(`/api/doc-chat/admin/formulas/${encodeURIComponent(fid)}/approve`, { body: { version, note } }),
  docAdminRevokeFormula: (fid) => request(`/api/doc-chat/admin/formulas/${encodeURIComponent(fid)}/approve`, { method: "DELETE" }),
  docAdminLenderParams: () => request("/api/doc-chat/admin/lender-params"),
  docAdminSaveLenderParams: (pid, body) =>
    request(`/api/doc-chat/admin/lender-params/${encodeURIComponent(pid)}`, { method: "PUT", body }),
  docAdminApproveLenderParams: (pid, version) =>
    request(`/api/doc-chat/admin/lender-params/${encodeURIComponent(pid)}/approve`, { body: { version } }),
  docAdminRevokeLenderParams: (pid, version) =>
    request(`/api/doc-chat/admin/lender-params/${encodeURIComponent(pid)}/approve?version=${version}`, { method: "DELETE" }),

  // conversations (the server only ever returns the logged-in user's own)
  // voice (VOICE_V2 stage 5): only the chats held by voice
  conversations: (q = "", archived = false, voice = false) =>
    request(`/api/conversations?q=${encodeURIComponent(q)}${archived ? "&archived=true" : ""}${voice ? "&voice=true" : ""}`),
  conversation: (id) => request(`/api/conversations/${encodeURIComponent(id)}`),
  createConversation: (title, data) => request("/api/conversations", { body: { title, data } }),
  editQuestion: (id, body) => request(`/api/conversations/${encodeURIComponent(id)}/edit`, { body }),
  updateConversation: (id, patch) =>
    request(`/api/conversations/${encodeURIComponent(id)}`, { method: "PATCH", body: patch }),
  deleteConversation: (id) => request(`/api/conversations/${encodeURIComponent(id)}`, { method: "DELETE" }),
  feedback: (conversationId, messageId, rating, reason = null, comment = "") =>
    request("/api/feedback", { body: { conversation_id: conversationId, message_id: messageId, rating, reason, comment } }),
  uploadAttachment: (file) => {
    const fd = new FormData();
    fd.append("file", file, file.name);
    return request("/api/attachments", { body: fd });
  },
  deleteAttachment: (id) => request(`/api/attachments/${encodeURIComponent(id)}`, { method: "DELETE" }),

  // Help & Support (the server only ever returns the logged-in user's own conversations; never internal notes)
  supportConfig: () => request("/api/support/config"),
  loanContact: (question, products, bankerHandoff) => request("/api/support/loan-contact", {
    method: "POST", body: { question, products, banker_handoff: bankerHandoff },
  }),
  customerContactSettings: () => request("/api/admin/customer-contacts"),
  saveCustomerContactSettings: (numbers) => request("/api/admin/customer-contacts", { method: "PUT", body: { numbers } }),
  supportList: (bucket = "all") => request(`/api/support/conversations?bucket=${encodeURIComponent(bucket)}`),
  supportUnread: () => request("/api/support/unread"),
  supportCreate: (body) => request("/api/support/conversations", { body }),
  supportGet: (id) => request(`/api/support/conversations/${encodeURIComponent(id)}`),
  supportSend: (id, text, attachmentIds = []) =>
    request(`/api/support/conversations/${encodeURIComponent(id)}/messages`, { body: { text, attachment_ids: attachmentIds } }),
  supportRead: (id) => request(`/api/support/conversations/${encodeURIComponent(id)}/read`, { method: "POST" }),
  supportDiscard: (aid) => request(`/api/support/attachments/${encodeURIComponent(aid)}`, { method: "DELETE" }),
  // chat: { conversation_id } (New Chat) or { doc_session_id } (Document Chat)
  supportLinks: (chat) => request(`/api/support/links?${new URLSearchParams(chat)}`),
  supportCasePreview: (conversationId) =>
    request(`/api/support/case-preview?conversation_id=${encodeURIComponent(conversationId)}`),
  // chat: { conversation_id, message_id } or { doc_session_id, doc_message_id }
  supportHistoryPreview: (chat) => request(`/api/support/history-preview?${new URLSearchParams(chat)}`),
  supportFileUrl: (aid, inline = false) => `/api/support/attachments/${encodeURIComponent(aid)}/download${inline ? "?inline=true" : ""}`,
  // the admins' support inbox
  adminSupportSummary: () => request("/api/admin/support/summary"),
  adminPushKey: () => request("/api/admin/support/push"),
  adminPushSubscribe: (sub) => request("/api/admin/support/push/subscribe", { body: sub }),
  adminPushUnsubscribe: (endpoint) => request("/api/admin/support/push/unsubscribe", { body: { endpoint } }),
  adminPushTest: () => request("/api/admin/support/push/test", { method: "POST" }),
  adminSupportList: (filters = {}) => {
    const qs = new URLSearchParams(Object.entries(filters).filter(([, v]) => v !== "" && v != null)).toString();
    return request(`/api/admin/support/conversations${qs ? `?${qs}` : ""}`);
  },
  adminSupportGet: (id) => request(`/api/admin/support/conversations/${encodeURIComponent(id)}`),
  adminSupportSend: (id, text, attachmentIds = [], internal = false) =>
    request(`/api/admin/support/conversations/${encodeURIComponent(id)}/messages`,
            { body: { text, attachment_ids: attachmentIds, internal } }),
  adminSupportUpdate: (id, patch) =>
    request(`/api/admin/support/conversations/${encodeURIComponent(id)}`, { method: "PATCH", body: patch }),
  adminSupportRead: (id) => request(`/api/admin/support/conversations/${encodeURIComponent(id)}/read`, { method: "POST" }),

  // answer monitoring: the partner notice, and the admins' Answer quality tab
  monitoringNotice: () => request("/api/monitoring/notice"),
  monitoringAck: (version) => request("/api/monitoring/notice/ack", { body: { version } }),
  qualitySettings: () => request("/api/admin/quality/settings"),
  qualitySaveSettings: (values) => request("/api/admin/quality/settings", { method: "PUT", body: values }),
  qualityImportSaved: () => request("/api/admin/quality/import-saved", { method: "POST" }),
  qualityOverview: (days = 30) => request(`/api/admin/quality/overview?days=${days}`),
  qualityAnswers: (filters = {}) => request(`/api/admin/quality/answers?${qs(filters)}`),
  qualityExportUrl: (filters = {}) => `/api/admin/quality/answers.csv?${qs(filters)}`,
  qualityAnswer: (id) => request(`/api/admin/quality/answers/${id}`),
  qualityReview: (ids, status, note = "", correctedAnswer = null) =>
    request("/api/admin/quality/review", { body: { ids, status, note, corrected_answer: correctedAnswer } }),
  qualityGolden: (id, item) => request(`/api/admin/quality/answers/${id}/golden`, { body: item }),
  qualityTasks: (status = "", kind = "") => request(`/api/admin/quality/tasks?${qs({ status, kind })}`),
  qualityCreateTask: (task) => request("/api/admin/quality/tasks", { body: task }),
  qualitySetTask: (id, status) => request(`/api/admin/quality/tasks/${id}`, { method: "PATCH", body: { status } }),
  qualityGroups: (kind, days = 30, showFixed = false) =>
    request(`/api/admin/quality/groups?${qs({ kind, days, show_fixed: showFixed || "" })}`),
  qualityMarkFixed: (groupKey, note = "", kbPath = "", fixed = true) =>
    request("/api/admin/quality/groups/fixed", { body: { group_key: groupKey, note, kb_path: kbPath, fixed } }),

  // own AI provider keys (BYOK): a key is sent once, when it is added; the server never sends it back
  byok: () => request("/api/byok"),
  byokAdd: (key) => request("/api/byok/keys", { body: key }),
  byokTest: (provider) => request(`/api/byok/keys/${encodeURIComponent(provider)}/test`, { method: "POST" }),
  byokModels: (provider, fast, answer) =>
    request(`/api/byok/keys/${encodeURIComponent(provider)}`, { method: "PATCH", body: { fast_model: fast, answer_model: answer } }),
  byokRemove: (provider) => request(`/api/byok/keys/${encodeURIComponent(provider)}`, { method: "DELETE" }),
  byokPrefs: (prefs) => request("/api/byok/prefs", { method: "PUT", body: prefs }),

  // usage and billing (always the logged-in user's own)
  usage: () => request("/api/usage/current"),
  usageDaily: (range = "7d") => request(`/api/usage/daily?range=${range}`),
  usageByModel: (range = "period") => request(`/api/usage/by-model?range=${range}`),
  usageHistory: (offset = 0, limit = 25) => request(`/api/usage/history?offset=${offset}&limit=${limit}`),
  plans: () => request("/api/plans"),
  subscription: () => request("/api/subscription"),
  checkout: (planId) => request("/api/subscription/checkout", { body: { plan_id: planId } }),
  startTrial: (planId) => request("/api/subscription/trial", { body: { plan_id: planId } }),
  downgrade: (planId) => request("/api/subscription/downgrade", { body: { plan_id: planId } }),
  cancelSubscription: () => request("/api/subscription/cancel", { method: "POST" }),
  verifyCheckout: (checkoutId, payload) => request("/api/subscription/verify", { body: { checkout_id: checkoutId, payload } }),
  mockComplete: (checkoutId, outcome) => request("/api/subscription/mock/complete", { body: { checkout_id: checkoutId, outcome } }),
  // team (seats) and invoices
  team: () => request("/api/team"),
  teamAdd: (email, role = "member") => request("/api/team/members", { body: { email, role } }),
  teamRole: (userId, role) => request(`/api/team/members/${userId}`, { method: "PATCH", body: { role } }),
  teamRemove: (userId) => request(`/api/team/members/${userId}`, { method: "DELETE" }),
  teamCancelRequest: (userId) => request(`/api/team/requests/${userId}`, { method: "DELETE" }),
  overageOptIn: (optIn) => request("/api/team/overage", { method: "PUT", body: { opt_in: optIn } }),
  invoices: () => request("/api/invoices"),
  invoicePdfUrl: (id) => `/api/invoices/${id}/pdf`,

  // admin: billing and usage
  billingOverview: () => request("/api/admin/billing/overview"),
  billingDaily: () => request("/api/admin/billing/daily"),
  billingUsers: (q = "") => request(`/api/admin/billing/users?q=${encodeURIComponent(q)}`),
  billingUser: (id) => request(`/api/admin/billing/users/${id}`),
  billingAssignPlan: (id, planId) => request(`/api/admin/billing/users/${id}/plan`, { body: { plan_id: planId } }),
  billingLedger: (filters = {}) => {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(filters)) if (v !== "" && v != null) qs.set(k, v);
    return request(`/api/admin/billing/ledger?${qs}`);
  },
  billingPlans: () => request("/api/admin/billing/plans"),
  billingSavePlan: (plan, id) =>
    request(id ? `/api/admin/billing/plans/${id}` : "/api/admin/billing/plans", { method: id ? "PUT" : "POST", body: plan }),
  billingPrices: () => request("/api/admin/billing/prices"),
  billingSetPrice: (p) => request("/api/admin/billing/prices", { body: p }),
  billingSettings: () => request("/api/admin/billing/settings"),
  billingSaveSettings: (s) => request("/api/admin/billing/settings", { method: "PUT", body: s }),
  sharingTerms: () => request("/api/admin/billing/sharing-terms"),
  saveSharingTerms: (t) => request("/api/admin/billing/sharing-terms", { method: "PUT", body: t }),
  billingPayments: () => request("/api/admin/billing/payments"),
  billingChargeStatus: (id, status) => request(`/api/admin/billing/charges/${id}`, { method: "PATCH", body: { status } }),
  billingRebuildTotals: () => request("/api/admin/billing/rebuild-totals", { method: "POST" }),
  billingMockEvent: (subId, kind) => request(`/api/admin/billing/mock/subscriptions/${subId}`, { body: { kind } }),
  billingProfit: (filters = {}) => {
    const qs = new URLSearchParams(Object.entries(filters).filter(([, v]) => v !== "" && v != null)).toString();
    return request(`/api/admin/billing/profit${qs ? `?${qs}` : ""}`);
  },
  billingSimulate: (seatsTotal = 50) => request(`/api/admin/billing/simulate?seats_total=${seatsTotal}`),
  billingAdjustSeat: (userId, amount, reason) => request(`/api/admin/billing/seats/${userId}/adjust`, { body: { amount, reason } }),
  billingCollectCharge: (id) => request(`/api/admin/billing/charges/${id}/collect`, { method: "POST" }),
  billingInvoices: () => request("/api/admin/billing/invoices"),
  billingInvoicePdfUrl: (id) => `/api/admin/billing/invoices/${id}/pdf`,
  billingAudit: (action = "") => request(`/api/admin/billing/audit${action ? `?action=${encodeURIComponent(action)}` : ""}`),
  billingOrgs: () => request("/api/admin/billing/orgs"),

  // admin console (admin role)
  adminStats: () => request("/api/admin/stats"),
  adminUsers: () => request("/api/admin/users"),
  adminCreateUser: (email, name, password, accountType, mobile) =>
    request("/api/admin/users", { body: { email, name, password, ...(mobile ? { mobile } : {}), ...(accountType ? { account_type: accountType } : {}) } }),
  adminUpdateUser: (id, patch) => request(`/api/admin/users/${id}`, { method: "PATCH", body: patch }),
  adminDeleteUser: (id) => request(`/api/admin/users/${id}`, { method: "DELETE" }),
  adminActivity: (userId, limit = 200) => request(`/api/admin/activity?limit=${limit}${userId ? `&user_id=${userId}` : ""}`),

  // knowledge-base documents (admin role)
  kb: () => request("/api/admin/kb"),
  kbProcess: (paths) => request("/api/admin/kb/process", { body: { paths } }),
  kbSyncFolder: (full = false) => request("/api/admin/kb/sync", { body: { full } }),
  kbDelete: (paths) => request("/api/admin/kb/delete", { body: { paths } }),
  kbArchive: (paths) => request("/api/admin/kb/archive", { body: { paths } }),
  kbApprove: (paths, revoke = false) => request("/api/admin/kb/approve", { body: { paths, revoke } }),
  kbRestore: (paths) => request("/api/admin/kb/restore", { body: { paths } }),
  kbDeleteArchived: (paths) => request("/api/admin/kb/archived/delete", { body: { paths } }),
  kbPreview: (path) => request(`/api/admin/kb/preview?path=${encodeURIComponent(path)}`),
  kbSearch: (query, loanType) => request("/api/admin/kb/search", { body: { query, loan_type: loanType || null } }),
  kbDocument: (path) => request(`/api/admin/kb/document?path=${encodeURIComponent(path)}`),
  kbUpdateDocument: (path, fields) => request("/api/admin/kb/document", { method: "PATCH", body: { path, ...fields } }),
  kbActivateVersion: (path, version) => request("/api/admin/kb/versions/activate", { body: { path, version } }),
  kbDecide: (id, body) => request(`/api/admin/kb/pending/${encodeURIComponent(id)}/decide`, { body }),
  kbPendingPreview: (id) => request(`/api/admin/kb/pending/${encodeURIComponent(id)}/preview`),
  kbPendingReview: (id, docId) =>
    request(`/api/admin/kb/pending/${encodeURIComponent(id)}/review?doc_id=${encodeURIComponent(docId)}`),
  kbVersionCompare: (path, version) =>
    request(`/api/admin/kb/versions/compare?path=${encodeURIComponent(path)}&version=${version}`),
  kbHistorySearch: (query) => request("/api/admin/kb/history-search", { body: { query } }),
  kbVerifyGet: ({ path, pendingId }) =>
    request(`/api/admin/kb/verify?${pendingId ? `pending_id=${encodeURIComponent(pendingId)}` : `path=${encodeURIComponent(path)}`}`),
  kbVerifySave: ({ path, pendingId }, text, { checked = [], baseAt = null, acceptWarnings = false } = {}) =>
    request("/api/admin/kb/verify", { body: { path: path || null, pending_id: pendingId || null, text, checked,
                                              base_at: baseAt, accept_warnings: acceptWarnings } }),
  kbVerifyRecheck: ({ path, pendingId }) =>
    request("/api/admin/kb/verify/recheck", { body: { path: path || null, pending_id: pendingId || null } }),
  kbVerifyPageUrl: ({ path, pendingId }, page) =>
    `/api/admin/kb/verify/page?page=${page}&${pendingId ? `pending_id=${encodeURIComponent(pendingId)}` : `path=${encodeURIComponent(path)}`}`,
  kbVerifyRemove: ({ path, pendingId }) =>
    request("/api/admin/kb/verify/remove", { body: { path: path || null, pending_id: pendingId || null } }),
  kbPendingFileUrl: (id) => `/api/admin/kb/pending/${encodeURIComponent(id)}/file`,
  kbAudit: (params) => request(`/api/admin/kb/audit?${new URLSearchParams(
    Object.entries(params).filter(([, v]) => v !== "" && v != null))}`),
  kbDuplicates: () => request("/api/admin/kb/duplicates"),
  bankerQuality: (limit = 20) => request(`/api/admin/kb/banker-quality?limit=${limit}`),
  aliases: () => request("/api/admin/kb/aliases"),
  aliasAdd: (kind, alias, canonical) => request("/api/admin/kb/aliases", { body: { kind, alias, canonical } }),
  aliasRemove: (kind, alias) => request("/api/admin/kb/aliases/remove", { body: { kind, alias } }),
  officialSites: () => request("/api/admin/kb/official-sites"),
  officialSiteAdd: (institution, domain, note) => request("/api/admin/kb/official-sites", { body: { institution, domain, note } }),
  officialSiteBlock: (domain, note) => request("/api/admin/kb/official-sites/block", { body: { domain, note } }),
  officialSiteUnblock: (domain) => request("/api/admin/kb/official-sites/unblock", { body: { domain } }),
  facts: (status = "") => request(`/api/admin/kb/facts?status=${encodeURIComponent(status)}`),
  factsImport: (file) => { const fd = new FormData(); fd.append("file", file); return request("/api/admin/kb/facts/import", { body: fd }); },
  factsApprove: (ids) => request("/api/admin/kb/facts/approve", { body: { ids } }),
  factsDelete: (ids) => request("/api/admin/kb/facts/delete", { body: { ids } }),
  factsExtractStatus: () => request("/api/admin/kb/facts/extract"),
  factsExtract: () => request("/api/admin/kb/facts/extract", { method: "POST" }),
  factsResearchStatus: () => request("/api/admin/kb/facts/research"),
  factsResearch: (pairs) => request("/api/admin/kb/facts/research", { body: { pairs } }),
  checklist: () => request("/api/admin/kb/checklist"),
  checklistSave: (line, id) => request(id ? `/api/admin/kb/checklist/${id}` : "/api/admin/kb/checklist", { method: id ? "PUT" : "POST", body: line }),
  checklistRemove: (id) => request(`/api/admin/kb/checklist/${id}`, { method: "DELETE" }),
  kbMerge: (keep, others) => request("/api/admin/kb/merge", { body: { keep, others } }),
  kbVersionPreview: (path, version) =>
    request(`/api/admin/kb/versions/preview?path=${encodeURIComponent(path)}&version=${version}`),
  kbDownloadUrl: (path, archived = false) =>
    `/api/admin/kb/download?path=${encodeURIComponent(path)}${archived ? "&archived=true" : ""}`,

  // sponsored cards
  adHide: (id) => request(`/api/ads/${id}/hide`, { method: "POST" }),
  adReport: (id, reason, note = "") => request(`/api/ads/${id}/report`, { body: { reason, note } }),
  adminAds: () => request("/api/admin/ads"),
  adminAdSave: (ad, id) => request(id ? `/api/admin/ads/${id}` : "/api/admin/ads", { method: id ? "PUT" : "POST", body: ad }),
  adminAdActive: (id, active) => request(`/api/admin/ads/${id}`, { method: "PATCH", body: { active } }),
  adminAdDelete: (id) => request(`/api/admin/ads/${id}`, { method: "DELETE" }),
  adminAdImage: (id, file) => { const fd = new FormData(); fd.append("file", file, file.name); return request(`/api/admin/ads/${id}/image`, { body: fd }); },
  adminAdReport: (id) => request(`/api/admin/ads/${id}/report`),

  // Admin > SEO: the public Marketplace pages' search text (SEO_ADMIN_PROMPT.md)
  adminSeoPages: () => request("/api/admin/seo/pages"),
  adminSeoPage: (path) => request(`/api/admin/seo/page?path=${encodeURIComponent(path)}`),
  adminSeoSaveDraft: (draft) => request("/api/admin/seo/draft", { method: "PUT", body: draft }),
  adminSeoPublish: (path) => request("/api/admin/seo/publish", { body: { path } }),
  adminSeoDiscard: (path) => request("/api/admin/seo/discard", { body: { path } }),
  adminSeoReset: (path) => request("/api/admin/seo/reset", { body: { path } }),
  adminLearnArticles: () => request("/api/admin/learn/articles"),
  adminLearnArticle: (slug) => request(`/api/admin/learn/article?slug=${encodeURIComponent(slug)}`),
  adminLearnSaveDraft: (article) => request("/api/admin/learn/draft", { method: "PUT", body: article }),
  adminLearnPublish: (slug) => request("/api/admin/learn/publish", { body: { slug } }),
  adminLearnUnpublish: (slug) => request("/api/admin/learn/unpublish", { body: { slug } }),
  adminLearnDiscard: (slug) => request("/api/admin/learn/discard", { body: { slug } }),
  adminLearnRestore: (slug, versionId) => request("/api/admin/learn/restore", { body: { slug, version_id: versionId } }),
  adminLearnPreview: (title, body) => request("/api/admin/learn/preview", { body: { title, body } }),
  adminSeoHealth: () => request("/api/admin/seo/health"),
  adminSeoSettings: () => request("/api/admin/seo/settings"),
  adminSeoSaveSettings: (settings) => request("/api/admin/seo/settings", { method: "PUT", body: settings }),
  adminSeoPreview: (title, text) => request("/api/admin/seo/preview", { body: { title, text } }),
  adminSeoRestore: (path, versionId) => request("/api/admin/seo/restore", { body: { path, version_id: versionId } }),
  // Admin > Traffic (TRAFFIC.md)
  adminTraffic: (days, admins) => request(`/api/admin/traffic/summary?${qs({ days, admins: admins || null })}`),
  adminTrafficAccounts: (days, admins) => request(`/api/admin/traffic/accounts?${qs({ days, admins: admins || null })}`),
  adminTrafficAccount: (id) => request(`/api/admin/traffic/accounts/${id}`),
  adminTrafficSettings: () => request("/api/admin/traffic/settings"),
  adminTrafficSaveSettings: (settings) => request("/api/admin/traffic/settings", { method: "PUT", body: settings }),
  // Loan Health enquiries: the public "Talk to a loan expert" form and Admin > Enquiries
  enquirySend: (form) => request("/api/enquiries", { body: form }),
  enquiryMe: () => request("/api/enquiries/me"),
  // Leads CRM: a General User's "Yes, contact me" on their case card (LEADS_CRM)
  myLeads: () => request("/api/leads/mine"),
  leadContact: (id, body) => request(`/api/leads/${encodeURIComponent(id)}/contact`, { body }),
  adminLeads: (params) => request(`/api/admin/leads?${qs(params)}`),
  adminLead: (id) => request(`/api/admin/leads/${encodeURIComponent(id)}`),
  adminLeadsReport: (period) => request(`/api/admin/leads/report?${qs({ period })}`),
  // admins only: the list with these filters as CSV: { blob, name }
  adminLeadsCsv: async (params) => {
    const res = await fetch(`/api/admin/leads/export.csv?${qs(params)}`, { credentials: "same-origin" });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      if (res.status === 401) onUnauthorized();
      throw httpError(res.status, data.detail);
    }
    const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "")?.[1] || "9paisa-leads.csv";
    return { blob: await res.blob(), name };
  },
  adminLeadUpdate: (id, body) => request(`/api/admin/leads/${encodeURIComponent(id)}`, { method: "PATCH", body }),
  adminLeadNote: (id, text) => request(`/api/admin/leads/${encodeURIComponent(id)}/notes`, { body: { text } }),
  adminLeadCall: (id, outcome, note) => request(`/api/admin/leads/${encodeURIComponent(id)}/calls`, { body: { outcome, note } }),
  adminLeadAssign: (id, owner_id) => request(`/api/admin/leads/${encodeURIComponent(id)}/owner`, { method: "PUT", body: { owner_id } }),
  adminLeadAddLender: (id, body) => request(`/api/admin/leads/${encodeURIComponent(id)}/lenders`, { body }),
  adminLeadUpdateLender: (id, row, body) => request(`/api/admin/leads/${encodeURIComponent(id)}/lenders/${encodeURIComponent(row)}`, { method: "PATCH", body }),
  adminLeadRemoveLender: (id, row) => request(`/api/admin/leads/${encodeURIComponent(id)}/lenders/${encodeURIComponent(row)}`, { method: "DELETE" }),
  adminLeadDocument: (id, item, received) => request(`/api/admin/leads/${encodeURIComponent(id)}/documents`, { method: "PUT", body: { item, received } }),
  adminLeadReply: (id, text, send_email, send_whatsapp) =>
    request(`/api/admin/leads/${encodeURIComponent(id)}/replies`, { body: { text, send_email, send_whatsapp } }),
  enquiryStatus: (token) => request(`/api/enquiries/${encodeURIComponent(token)}`),
  adminEnquiries: (status, q, kind) => request(`/api/admin/enquiries?${qs({ status, q, kind })}`),
  adminEnquiry: (id) => request(`/api/admin/enquiries/${id}`),
  adminEnquiryUpdate: (id, body) => request(`/api/admin/enquiries/${id}`, { method: "PATCH", body }),
  adminEnquiryNote: (id, text) => request(`/api/admin/enquiries/${id}/notes`, { body: { text } }),
  adminEnquiryReply: (id, text, sendEmail, sendWhatsapp) => request(`/api/admin/enquiries/${id}/replies`, { body: { text, send_email: sendEmail, send_whatsapp: sendWhatsapp } }),

  // RAG quality (admin role): traces, test bench, golden tests, configuration
  ragConfig: () => request("/api/admin/rag/config"),
  checklistCoverage: () => request("/api/admin/rag/checklist-coverage"),
  policyCoverage: (minRms = 1) => request(`/api/admin/rag/policy-coverage?min_rms=${minRms}`),
  ragTraces: (q = "", only = "") =>
    request(`/api/admin/rag/traces?q=${encodeURIComponent(q)}&only=${encodeURIComponent(only)}`),
  ragTrace: (id, expect = {}) => {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(expect)) if (v !== "" && v != null) qs.set(k, v);
    return request(`/api/admin/rag/traces/${encodeURIComponent(id)}?${qs}`);
  },
  ragTest: (body) => request("/api/admin/rag/test", { body }),
  ragGolden: () => request("/api/admin/rag/golden"),
  ragGoldenSave: (item, id) =>
    request(id ? `/api/admin/rag/golden/${id}` : "/api/admin/rag/golden", { method: id ? "PUT" : "POST", body: item }),
  ragGoldenDelete: (id) => request(`/api/admin/rag/golden/${id}`, { method: "DELETE" }),
  ragGoldenRun: () => request("/api/admin/rag/golden/run", { method: "POST" }),
  ragRun: (id) => request(`/api/admin/rag/golden/runs/${id}`),
  ragRunResume: (id) => request(`/api/admin/rag/golden/runs/${id}/resume`, { method: "POST" }),
  ragRunBaseline: (id) => request(`/api/admin/rag/golden/runs/${id}/baseline`, { method: "POST" }),
  // answer feedback review (FEEDBACK_REVIEW.md): filters = {status, rating, reason, root_cause, assignee, priority,
  // lender, source, since, until, q, overdue, limit, offset}
  ragFeedback: (filters = {}) => request(`/api/admin/rag/feedback?${qs(filters)}`),
  ragFeedbackCsvUrl: (filters = {}) => `/api/admin/rag/feedback/export.csv?${qs(filters)}`,
  ragFeedbackMeta: () => request("/api/admin/rag/feedback/meta"),
  ragFeedbackSummary: () => request("/api/admin/rag/feedback/summary"),
  ragFeedbackInsights: (weeks = 12) => request(`/api/admin/rag/feedback/insights?weeks=${weeks}`),
  ragFeedbackDetail: (id) => request(`/api/admin/rag/feedback/${id}`),
  ragFeedbackStatus: (id, body) => request(`/api/admin/rag/feedback/${id}/status`, { body }),
  ragFeedbackTriage: (id, fields) => request(`/api/admin/rag/feedback/${id}/triage`, { body: fields }),
  ragFeedbackNote: (id, text) => request(`/api/admin/rag/feedback/${id}/note`, { body: { text } }),
  ragFeedbackRerun: (id) => request(`/api/admin/rag/feedback/${id}/rerun`, { body: {} }),
  ragFeedbackAsk: (id, text) => request(`/api/admin/rag/feedback/${id}/ask`, { body: { text } }),
  ragFeedbackNotifyText: (id) => request(`/api/admin/rag/feedback/${id}/notify-text`),
  ragFeedbackNotify: (id, text) => request(`/api/admin/rag/feedback/${id}/notify`, { body: { text } }),
  ragFeedbackBulk: (ids, action, value, note = "") =>
    request("/api/admin/rag/feedback/bulk", { body: { ids, action, value: value == null ? null : String(value), note } }),
  // customer input templates (Admin > Loan management; CUSTOMER_TEMPLATES_PROMPT.md)
  qtList: () => request("/api/admin/templates"),
  qtGet: (cat) => request(`/api/admin/templates/${encodeURIComponent(cat)}`),
  qtSaveDraft: (cat, sections, note = "", title = null) =>
    request(`/api/admin/templates/${encodeURIComponent(cat)}/draft`, { method: "PUT", body: { sections, note, title } }),
  qtDiscardDraft: (cat) => request(`/api/admin/templates/${encodeURIComponent(cat)}/draft`, { method: "DELETE" }),
  qtCheck: (cat, version) => request(`/api/admin/templates/${encodeURIComponent(cat)}/check${version ? `?version=${version}` : ""}`),
  qtPublish: (cat, note = "") => request(`/api/admin/templates/${encodeURIComponent(cat)}/publish`, { body: { note } }),
  qtStatus: (cat, status) => request(`/api/admin/templates/${encodeURIComponent(cat)}/status`, { method: "PUT", body: { status } }),
  qtDuplicate: (cat, body) => request(`/api/admin/templates/${encodeURIComponent(cat)}/duplicate`, { body }),
  qtDelete: (cat) => request(`/api/admin/templates/${encodeURIComponent(cat)}`, { method: "DELETE" }),
  qtChoices: (cat) => request(`/api/admin/templates/${encodeURIComponent(cat)}/scenario-choices`),
  qtPreview: (cat, answers, version = null) =>
    request(`/api/admin/templates/${encodeURIComponent(cat)}/preview`, { body: { answers, version, draft: version == null } }),
  qtScenarios: (cat) => request(`/api/admin/templates/${encodeURIComponent(cat)}/scenarios`),
  qtSaveScenario: (cat, body) => request(`/api/admin/templates/${encodeURIComponent(cat)}/scenarios`, { body }),
  qtDeleteScenario: (cat, id) => request(`/api/admin/templates/${encodeURIComponent(cat)}/scenarios/${id}`, { method: "DELETE" }),
  qtDiff: (cat, a, b = null) => request(`/api/admin/templates/${encodeURIComponent(cat)}/diff?a=${a}${b ? `&b=${b}` : ""}`),
  qtRollback: (cat, version) => request(`/api/admin/templates/${encodeURIComponent(cat)}/rollback`, { body: { version } }),
  qtLibrary: (q = "") => request(`/api/admin/templates/library?q=${encodeURIComponent(q)}`),
  qtSaveQuestion: (q, create) => request(create ? "/api/admin/templates/library" :
    `/api/admin/templates/library/${encodeURIComponent(q.key)}`, { method: create ? "POST" : "PUT", body: q }),
  qtDeleteQuestion: (key) => request(`/api/admin/templates/library/${encodeURIComponent(key)}`, { method: "DELETE" }),
  qtTranslate: (key, body) => request(`/api/admin/templates/library/${encodeURIComponent(key)}/translation`, { method: "PUT", body }),
  ragFeedbackReview: (id, status, note = "") =>
    request(`/api/admin/rag/feedback/${id}`, { method: "PUT", body: { status, note } }),
  ragFeedbackGolden: (id, item) => request(`/api/admin/rag/feedback/${id}/golden`, { body: item }),

  // policies and audit (admin session, or the admin key)
  ingest: (adminKey, file, lender, loanType) => {
    const fd = new FormData();
    fd.append("file", file); fd.append("lender", lender || ""); fd.append("loan_type", loanType || "");
    return request("/api/ingest", { body: fd, headers: adminHeaders(adminKey) });
  },
  policies: (adminKey) => request("/api/policies", { headers: adminHeaders(adminKey) }),
  deleteDoc: (adminKey, id) =>
    request(`/api/policies/doc/${encodeURIComponent(id)}`, { method: "DELETE", headers: adminHeaders(adminKey) }),
  audit: (adminKey) => request("/api/audit", { headers: adminHeaders(adminKey) }),
  kbStatus: () => request("/api/kb/status"),
  kbSync: (full = false) => request(`/api/kb/sync?full=${full}`, { method: "POST" }),

  // voice (app/api/voice.py): 404 when VOICE_ASSISTANT is off for this account. A transcript is then sent through
  // the chat's own endpoints, exactly like typed text.
  voiceConfig: () => request("/api/voice/config"),
  // the account's voice settings (VOICE_V2 stage 2)
  voiceSettings: () => request("/api/voice/settings"),
  voiceSaveSettings: (values) => request("/api/voice/settings", { method: "PUT", body: values }),
  // a voice session in a New Chat conversation ended (VOICE_V2 stage 5): {voice} = the chat's voice summary
  voiceRecordSession: (body) => request("/api/voice/sessions", { body }),
  // the voice audit (VOICE_V2 stage 6): "session_start", "session_end" (seconds), "permission_denied"; never words
  voiceEvent: (kind, seconds = null, detail = "") => request("/api/voice/events", { body: { kind, seconds, detail } }),
  // Admin > AI Intelligence > Voice (app/api/voice_admin.py)
  voiceAdminSettings: () => request("/api/voice-admin/settings"),
  voiceAdminSaveSettings: (values) => request("/api/voice-admin/settings", { method: "PUT", body: values }),
  voiceAdminResetSettings: () => request("/api/voice-admin/settings", { method: "DELETE" }),
  voiceAdminProviders: (hours = 24) => request(`/api/voice-admin/providers?hours=${hours}`),
  voiceAdminUsage: (hours = 24) => request(`/api/voice-admin/usage?hours=${hours}`),
  voiceAdminAudit: (kind = "", limit = 200) =>
    request(`/api/voice-admin/audit?limit=${limit}${kind ? `&kind=${encodeURIComponent(kind)}` : ""}`),
  // language (MULTILINGUAL): the chat's language ("hi", "hi-latn", "mr", "mr-latn"; null = English)
  voiceTranscribe: (blob, seconds, language = null) => {
    const fd = new FormData();
    const ext = /mp4/.test(blob.type) ? "m4a" : /ogg/.test(blob.type) ? "ogg" : "webm";
    fd.append("file", blob, `speech.${ext}`);
    fd.append("seconds", String(Math.round(seconds * 10) / 10));
    if (language) fd.append("language", language);
    return request("/api/voice/transcribe", { body: fd });
  },
  // summary (VOICE_V2 stage 4): a long structured answer's first part is its spoken summary ("summary": true back)
  voiceSpeech: (text, start = 0, seconds = 20, language = null, summary = false) =>
    request("/api/voice/speech", { body: { text, start, seconds, language, summary } }),
  voiceReadback: (text, question, loanType, language = null) =>
    request("/api/voice/readback", { body: { text, question, loan_type: loanType || null, language } }),
  // the account's language preference and, with conversation_id, the chat's language (app/api/multilingual.py)
  setLanguage: (language) => request("/api/language", { method: "PUT", body: { language } }),
  language: (conversationId) =>
    request(`/api/language${conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : ""}`),
};

/** The paid voice's MP3 for one piece of text (a Blob). Throws code "use_browser_voice" when the device's own voice
 *  should be used instead. */
export async function voiceSpeak(text, speaker, signal, language = null) {
  const res = await fetch("/api/voice/speak", {
    method: "POST", credentials: "same-origin", signal, headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, speaker: speaker || null, language }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw httpError(res.status, data.detail);
  }
  return res.blob();
}

// Multi-file upload with progress (fetch cannot report upload progress). onProgress gets 0..1.
/** Stage files for checking. target: path of the document they update (optional). */
export function uploadKbFiles(files, folder, target, onProgress) {
  return new Promise((resolve, reject) => {
    const fd = new FormData();
    for (const f of files) fd.append("files", f, f.name);
    fd.append("folder", folder || "");
    fd.append("target", target || "");
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/admin/kb/upload");
    xhr.withCredentials = true;
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress?.(e.loaded / e.total); };
    xhr.onload = () => {
      let data = {};
      try { data = JSON.parse(xhr.responseText); } catch { /* not JSON */ }
      if (xhr.status === 401) onUnauthorized();
      if (xhr.status >= 200 && xhr.status < 300) resolve(data);
      else reject(new Error(typeof data.detail === "string" ? data.detail : `Upload failed (${xhr.status})`));
    };
    xhr.onerror = () => reject(new Error("Upload failed: the connection was interrupted."));
    xhr.send(fd);
  });
}

/** One file for a support message, with progress (0..1) and a way to cancel it: { promise, abort }.
 *  path: the conversation's attachments endpoint (partner or admin). Resolves with the stored file. */
export function uploadSupportFile(path, file, onProgress, fields = null) {
  const xhr = new XMLHttpRequest();
  const promise = new Promise((resolve, reject) => {
    const fd = new FormData();
    fd.append("file", file, file.name);
    Object.entries(fields || {}).forEach(([k, v]) => fd.append(k, v));   // other form fields sent with the file
    xhr.open("POST", path);
    xhr.withCredentials = true;
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress?.(e.loaded / e.total); };
    xhr.onload = () => {
      let data = {};
      try { data = JSON.parse(xhr.responseText); } catch { /* not JSON */ }
      if (xhr.status === 401) onUnauthorized();
      if (xhr.status >= 200 && xhr.status < 300) resolve(data);
      else reject(new Error(typeof data.detail === "string" ? data.detail : data.detail?.message || `Upload failed (${xhr.status})`));
    };
    xhr.onerror = () => reject(new Error("Upload failed: the connection was interrupted."));
    xhr.onabort = () => { const e = new Error("Upload canceled."); e.name = "AbortError"; reject(e); };
    xhr.send(fd);
  });
  return { promise, abort: () => xhr.abort() };
}

/** Read a server-sent-event stream from a POST; calls onEvent(kind, data) for each event. */
async function readEvents(path, body, onEvent, signal) {
  let res;
  try {
    res = await fetch(path, {
      method: "POST", credentials: "same-origin", signal,
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
  } catch (e) {
    if (e.name === "AbortError") throw e;
    const err = new Error("Could not reach the server. Check your connection and try again.");
    err.network = true;
    throw err;
  }
  if (!res.ok) {
    const d = await res.json().catch(() => ({}));
    if (res.status === 401) onUnauthorized();
    throw httpError(res.status, d.detail);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    let chunk;
    try { chunk = await reader.read(); }
    catch (e) {
      if (e.name === "AbortError" || signal?.aborted) { const a = new Error("Stopped"); a.name = "AbortError"; throw a; }
      const err = new Error("The connection was interrupted.");
      err.network = true;
      throw err;
    }
    if (chunk.done) break;
    buffer += decoder.decode(chunk.value, { stream: true });
    let i;
    while ((i = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, i);
      buffer = buffer.slice(i + 2);
      const kind = (block.match(/^event: (.*)$/m) || [])[1];
      const data = JSON.parse((block.match(/^data: (.*)$/m) || [])[1] || "null");
      if (onEvent(kind, data) === false) return;
    }
  }
}

/**
 * Streamed AI answer: status steps, then tokens as the model writes them, then (if the answer failed the source
 * check and was rewritten) the whole corrected answer, then the cited sources and, if a figure in the answer was
 * not found in those sources, a verification warning.
 * Resolves when the server sends 'done'. Rejects with .network when the stream breaks off,
 * with .server for an error the server reported, or with an AbortError when stopped.
 */
export async function streamChat(body, { onStatus, onToken, onReplace, onSources, onVerification, onConfidence, onState, onPlaces, onCase, onUsage, onAd, onNextAction, onDecision, signal }) {
  let done = false;
  await readEvents("/api/chat/stream", body, (kind, data) => {
    if (kind === "status") onStatus?.(data);
    else if (kind === "token") onToken?.(data);
    else if (kind === "replace") onReplace?.(data);
    else if (kind === "sources") onSources?.(data);
    else if (kind === "verification") onVerification?.(data);
    else if (kind === "confidence") onConfidence?.(data);    // high / medium / low, after the claim check
    else if (kind === "state") onState?.(data);              // {state, retry, notice, actions} (app/rag/states.py)
    else if (kind === "places") onPlaces?.(data);          // lender branches for a map (customer profiles)
    else if (kind === "case") onCase?.(data);              // the chat's loan case this answer is about (no figures)
    else if (kind === "next_action") onNextAction?.(data); // KNOWLEDGE_GAPS: what to do when lenders can't be concluded
    else if (kind === "decision") onDecision?.(data);      // PARTNER_CARD: the app-built decision card, before the text
    else if (kind === "ad") onAd?.(data);
    else if (kind === "usage") onUsage?.(data);
    else if (kind === "done") { done = true; return false; }
    else if (kind === "error") {
      const err = new Error(data?.message || "Something went wrong.");
      err.server = true;
      err.state = data?.state;                               // RATE_LIMITED / TEMPORARY_SERVICE_FAILURE / INTERNAL_ERROR
      if (data?.code) { err.code = data.code; err.data = data; }   // e.g. byok_failed: the user's own provider
      throw err;
    }
    return true;
  }, signal);
  if (!done) {
    const err = new Error("The connection was interrupted.");
    err.network = true;
    throw err;
  }
}

/** A Document Chat answer, streamed like the main chat's (status, token, replace, sources, verification, usage),
 *  then 'message' with the saved answer's id. replaceLast: regenerate / edit the chat's last question. */
export async function streamDocChat(sid, question, { onStatus, onToken, onReplace, onSources, onVerification, onMessage, onCase, onUsage, signal,
                                                      replaceLast = false, via = "" }) {
  let done = false;
  await readEvents(`/api/doc-chat/sessions/${encodeURIComponent(sid)}/ask`, { question, replace_last: replaceLast, via }, (kind, data) => {
    if (kind === "status") onStatus?.(data);
    else if (kind === "token") onToken?.(data);
    else if (kind === "replace") onReplace?.(data);
    else if (kind === "sources") onSources?.(data);
    else if (kind === "verification") onVerification?.(data);
    else if (kind === "message") onMessage?.(data);
    else if (kind === "case") onCase?.(data);                 // the chat's customer case (its subject only)
    else if (kind === "usage") onUsage?.(data);
    else if (kind === "done") { done = true; return false; }
    else if (kind === "error") {
      const err = new Error(data?.message || "Something went wrong.");
      err.server = true;
      if (data?.code) { err.code = data.code; err.data = data; }
      throw err;
    }
    return true;
  }, signal);
  if (!done) {
    const err = new Error("The connection was interrupted.");
    err.network = true;
    throw err;
  }
}

// Recommendation agent: calls onStep(line) for each agent step and resolves with the final result.
export async function streamRecommend(caseData, caseId, onStep, signal, onUsage) {
  let result = null;
  await readEvents("/api/recommend/stream", { case: caseData, case_id: caseId, language: screenLanguage() }, (kind, data) => {
    if (kind === "step") onStep(data);
    else if (kind === "usage") onUsage?.(data);
    else if (kind === "result") result = data;
    else if (kind === "error") throw httpError(424, data?.code ? data : data?.message || "Recommendation failed.");
    return true;
  }, signal);
  if (!result) throw new Error("The connection closed before a result arrived. Try again.");
  return result;
}
