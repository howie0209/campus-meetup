/**
 * 校園揪一下 — Google Apps Script 後端 API
 *
 * GET  ?action=ping                         → 健康檢查（不需 token）
 * GET  ?action=listEvents&token=...         → 活動清單（含已報名人數）
 * GET  ?action=listJoins&token=...[&event_id=...] → 報名名單（加分題 B）
 * POST {action:"createEvent", token, ...}   → 建立活動
 * POST {action:"joinEvent",   token, ...}   → 報名活動
 *
 * 部署前：專案設定 → 指令碼屬性 → 新增 API_TOKEN
 * 第一次使用：在編輯器選 setupSheets 按「執行」
 */

const SHEET_EVENTS = 'Events';
const SHEET_JOINS = 'Joins';
const TZ = 'Asia/Taipei';

const EVENT_HEADERS = ['event_id', 'created_at', 'title', 'category', 'host',
  'start_time', 'place_name', 'lat', 'lng', 'capacity', 'note'];
const JOIN_HEADERS = ['join_id', 'event_id', 'nickname', 'joined_at'];

/* ========== 初始化工作表 ========== */
function setupSheets() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  ss.setSpreadsheetTimeZone(TZ);
  [[SHEET_EVENTS, EVENT_HEADERS], [SHEET_JOINS, JOIN_HEADERS]].forEach(function (pair) {
    const name = pair[0];
    const headers = pair[1];
    const sh = ss.getSheetByName(name) || ss.insertSheet(name);
    // 整欄設為「純文字」，避免日期、暱稱、座標被自動轉格式
    sh.getRange(1, 1, sh.getMaxRows(), headers.length).setNumberFormat('@');
    sh.getRange(1, 1, 1, headers.length).setValues([headers]).setFontWeight('bold');
    sh.setFrozenRows(1);
  });
  const defaultSheet = ss.getSheetByName('工作表1') || ss.getSheetByName('Sheet1');
  if (defaultSheet && ss.getSheets().length > 2) ss.deleteSheet(defaultSheet);
  Logger.log('setupSheets 完成，時區：' + ss.getSpreadsheetTimeZone());
}

/* ========== 入口 ========== */
function doGet(e) {
  try {
    const p = (e && e.parameter) || {};
    const action = p.action || '';
    if (action === 'ping') {
      return json_({ status: 'ok', message: 'pong', time: now_() });
    }
    checkToken_(p.token);
    switch (action) {
      case 'listEvents': return ok_(listEvents_());
      case 'listJoins':  return ok_(listJoins_(p.event_id));
      default: throw new Error('未知的 action：' + action);
    }
  } catch (err) {
    return json_({ status: 'error', message: err.message });
  }
}

function doPost(e) {
  try {
    const body = JSON.parse((e && e.postData && e.postData.contents) || '{}');
    checkToken_(body.token);
    switch (body.action) {
      case 'createEvent': return ok_(createEvent_(body));
      case 'joinEvent':   return ok_(joinEvent_(body));
      default: throw new Error('未知的 action：' + body.action);
    }
  } catch (err) {
    return json_({ status: 'error', message: err.message });
  }
}

/* ========== 功能 ========== */
function listEvents_() {
  const events = readRows_(SHEET_EVENTS);
  const joins = readRows_(SHEET_JOINS);
  const counts = {};
  joins.forEach(function (j) { counts[j.event_id] = (counts[j.event_id] || 0) + 1; });
  return events.map(function (ev) {
    ev.joined_count = counts[ev.event_id] || 0;
    return ev;
  });
}

function listJoins_(eventId) {
  const joins = readRows_(SHEET_JOINS);
  const rows = eventId ? joins.filter(function (j) { return j.event_id === eventId; }) : joins;
  // 只回傳暱稱相關欄位
  return rows.map(function (j) {
    return { event_id: j.event_id, nickname: j.nickname, joined_at: j.joined_at };
  });
}

