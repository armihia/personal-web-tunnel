"use strict";
let session = "", state = null, editing = null, updating = null, publicRefresh = 0;
let refreshQueued = false, pollTimer = null, saving = false, connecting = false, backendExited = false;
const byId = id => document.getElementById(id);
const dialog = byId("editor");
const rowViews = new Map(), pendingRows = new Set();
const desktop = window.__TUNNEL_DESKTOP__ === true;

async function request(path, method = "GET", body, retrySession = true) {
  const controller = new AbortController(), timeout = setTimeout(() => controller.abort(), 10000);
  try {
    const response = await fetch(path, { method, signal: controller.signal, headers: { "Content-Type": "application/json", "X-Manager-Token": session }, body: body === undefined ? undefined : JSON.stringify(body) });
    const result = await response.json();
    if (response.status === 403 && method !== "GET" && retrySession) {
      session = (await request("/api/session")).token;
      return await request(path, method, body, false);
    }
    if (!response.ok) { const error = new Error(result.error || "操作失败，请重试。"); error.status = response.status; throw error; }
    return result;
  } catch (error) {
    if (error.name === "AbortError") throw new Error("本机管理服务响应超时，请稍后重试。");
    throw error;
  } finally { clearTimeout(timeout); }
}
function notice(message) { byId("notice").textContent = message; byId("notice").hidden = !message; }
function element(tag, text, className) { const node = document.createElement(tag); if (text !== undefined) node.textContent = text; if (className) node.className = className; return node; }
function text(node, value) { if (node.textContent !== String(value)) node.textContent = value; }
function publicUrl(path) { let prefix = "/" + path.trim().replace(/^\/+|\/+$/g, ""); return "https://" + (state?.domain || "demo.example.com") + (prefix === "/" ? "/" : prefix + "/"); }
function domainSuffix() { return (state?.domain_suffix || (state?.domain || "demo.example.com").replace(/^[^.]+\./, "")).toLowerCase(); }
function fullHostname() { const label = byId("hostname").value.trim().toLowerCase(); return label ? label + "." + domainSuffix() : ""; }
function updatePreview() { const host = fullHostname(); text(byId("url-preview"), host ? "https://" + host + "/" : publicUrl(byId("path").value)); }
function updateHostname() { const active = !!byId("hostname").value.trim(); byId("path").disabled = active; if (active) byId("path").value = ""; updatePreview(); }

