import { conversationSession, DOCUMENT_URL_PATTERNS, selectionFromClick, textError } from "./core.js";

const MENU_ID = "archive-personal-ai-selection";
const POPUP_URL = chrome.runtime.getURL("save.html");
const drafts = new Map();

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: MENU_ID,
      title: "保存本人 AI 对话选区",
      contexts: ["selection"],
      documentUrlPatterns: DOCUMENT_URL_PATTERNS,
    });
  });
});

chrome.contextMenus.onClicked.addListener(async (info) => {
  if (info.menuItemId !== MENU_ID) return;
  const selected = selectionFromClick(info);
  if (!selected) {
    const problem = (info.frameId ?? 0) !== 0 ? "请在顶层网页选取" :
        info.frameUrl && info.frameUrl !== info.pageUrl ? "选区所在框架与网页不符" :
        !info.pageUrl ? "未获得页面来源" : !info.selectionText ? "未获得选区" : "无法验证选区来源";
    await chrome.action?.setTitle({ title: "保存本人 AI 对话 · " + problem });
    return;
  }
  await chrome.action?.setTitle({ title: "保存本人 AI 对话" });

  const draftId = crypto.randomUUID();
  const error = textError(selected.text);
  const draft = error ? { error } : {
    source: selected.source,
    text: selected.text,
    session: await conversationSession(selected.source, selected.conversationId),
  };
  drafts.set(draftId, draft);
  const expiry = setTimeout(() => drafts.delete(draftId), 20_000);

  try {
    await chrome.windows.create({
      url: `${POPUP_URL}#${draftId}`,
      type: "popup",
      width: 454,
      height: 670,
    });
  } catch {
    clearTimeout(expiry);
    drafts.delete(draftId);
    await chrome.action?.setTitle({ title: "保存本人 AI 对话 · 无法打开确认窗口" });
  }
});

chrome.runtime.onMessage.addListener((message, sender, respond) => {
  if (message?.type !== "claim-archive-selection" || typeof message.draftId !== "string") return;
  const { draftId } = message;
  if (sender.id !== chrome.runtime.id || sender.url?.split("#", 1)[0] !== POPUP_URL) return;

  const draft = drafts.get(draftId) ?? null;
  drafts.delete(draftId);
  respond(draft);
});