function createEvent_(b) {
  const title = clean_(b.title, 40, '活動名稱');
  const category = clean_(b.category, 30, '類別');
  const host = clean_(b.host, 20, '主揪暱稱');
  const placeName = clean_(b.place_name, 40, '地點名稱');
  const note = String(b.note || '').trim().slice(0, 200);
  const startTime = String(b.start_time || '').trim();
  if (!/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/.test(startTime)) {
    throw new Error('活動時間格式錯誤（需為 YYYY-MM-DD HH:MM）');
  }
  const lat = Number(b.lat);
  const lng = Number(b.lng);
  if (!isFinite(lat) || !isFinite(lng) || Math.abs(lat) > 90 || Math.abs(lng) > 180 || (lat === 0 && lng === 0)) {
    throw new Error('請先在地圖上點選聚會地點');
  }
  const capacity = parseInt(b.capacity, 10);
  if (!(capacity >= 1 && capacity <= 100)) throw new Error('名額需介於 1～100 人');

  const lock = LockService.getScriptLock();
  lock.waitLock(10000);
  try {
    const eventId = Utilities.getUuid().slice(0, 8);
    appendTextRow_(SHEET_EVENTS, [eventId, now_(), title, category, host, startTime,
      placeName, lat.toFixed(6), lng.toFixed(6), String(capacity), note]);
    return { event_id: eventId };
  } finally {
    lock.releaseLock();
  }
}

function joinEvent_(b) {
  const eventId = clean_(b.event_id, 40, '活動編號');
  const nickname = clean_(b.nickname, 20, '暱稱');

  // 鎖定：避免兩人同時搶最後一個名額
  const lock = LockService.getScriptLock();
  lock.waitLock(10000);
  try {
    const ev = readRows_(SHEET_EVENTS).filter(function (r) { return r.event_id === eventId; })[0];
    if (!ev) throw new Error('找不到這個活動，可能已被刪除');

    const key = nickname.toLowerCase();
    if (String(ev.host).trim().toLowerCase() === key) throw new Error('你是主揪，不用報名自己的團喔');

    const joins = readRows_(SHEET_JOINS).filter(function (j) { return j.event_id === eventId; });
    const dup = joins.some(function (j) { return String(j.nickname).trim().toLowerCase() === key; });
    if (dup) throw new Error('暱稱「' + nickname + '」已經報名過這個活動了');

    const capacity = parseInt(ev.capacity, 10) || 0;
    if (joins.length >= capacity) throw new Error('名額已滿（' + joins.length + '/' + capacity + '）');

    appendTextRow_(SHEET_JOINS, [Utilities.getUuid().slice(0, 8), eventId, nickname, now_()]);
    return { joined_count: joins.length + 1, capacity: capacity };
  } finally {
    lock.releaseLock();
  }
}

/* ========== 工具函式 ========== */
function checkToken_(token) {
  const expected = PropertiesService.getScriptProperties().getProperty('API_TOKEN');
  if (!expected) throw new Error('伺服器尚未設定 API_TOKEN');
  if (!token || token !== expected) throw new Error('UNAUTHORIZED：token 錯誤');
}

function readRows_(sheetName) {
  const sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(sheetName);
  if (!sh) throw new Error('找不到工作表 ' + sheetName + '，請先執行 setupSheets');
  const values = sh.getDataRange().getDisplayValues();
  if (values.length < 2) return [];
  const headers = values[0];
  return values.slice(1)
    .filter(function (row) { return row[0] !== ''; })
    .map(function (row) {
      const obj = {};
      headers.forEach(function (h, i) { obj[h] = row[i]; });
      return obj;
    });
}

function appendTextRow_(sheetName, row) {
  const sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(sheetName);
  if (!sh) throw new Error('找不到工作表 ' + sheetName + '，請先執行 setupSheets');
  const r = sh.getLastRow() + 1;
  const range = sh.getRange(r, 1, 1, row.length);
  range.setNumberFormat('@');
  range.setValues([row.map(String)]);
}

function clean_(value, maxLen, label) {
  const s = String(value == null ? '' : value).trim();
  if (!s) throw new Error('請填寫' + label);
  if (s.length > maxLen) throw new Error(label + '最多 ' + maxLen + ' 個字');
  return s;
}

function now_() {
  return Utilities.formatDate(new Date(), TZ, 'yyyy-MM-dd HH:mm:ss');
}

function ok_(data) {
  return json_({ status: 'ok', data: data });
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}