function edit(item = null) {
  if (!state || saving) return;
  editing = item?.id || null;
  byId("editor-title").textContent = item ? "编辑映射" : "添加映射";
  byId("name").value = item?.name || "";
  byId("port").value = item?.port || "";
  byId("scheme").value = item?.scheme || "http";
  byId("ca-file").value = item?.tls_ca_file || "";
  byId("ca-file-label").hidden = byId("scheme").value !== "https";
  byId("path").value = item?.hostname ? "" : (item?.path || "");
  const suffix = "." + domainSuffix();
  byId("hostname-suffix").textContent = suffix;
  byId("hostname").value = item?.hostname?.endsWith(suffix) ? item.hostname.slice(0, -suffix.length) : "";
  byId("hostname").disabled = !state.subdomain_supported;
  byId("hostname").placeholder = state.subdomain_supported ? "例如 xxx" : "请先退出后台服务并重新启动管理器";
  byId("strip").checked = item?.strip_prefix ?? true;
  byId("enabled").checked = item?.enabled ?? true;
  byId("form-error").hidden = true;
  updateHostname(); dialog.showModal(); byId("name").focus();
}
async function rowAction(item, action) {
  if (pendingRows.has(item.id)) return;
  pendingRows.add(item.id); updateRowButtons(item.id);
  try { await action(); await refresh(true); }
  catch (error) { notice(error.message); }
  finally { pendingRows.delete(item.id); updateRowButtons(item.id); }
}
async function remove(item) {
  if (!window.confirm("删除「" + item.name + "」的 " + (item.hostname || item.path) + " 映射？本地网站会继续运行。")) return;
  await rowAction(item, () => request("/api/mappings/" + item.id, "DELETE"));
}
async function toggle(item) {
  await rowAction(item, () => request("/api/mappings/" + item.id, "PUT", { ...item, enabled: !item.enabled }));
}
function updateRowButtons(id) {
  const view = rowViews.get(id);
  if (!view) return;
  const pending = pendingRows.has(id);
  for (const button of view.buttons) button.disabled = pending;
  view.row.classList.toggle("is-busy", pending);
}
function createRow(item) {
  const view = { row: element("tr"), item };
  const name = element("td");
  view.name = element("span", "", "site-name"); view.detail = element("span", "", "site-detail");
  name.append(view.name, view.detail);
  const port = element("td"); view.port = element("span", "", "port"); port.append(view.port);
  const address = element("td"); view.link = element("a"); view.link.target = "_blank"; view.link.rel = "noopener noreferrer"; address.append(view.link);
  const status = element("td"); view.badge = element("span"); status.append(view.badge);
  const actions = element("td"), buttons = element("div", undefined, "actions");
  view.buttons = [
    element("button", "编辑"),
    element("button"),
    element("button", "删除", "danger")
  ];
  view.buttons[0].onclick = () => edit(view.item);
  view.buttons[1].onclick = () => toggle(view.item);
  view.buttons[2].onclick = () => remove(view.item);
  for (const button of view.buttons) { button.type = "button"; buttons.append(button); }
  actions.append(buttons); view.row.append(name, port, address, status, actions);
  return view;
}
function renderRows() {
  const rows = byId("rows"), active = new Set();
  let next = rows.firstElementChild;
  for (const item of state.mappings) {
    active.add(item.id);
    let view = rowViews.get(item.id);
    if (!view) { view = createRow(item); rowViews.set(item.id, view); }
    view.item = item;
    text(view.name, item.name);
    text(view.detail, item.hostname ? (state.automatic_subdomains_supported ? "独立域名：一次配置后自动生效" : "独立域名：请重启管理器以启用自动配置") : item.strip_prefix ? "转发时去掉前缀" : "转发时保留前缀");
    text(view.port, item.port);
    text(view.link, item.url.replace("https://", ""));
    const target = new URL(item.url);
    if (publicRefresh) target.searchParams.set("_tunnel_refresh", String(publicRefresh));
    if (view.link.href !== target.href) view.link.href = target.href;
    const published = item.published ?? (state.connected && item.enabled && item.local_up);
    const label = !item.enabled ? (item.disabled_reason?.includes("占用") || item.disabled_reason === "地址已由其他电脑使用" ? "冲突已停用" : item.disabled_reason ? "待核对" : "已停用") : !item.local_up ? "本地未监听" : item.coordination_error ? "待核对" : published ? (item.hostname ? "隧道已连接" : "已发布") : state.shared_test?.enabled && !item.hostname && item.path.toLowerCase() === "/test" ? "入口未注册" : state.distributed ? "正在申请" : "本地可用";
    text(view.badge, label);
    const badgeClass = "badge " + (!item.enabled ? "gray" : published ? "green" : "amber");
    if (view.badge.className !== badgeClass) view.badge.className = badgeClass;
    text(view.buttons[1], item.enabled ? "停用" : "启用");
    updateRowButtons(item.id);
    // 保留原有行，避免轮询时重建列表、丢失焦点。
    if (view.row !== next) rows.insertBefore(view.row, next);
    next = view.row.nextElementSibling;
  }
  for (const [id, view] of rowViews) if (!active.has(id)) { view.row.remove(); rowViews.delete(id); }
}
function render() {
  text(byId("domain"), state.domain); text(byId("server"), state.server || "—"); text(byId("count"), state.mappings.length);
  byId("connection-dot").className = "dot" + (state.connected ? " online" : !state.desired ? " offline" : "");
  text(byId("connection-title"), state.local_only ? "本地预览" : state.connected ? "隧道已连接" : state.desired ? "正在连接" : "隧道已停止");
  text(byId("connection-description"), state.local_only ? "可管理映射，公网隧道尚未启动" : state.distributed && state.desired ? "协作模式已自动启用，正在逐条维护映射" : state.connected ? "新增映射后直接生效" : state.desired ? "正在建立服务器连接，失败会自动重试" : "映射已保存，可随时重新连接");
  text(byId("connect"), connecting ? "正在处理…" : state.desired ? "停止隧道" : "连接隧道");
  byId("connect").disabled = connecting || state.local_only;
  byId("add").disabled = false;
  notice(state.error || "");
  byId("shared-test-status").hidden = !state.shared_test?.enabled;
  text(byId("shared-test-status"), state.shared_test?.message || "");
  renderRows();
  byId("empty").hidden = state.mappings.length !== 0;
  text(byId("updated"), "更新于 " + new Date().toLocaleTimeString("zh-CN", { hour12: false }));
}
function refresh(force = false) {
  if (updating) { if (force) refreshQueued = true; return updating; }
  updating = (async () => {
    do {
      refreshQueued = false;
      try { state = await request("/api/status"); render(); }
      catch (error) { notice("管理服务暂不可用。若已退出，可再次双击启动管理器。"); }
    } while (refreshQueued);
  })().finally(() => { updating = null; });
  return updating;
}
function schedulePoll() {
  clearTimeout(pollTimer);
  if (document.hidden || backendExited) return;
  pollTimer = setTimeout(async () => { await refresh(); schedulePoll(); }, 3000);
}
function resume() { if (!backendExited && !document.hidden) refresh().finally(schedulePoll); }
document.addEventListener("visibilitychange", () => { clearTimeout(pollTimer); resume(); });
window.addEventListener("tunnel:resume", resume);
byId("refresh").onclick = async () => {
  const button = byId("refresh"); button.disabled = true; button.textContent = "正在刷新…";
  byId("refresh-result").hidden = true;
  try {
    session = (await request("/api/session")).token;
    await request("/api/refresh", "POST", {});
    publicRefresh = Date.now();
    await refresh(true);
    byId("refresh-result").textContent = "映射已刷新。请点击公网地址重新打开；若仍显示旧内容，请在网站页面按 Ctrl+F5。";
    byId("refresh-result").hidden = false;
  } catch (error) { notice(error.status === 404 ? "刷新功能已更新，请先退出后台服务，再重新双击启动管理器。" : error.message); }
  finally { button.disabled = false; button.textContent = "刷新映射"; }
};
byId("add").disabled = true;
byId("connect").disabled = true;
byId("add").onclick = () => edit(); byId("empty-add").onclick = () => edit();
const closeEditor = () => { if (!saving) dialog.close(); };
byId("cancel").onclick = closeEditor; byId("cancel-x").onclick = closeEditor;
dialog.addEventListener("cancel", event => { if (saving) event.preventDefault(); });
byId("path").oninput = updatePreview; byId("hostname").oninput = updateHostname;
byId("scheme").onchange = () => { byId("ca-file-label").hidden = byId("scheme").value !== "https"; };
byId("mapping-form").onsubmit = async event => {
  event.preventDefault(); if (saving) return;
  saving = true; byId("save").disabled = true; byId("save").textContent = "正在保存…";
  byId("cancel").disabled = true; byId("cancel-x").disabled = true;
  try {
    const hostname = fullHostname();
    await request(editing ? "/api/mappings/" + editing : "/api/mappings", editing ? "PUT" : "POST", { name: byId("name").value, port: Number(byId("port").value), scheme: byId("scheme").value, tls_ca_file: byId("scheme").value === "https" ? byId("ca-file").value.trim() : "", path: hostname ? "/" : byId("path").value, hostname, strip_prefix: byId("strip").checked, enabled: byId("enabled").checked });
    dialog.close(); await refresh(true);
  } catch (error) { byId("form-error").textContent = error.message; byId("form-error").hidden = false; }
  finally { saving = false; byId("save").disabled = false; byId("save").textContent = "保存映射"; byId("cancel").disabled = false; byId("cancel-x").disabled = false; }
};
byId("connect").onclick = async () => {
  if (!state || connecting) return;
  connecting = true; byId("connect").disabled = true; byId("connect").textContent = "正在处理…";
  try { await request(state.desired ? "/api/tunnel/stop" : "/api/tunnel/start", "POST", {}); await refresh(true); }
  catch (error) { notice(error.message); }
  finally { connecting = false; if (state) { byId("connect").disabled = state.local_only; byId("connect").textContent = state.desired ? "停止隧道" : "连接隧道"; } }
};
if (desktop) {
  document.documentElement.classList.add("desktop");
  byId("exit").textContent = "在浏览器打开";
  byId("exit").onclick = () => window.dispatchEvent(new Event("tunnel:open-browser"));
} else {
  byId("exit").onclick = async () => {
    if (!window.confirm("退出后台服务并停止穿透？映射列表会保留。")) return;
    try { await request("/api/shutdown", "POST", {}); backendExited = true; clearTimeout(pollTimer); byId("connection-title").textContent = "后台服务已退出"; notice("再次双击启动管理器即可恢复保存的映射。"); }
    catch (error) { notice(error.message); }
  };
}
(async () => {
  try { session = (await request("/api/session")).token; }
  catch (error) { notice(error.message); }
  await refresh(); schedulePoll();
})();
