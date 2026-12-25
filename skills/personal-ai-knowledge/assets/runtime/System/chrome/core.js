export const HOST = "com.personalai.save";
export const MAX_TEXT_BYTES = 65_536;
export const SOURCES = Object.freeze({
  chatgpt: "ChatGPT",
  gemini: "Gemini",
  "deepseek-web": "DeepSeek",
});

const SITE_SOURCES = new Map([
  ["chatgpt.com", "chatgpt"],
  ["chat.openai.com", "chatgpt"],
  ["gemini.google.com", "gemini"],
  ["chat.deepseek.com", "deepseek-web"],
]);

export const DOCUMENT_URL_PATTERNS = [...SITE_SOURCES.keys()].map((host) => `https://${host}/*`);

const UUID = "([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})";
const CONVERSATION_PATHS = {
  chatgpt: new RegExp(`^(?:/g/g-[a-z0-9_-]+)?/c/${UUID}/?$`, "i"),
  gemini: /^(?:\/u\/\d+)?\/app\/([0-9a-f]{16})\/?$/i,
  "deepseek-web": new RegExp(`^/a/chat/s/${UUID}/?$`, "i"),
};

const encoder = new TextEncoder();

export function selectionFromClick(info) {
  // A main-frame event may include the same URL in both fields.
  const foreignFrame = info.frameUrl && (info.frameId !== 0 || info.frameUrl !== info.pageUrl);
  if ((info.frameId ?? 0) !== 0 || foreignFrame || typeof info.selectionText !== "string") {
    return null;
  }

  let url;
  try {
    url = new URL(info.pageUrl);
  } catch {
    return null;
  }

  const source = SITE_SOURCES.get(url.hostname);
  if (!source || url.protocol !== "https:" || url.port || url.username || url.password) {
    return null;
  }

  const conversationId = CONVERSATION_PATHS[source].exec(url.pathname)?.[1]?.toLowerCase();
  return { source, text: info.selectionText, conversationId };
}

export async function conversationSession(source, conversationId) {
  if (!conversationId) return undefined;
  const digest = await crypto.subtle.digest("SHA-256", encoder.encode(`${source}:${conversationId}`));
  const hex = Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0"));
  return `web-${hex.join("")}`;
}

function pad(number) {
  return String(number).padStart(2, "0");
}

export function localDateTime(date = new Date()) {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
    + `T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function originalTimestamp(value) {
  if (!/^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(value)) {
    throw new Error("请填写这条对话的原始日期和时间。");
  }

  const date = new Date(value);
  if (Number.isNaN(date.getTime()) || localDateTime(date) !== value) {
    throw new Error("这个时间在本机时区无效，请核对后重试。");
  }

  const offset = -date.getTimezoneOffset();
  const sign = offset < 0 ? "-" : "+";
  const minutes = Math.abs(offset);
  return `${value}:00${sign}${pad(Math.floor(minutes / 60))}:${pad(minutes % 60)}`;
}

export function textError(text) {
  if (typeof text !== "string" || !text.trim()) return "请输入或选定一条对话的正文。";
  if (encoder.encode(text).length > MAX_TEXT_BYTES) {
    return "正文超过 64 KiB，请分成几条保存。";
  }
  return "";
}

export function saveRequest({ source, role, text, originalTime, confirmed, session }) {
  if (!Object.hasOwn(SOURCES, source)) throw new Error("请选择对话来源。");
  if (role !== "user" && role !== "assistant") throw new Error("请选择提问或回答。");
  const invalidText = textError(text);
  if (invalidText) throw new Error(invalidText);
  if (confirmed !== true) throw new Error("请确认这是你本人的对话，且已核对原始时间。");

  const request = {
    version: 1,
    source,
    role,
    text,
    at: originalTimestamp(originalTime),
    confirmed: true,
  };
  if (typeof session === "string" && /^web-[0-9a-f]{64}$/.test(session)) {
    request.session = session;
  }
  return request;
}

export function saveResult(response) {
  if (response?.ok === true && response.added === 1) {
    return { saved: true, message: "已保存到本机归档。" };
  }
  if (response?.ok === true && response.added === 0) {
    return { saved: true, message: "相同内容已归档。" };
  }
  if (response?.ok === false && typeof response.error === "string" && response.error.trim()) {
    return { saved: false, message: response.error.trim().slice(0, 160) };
  }
  return { saved: false, message: "本地归档返回未知结果，请检查归档后再试。" };
}
