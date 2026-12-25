import { HOST, localDateTime, saveRequest, saveResult, SOURCES } from "./core.js";

const form = document.getElementById("save-form");
const fields = document.getElementById("fields");
const source = document.getElementById("source");
const role = document.getElementById("role");
const text = document.getElementById("text");
const originalTime = document.getElementById("original-time");
const confirmed = document.getElementById("confirmed");
const submit = document.getElementById("save");
const status = document.getElementById("status");

let selection = null;
const check = document.getElementById("check");
check.addEventListener("click", async () => {
  const site = selection?.source ?? source.value;
  if (!Object.hasOwn(SOURCES, site)) return showStatus("请先选择来源。", "error");
  check.disabled = true;
  try {
    const result = await chrome.runtime.sendNativeMessage(HOST, { version: 1, source: site, test: true });
    if (result?.verified !== site) throw new Error();
    showStatus(SOURCES[site] + " 测试通过。已在临时库验证写入、去重及检索，未保存选区。", "success");
  } catch {
    showStatus("测试失败，请核对本机归档连接和磁盘状态。", "error");
  } finally {
    check.disabled = false;
  }
});

function showStatus(message, kind = "") {
  status.textContent = message;
  status.dataset.kind = kind;
}

for (const [value, label] of Object.entries(SOURCES)) {
  source.add(new Option(label, value));
}
originalTime.value = localDateTime();

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (fields.disabled) return;

  let request;
  try {
    request = saveRequest({
      source: selection?.source ?? source.value,
      role: role.value,
      text: selection?.text ?? text.value,
      confirmed: confirmed.checked,
      originalTime: originalTime.value,
      session: selection?.session,
    });
  } catch (error) {
    showStatus(error.message, "error");
    return;
  }

  fields.disabled = true;
  submit.textContent = "正在保存…";
  showStatus("");

  let result;
  try {
    result = saveResult(await chrome.runtime.sendNativeMessage(HOST, request));
  } catch {
    result = { saved: false, message: "无法连接本机归档。请检查 Chrome 保存入口的安装状态后重试。" };
  }

  submit.textContent = "保存到本机";
  showStatus(result.message, result.saved ? "success" : "error");
  if (result.saved && selection) {
    selection = null;
    text.value = "";
    confirmed.checked = false;
    submit.textContent = "已完成";
    return;
  }
  fields.disabled = false;
  if (result.saved) {
    text.value = "";
    role.value = "";
    confirmed.checked = false;
  }
});

async function loadSelection() {
  const draftId = location.hash.slice(1);
  if (!draftId) {
    fields.disabled = false;
    return;
  }

  let draft;
  try {
    draft = await chrome.runtime.sendMessage({ type: "claim-archive-selection", draftId });
  } catch {
    // The worker may have restarted before the popup could claim the selection.
  }
  history.replaceState(null, "", location.pathname);

  if (!draft || draft.error) {
    showStatus(draft?.error ?? "选区已失效，请回到对话页面重新选取。", "error");
    return;
  }

  selection = draft;
  source.value = selection.source;
  source.disabled = true;
  text.value = selection.text;
  text.readOnly = true;
  document.getElementById("text-label").textContent = "选中的正文";
  fields.disabled = false;
}

void loadSelection();
