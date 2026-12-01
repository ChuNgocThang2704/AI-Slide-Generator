import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import {
  AlertTriangle, ArrowLeft, ArrowUpDown, Check, Mic, Clock3, Cloud, CloudOff, Download, FileUp, Files, FolderOpen, Languages, Loader2, Plus, RefreshCw,
  Presentation, RotateCw,
  Search, Sparkles, Trash2, Wand2, X,
} from 'lucide-react';
import { useUIStore } from '../../store';
import { confirmDialog } from '../../services/dialogService';
import { lectureScriptService } from '../../services/lectureScriptService';
import { useI18n } from '../../i18n/I18nContext';
import {
  applyTranslations, byFileName, countWords, estimatedMinutes, firstShownNumber, normalizeRow, renumberRows, rowsToTranslate,
  rowsWithScript, safeFileName, SCRIPT_SET_SORT_OPTIONS, sheetNameFromFile, sortScriptSets, suggestedSetName, summarizeScriptSets, totalWords, translationStatus,
} from '../../utils/lectureScript';
import './ScriptPage.css';
import SelectMenu from '../../components/common/SelectMenu';

const MAX_FILE_BYTES = 50 * 1024 * 1024;
const MAX_FILES = 20;
const PARALLEL_FILES = 2;       // files written at the same time; the rest wait their turn
const SAVE_DELAY_MS = 1200;
const SYNC_DELAY_MS = 2500;      // how long after the last keystroke the translation of an edited row is brought up to date
const PROMPT_HINTS = [
  'Báo cáo trước hội đồng',
  'Giới thiệu sản phẩm cho khách hàng',
  'Giảng bài cho sinh viên',
  'Mỗi slide ngắn hơn (khoảng 60 từ)',
];

// What a row is, whatever the user renames it to: the opening, the closing, one slide, or a scene they added.
const kindOf = (row) => {
  if (row.kind) return row.kind;
  if (Number.isInteger(row.slide) && row.scene !== 'Lời mở đầu') return 'slide';
  if (row.scene === 'Lời mở đầu') return 'intro';
  if (row.scene === 'Lời kết') return 'outro';
  return 'extra';
};
const withKinds = (rows) => (rows || []).map((row) => ({ ...normalizeRow(row), kind: kindOf(row) }));
// The script is in the language of the deck; the subtitles are in the other one.
const subtitleLanguage = (item) => (item?.language === 'en' ? 'vi' : 'en');
const languageName = (code) => (code === 'vi' ? 'tiếng Việt' : 'tiếng Anh');
// The kind of deck the AI recognised, which decides the speaker's voice. Scripts saved before it existed are lectures.
const modeOf = (item) => (item?.mode === 'presentation' ? 'presentation' : 'lecture');
const MODE_OPTIONS = [
  { value: 'presentation', label: 'Bài thuyết trình' },
  { value: 'lecture', label: 'Bài giảng' },
];
const keyOf = (row) => (row.kind === 'slide' ? `slide-${row.slide}` : row.kind);
const newId = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;

// The page has three screens, each with its own address: the list of saved sets (the home of
// this section), a new set being set up, and one set opened by its id.
const SCRIPT_HOME = '/script';
const screenOf = (pathname) => {
  const rest = pathname.replace(/^\/script\/?/, '').split('/')[0];
  if (!rest) return { view: 'list', setId: null };
  if (rest === 'new') return { view: 'new', setId: null };
  return { view: 'set', setId: decodeURIComponent(rest) };
};
const savedItems = (items) => items.map(({ id, fileName, sheet, title, language, mode, rows, slides, missing }) => ({
  id, fileName, sheet, title, language: language === 'en' ? 'en' : 'vi', mode: modeOf({ mode }), rows, slides, missing: missing || [],
}));
function ScriptCell({ value, onChange, label, className = 'sp-script', placeholder = '' }) {
  const ref = useRef(null);
  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    node.style.height = 'auto';
    node.style.height = `${node.scrollHeight + 2}px`;
  }, [value]);
  return <textarea ref={ref} className={className} value={value} aria-label={label} placeholder={placeholder} onChange={(event) => onChange(event.target.value)} />;
}

export default function ScriptPage() {
  const { addToast } = useUIStore();
  const { tr, locale } = useI18n();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const { view, setId: routeSetId } = screenOf(pathname);
  const [picked, setPicked] = useState([]);                 // files chosen, not yet started
  const [prompt, setPrompt] = useState('');
  const [dragging, setDragging] = useState(false);
  const [firstVideo, setFirstVideo] = useState(false);       // the first file opens the set: its opening introduces the speaker and the whole topic
  const [items, setItems] = useState([]);
  const [activeId, setActiveId] = useState(null);
  const [revisePrompt, setRevisePrompt] = useState('');
  const [exporting, setExporting] = useState(false);
  // Saved sets: the list, and the one open in the workspace.
  const [sets, setSets] = useState([]);
  const [setsLoading, setSetsLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [setSort, setSetSort] = useState('updatedAt:desc');
  const [deletingSetId, setDeletingSetId] = useState(null);
  const [opening, setOpening] = useState(false);
  const [setName, setSetName] = useState('');
  const [savedText, setSavedText] = useState('');           // what the server holds, as sent
  const [saving, setSaving] = useState(false);
  const [saveFailed, setSaveFailed] = useState(false);
  const setIdRef = useRef(null);
  const savingRef = useRef(false);
  const sessionRef = useRef(0);         // bumped by "start over": answers of an older run are dropped
  const itemsRef = useRef([]);          // the latest items, for work that outlives a render
  const triedRef = useRef(new Set());   // row texts already sent for translation by themselves: a failure is not retried in a loop
  const filesRef = useRef(new Map());   // id -> File, kept in memory so a failed file can be retried
  const keptDecksRef = useRef(new Set()); // ids of scripts whose .pptx is stored with the saved set
  const savingDecksRef = useRef(new Set());
  const firstRef = useRef(new Set());   // ids of the file that opens the set
  const pptxPickerRef = useRef(null);   // asks for the deck when this script's file is no longer in memory
  const queueRef = useRef([]);          // ids waiting for a free slot
  const runningRef = useRef(0);
  const promptRef = useRef(prompt);
  const inputRef = useRef(null);
  const addInputRef = useRef(null);

  useEffect(() => { promptRef.current = prompt; }, [prompt]);
  useEffect(() => { itemsRef.current = items; }, [items]);
  useEffect(() => () => { sessionRef.current += 1; }, []);

  const started = items.length > 0 || opening;
  const active = items.find((item) => item.id === activeId) || items[0] || null;
  const done = useMemo(() => items.filter((item) => item.status === 'done'), [items]);
  const working = items.some((item) => item.status === 'queued' || item.status === 'writing' || item.revising || item.translating);
  const rows = useMemo(() => (active?.status === 'done' ? active.rows : []), [active]);
  const words = useMemo(() => totalWords(rows), [rows]);
  const minutes = useMemo(() => estimatedMinutes(rows), [rows]);
  const firstNumber = useMemo(() => firstShownNumber(rows), [rows]);
  const emptyRows = done.reduce((sum, item) => sum + item.rows.filter((row) => !String(row.script || '').trim()).length, 0);

  // What is kept on the server: the finished scripts only (a file still being read cannot be resumed).
  const payload = useMemo(() => (done.length
    ? { name: setName.trim() || suggestedSetName(done), prompt, items: savedItems(done) }
    : null), [done, setName, prompt]);
  const payloadText = useMemo(() => (payload ? JSON.stringify(payload) : ''), [payload]);
  const unsaved = Boolean(payloadText) && payloadText !== savedText;

  const refreshSets = useCallback(async () => {
    try {
      setSets(await lectureScriptService.listSets());
    } catch {
      // the list is not worth an error toast on its own; opening or saving will report a real problem
    } finally {
      setSetsLoading(false);
    }
  }, []);

  const saveNow = useCallback(async (body, text) => {
    if (savingRef.current) return false;
    const session = sessionRef.current;
    savingRef.current = true;
    setSaving(true);
    try {
      const row = await lectureScriptService.saveSet(setIdRef.current, body);
      if (sessionRef.current !== session) return true;
      if (setIdRef.current !== row.id) {
        setIdRef.current = row.id;
        navigate(`${SCRIPT_HOME}/${encodeURIComponent(row.id)}`, { replace: true });
      }
      setSavedText(text);
      setSaveFailed(false);
      return true;
    } catch {
      if (sessionRef.current === session) setSaveFailed(true);
      return false;
    } finally {
      savingRef.current = false;
      if (sessionRef.current === session) setSaving(false);
    }
  }, [navigate]);

  // Changes are saved by themselves a moment after the last one.
  useEffect(() => {
    if (!unsaved || saving) return undefined;
    const timer = setTimeout(() => { saveNow(payload, payloadText); }, SAVE_DELAY_MS);
    return () => clearTimeout(timer);
  }, [unsaved, saving, payload, payloadText, saveNow]);

  const openSet = useCallback(async (id) => {
    // (The caller shows the "opening" state: on mount it is already on.)
    const session = sessionRef.current;
    try {
      const set = await lectureScriptService.getSet(id);
      if (sessionRef.current !== session) return;
      const opened = (set.items || []).filter((item) => item?.rows?.length).map((item) => ({
        ...item, status: 'done', progress: 100, error: '', canRetry: false, revising: false, translating: false, syncing: false,
        language: item.language === 'en' ? 'en' : 'vi', mode: modeOf(item), rows: withKinds(item.rows),
      }));
      setIdRef.current = set.id;
      keptDecksRef.current = new Set(Array.isArray(set.decks) ? set.decks : []);
      setSetName(set.name || '');
      setPrompt(set.prompt || '');
      setItems(opened);
      setActiveId(opened[0]?.id || null);
      // What was just loaded is what the server holds: opening a set must not save it again.
      setSavedText(JSON.stringify({ name: set.name || suggestedSetName(opened), prompt: set.prompt || '', items: savedItems(opened) }));
      setSaveFailed(false);
    } catch (error) {
      if (sessionRef.current !== session) return;
      addToast(error.message || 'Không mở được bộ kịch bản', 'error');
      navigate(SCRIPT_HOME, { replace: true });
    } finally {
      if (sessionRef.current === session) setOpening(false);
    }
  }, [addToast, navigate]);

  const patchItem = useCallback((id, patch) => {
    setItems((current) => current.map((item) => (item.id === id ? { ...item, ...(typeof patch === 'function' ? patch(item) : patch) } : item)));
  }, []);

  const accept = (list) => {
    const good = [];
    for (const candidate of Array.from(list || [])) {
      if (!/\.(pptx|pdf)$/i.test(candidate.name)) addToast(`${candidate.name}: chỉ hỗ trợ file .pptx hoặc .pdf`, 'error');
      else if (candidate.size > MAX_FILE_BYTES) addToast(`${candidate.name}: dung lượng tối đa là 50 MB`, 'error');
      else good.push(candidate);
    }
    return good;
  };

  const choose = (list) => {
    const good = accept(list);
    if (!good.length) return;
    setPicked((current) => {
      const names = new Set(current.map((file) => file.name));
      const merged = [...current, ...good.filter((file) => !names.has(file.name))].sort((a, b) => byFileName(a.name, b.name));
      if (merged.length > MAX_FILES) addToast(`Mỗi lần tối đa ${MAX_FILES} file`, 'warning');
      return merged.slice(0, MAX_FILES);
    });
  };

  // Only refs and the stable patchItem are used, so a run started by an older render stays correct.
  function pump() {
    while (runningRef.current < PARALLEL_FILES && queueRef.current.length) {
      const id = queueRef.current.shift();
      const file = filesRef.current.get(id);
      if (!file) continue;
      const session = sessionRef.current;
      runningRef.current += 1;
      patchItem(id, { status: 'writing', progress: 3, error: '' });
      (async () => {
        try {
          const { task_id: taskId } = await lectureScriptService.start(file, promptRef.current, firstRef.current.has(id));
          const result = await lectureScriptService.waitFor(
            taskId,
            (value) => { if (sessionRef.current === session) patchItem(id, { progress: value }); },
            () => sessionRef.current !== session,
          );
          if (sessionRef.current !== session) return;
          const written = withKinds(result.script.rows);
          const sheet = sheetNameFromFile(file.name);
          const language = result.script.language === 'en' ? 'en' : 'vi';
          const mode = modeOf(result.script);
          const title = result.script.title || sheet;
          patchItem(id, {
            status: 'done', progress: 100, slides: result.slides || [],
            title,
            language,
            mode,
            rows: written,
            missing: result.script.missing || [],
          });
          // The translation into the other language follows right behind the script.
          translateRows(id, { fresh: { rows: written, sheet, language, mode, title } });
        } catch (error) {
          if (sessionRef.current === session && error.message !== 'cancelled') {
            patchItem(id, { status: 'error', error: error.message || 'Không tạo được kịch bản' });
          }
        } finally {
          if (sessionRef.current === session) {
            runningRef.current -= 1;
            pump();
          }
        }
      })();
    }
  }

  const enqueue = (files, opensSet = false) => {
    const fresh = files.map((file, index) => {
      const id = newId();
      filesRef.current.set(id, file);
      if (opensSet && index === 0) firstRef.current.add(id);
      return { id, fileName: file.name, sheet: sheetNameFromFile(file.name), status: 'queued', progress: 0, error: '', title: '', rows: [], slides: [], canRetry: true };
    });
    if (!fresh.length) return;
    setItems((current) => [...current, ...fresh].slice(0, MAX_FILES));
    setActiveId((current) => current || fresh[0].id);
    queueRef.current.push(...fresh.map((item) => item.id));
    pump();
  };

  const startAll = () => {
    if (!picked.length) return;
    enqueue(picked, firstVideo);
    setPicked([]);
  };

  const addMore = (list) => {
    const have = new Set(items.map((item) => item.fileName));
    const good = accept(list).filter((file) => !have.has(file.name)).sort((a, b) => byFileName(a.name, b.name));
    const room = MAX_FILES - items.length;
    if (good.length > room) addToast(`Mỗi lần tối đa ${MAX_FILES} file`, 'warning');
    enqueue(good.slice(0, Math.max(0, room)));
  };

  const retry = (id) => {
    if (!filesRef.current.get(id)) return;
    patchItem(id, { status: 'queued', progress: 0, error: '' });
    queueRef.current.push(id);
    pump();
  };

  const removeItem = (id) => {
    queueRef.current = queueRef.current.filter((queued) => queued !== id);
    filesRef.current.delete(id);
    const next = items.filter((item) => item.id !== id);
    setItems(next);
    if (id === active?.id) setActiveId(next[0]?.id || null);
  };

  // Drops the work in progress (the finished scripts are already saved) so another screen starts clean.
  const resetWork = () => {
    sessionRef.current += 1;
    queueRef.current = [];
    runningRef.current = 0;
    savingRef.current = false;
    filesRef.current.clear();
    firstRef.current.clear();
    triedRef.current.clear();
    keptDecksRef.current = new Set();
    savingDecksRef.current = new Set();
    setIdRef.current = null;
    setSetName('');
    setSavedText('');
    setSaving(false);
    setSaveFailed(false);
    setItems([]);
    setActiveId(null);
    setPicked([]);
    setPrompt('');
    setRevisePrompt('');
  };


  const backToList = async () => {
    if (working && !(await confirmDialog({
      title: 'Về danh sách',
      message: 'Còn file đang viết dở. Về danh sách bây giờ thì các file đó bị bỏ; các file đã xong vẫn được lưu.',
      confirmLabel: 'Về danh sách',
    }))) return;
    if (unsaved) await saveNow(payload, payloadText);
    navigate(SCRIPT_HOME);
  };

  // Each screen follows the address: the list is always fresh, a set's address opens that set,
  // and leaving a set (also with the browser's back button) clears it.
  const screenRef = useRef('');
  useEffect(() => {
    const key = `${view}:${routeSetId || ''}`;
    if (screenRef.current === key) return undefined;
    const timer = setTimeout(() => {
      const previous = screenRef.current;
      screenRef.current = key;
      if (view === 'list') {
        if (previous) resetWork();
        setSetsLoading(true);
        refreshSets();
      } else if (view === 'new') {
        if (setIdRef.current || itemsRef.current.length) resetWork();
      } else if (routeSetId !== setIdRef.current) {
        resetWork();
        setOpening(true);
        openSet(routeSetId);
      }
    }, 0);
    return () => clearTimeout(timer);
  }, [view, routeSetId, openSet, refreshSets]);

  const deleteSet = async (set) => {
    if (!(await confirmDialog({
      title: 'Xoá bộ kịch bản',
      message: `Xoá “${set.name}” (${set.itemCount} kịch bản)? Không khôi phục lại được.`,
      confirmLabel: 'Xoá',
      danger: true,
    }))) return;
    setDeletingSetId(set.id);
    try {
      await lectureScriptService.deleteSet(set.id);
      setSets((current) => current.filter((item) => item.id !== set.id));
      addToast('Đã xoá bộ kịch bản', 'success');
    } catch (error) {
      addToast(error.message || 'Không xoá được', 'error');
    } finally {
      setDeletingSetId(null);
    }
  };

  const setSummary = useMemo(() => summarizeScriptSets(sets), [sets]);
  const shownSets = useMemo(() => {
    const query = search.trim().toLocaleLowerCase(locale);
    const matches = query
      ? sets.filter((set) => String(set.name || '').toLocaleLowerCase(locale).includes(query))
      : sets;
    return sortScriptSets(matches, setSort, locale);
  }, [locale, search, setSort, sets]);

  // Rewrites the script in view; `mode` is given when the user corrects the kind of deck the AI recognised.
  const rewriteActive = async (request, mode = modeOf(active)) => {
    const target = active;
    if (!target || target.status !== 'done' || target.revising || !request) return;
    const session = sessionRef.current;
    patchItem(target.id, { revising: true, progress: 3 });
    // The server recognises the opening and closing by their standard names, whatever they are called here.
    const sent = target.rows.filter((row) => row.kind !== 'extra').map((row) => ({
      scene: row.kind === 'intro' ? 'Lời mở đầu' : row.kind === 'outro' ? 'Lời kết' : `Slide ${row.slide}`,
      slide: row.kind === 'slide' ? row.slide : null,
      script: row.script,
      note: row.note || '',
    }));
    try {
      const { task_id: taskId } = await lectureScriptService.revise({ slides: target.slides, rows: sent, prompt: request, filename: target.fileName, mode });
      const result = await lectureScriptService.waitFor(
        taskId,
        (value) => { if (sessionRef.current === session) patchItem(target.id, { progress: value }); },
        () => sessionRef.current !== session,
      );
      if (sessionRef.current !== session) return;
      // Labels, notes and the scenes the user added stay; only the spoken text is replaced.
      const rewritten = new Map(withKinds(result.script.rows).map((row) => [keyOf(row), row.script]));
      patchItem(target.id, (item) => ({
        revising: false,
        mode,
        rows: item.rows.map((row) => (row.kind !== 'extra' && rewritten.get(keyOf(row)) ? { ...row, script: rewritten.get(keyOf(row)) } : row)),
      }));
      addToast(`Đã viết lại “${target.sheet}” theo yêu cầu`, 'success');
      return true;
    } catch (error) {
      if (sessionRef.current !== session) return false;
      patchItem(target.id, { revising: false });
      if (error.message !== 'cancelled') addToast(error.message || 'Không viết lại được', 'error');
    }
    return false;
  };

  const reviseActive = async () => {
    if (await rewriteActive(revisePrompt.trim())) setRevisePrompt('');
  };

  // The AI took the deck for the wrong kind: the whole script is written again in the other voice.
  const changeMode = async (mode) => {
    if (!active || mode === modeOf(active)) return;
    const kind = mode === 'lecture' ? 'bài giảng' : 'bài thuyết trình';
    if (!(await confirmDialog({
      title: tr('Đổi loại bài'),
      message: tr('Lời thoại của “{{name}}” sẽ được viết lại theo giọng của loại bài mới, kể cả những chỗ bạn đã sửa tay.', { name: active.sheet }),
      confirmLabel: tr('Viết lại'),
    }))) return;
    await rewriteActive(`Đây là ${kind}: viết lại toàn bộ lời thoại theo đúng vai người nói, cách xưng hô và văn phong của ${kind}, giữ nguyên nội dung.`, mode);
  };

  // Translation: the script rows are translated into the other language, a row at a time so the two stay side by side.
  //  - by default only rows with no translation or an outdated one are sent;
  //  - `plan` names the rows to send whatever their state (one row, or all of them with `force`);
  //  - `lock` dims the table for a full pass; without it the user keeps typing and a translation only lands
  //    on a row whose script is still the text that was sent;
  //  - `fresh` is a script that was only just written: the items ref has not caught up with it yet.
  async function translateRows(id, { fresh = null, plan = null, force = false, lock = true } = {}) {
    const item = fresh
      || itemsRef.current.find((entry) => entry.id === id && entry.status === 'done' && !entry.translating && !entry.syncing && !entry.revising);
    if (!item) return 0;
    const sent = plan || (force ? rowsWithScript(item.rows) : rowsToTranslate(item.rows));
    if (!sent.length) return 0;
    const session = sessionRef.current;
    const busy = lock ? 'translating' : 'syncing';
    patchItem(id, lock ? { translating: true, progress: 3 } : { syncing: true });
    try {
      const { task_id: taskId } = await lectureScriptService.translate({
        scripts: sent.map((row) => row.script), target: subtitleLanguage(item), title: item.title || '', note: promptRef.current, mode: modeOf(item),
      });
      const result = await lectureScriptService.waitFor(
        taskId,
        (value) => { if (lock && sessionRef.current === session) patchItem(id, { progress: value }); },
        () => sessionRef.current !== session,
      );
      if (sessionRef.current !== session) return 0;
      let applied = 0;
      patchItem(id, (current) => {
        const outcome = applyTranslations(current.rows, sent, result.items, { force });
        applied = outcome.applied;
        return { [busy]: false, rows: outcome.rows };
      });
      if (result.failed?.length && lock) addToast(`“${item.sheet}”: ${result.failed.length} dòng chưa dịch được, bấm dịch lại để thử tiếp`, 'warning');
      return applied || (result.items || []).length;
    } catch (error) {
      if (sessionRef.current !== session) return 0;
      patchItem(id, { [busy]: false });
      if (lock && error.message !== 'cancelled') addToast(error.message || 'Không dịch được', 'error');
      return 0;
    }
  }

  // Bring the rows that are missing or out of date up to date.
  const translateActive = async () => {
    if (!active) return;
    const count = await translateRows(active.id);
    if (count) addToast(`Đã dịch ${count} dòng sang ${languageName(subtitleLanguage(active))}`, 'success');
  };

  // Translate everything again, replacing the translation that is there (hand edits included).
  const retranslateActive = async () => {
    if (!active) return;
    const edited = translationStatus(active.rows).translated > 0;
    if (edited && !(await confirmDialog({
      title: 'Dịch lại toàn bộ',
      message: `Bản dịch ${languageName(subtitleLanguage(active))} hiện tại của “${active.sheet}” sẽ được thay bằng bản dịch mới, kể cả những câu bạn đã sửa tay.`,
      confirmLabel: 'Dịch lại',
    }))) return;
    const count = await translateRows(active.id, { force: true });
    if (count) addToast(`Đã dịch lại ${count} dòng`, 'success');
  };

  const retranslateRow = async (index) => {
    if (!active) return;
    const script = String(active.rows[index]?.script || '').trim();
    if (script) await translateRows(active.id, { plan: [{ i: index, script }], force: true, lock: false });
  };

  const translateAll = async () => {
    const queue = done.map((item) => item.id);
    let total = 0;
    const worker = async () => {
      while (queue.length) total += await translateRows(queue.shift());
    };
    await Promise.all([worker(), worker()]);     // two files at a time
    addToast(total ? `Đã dịch ${total} dòng` : 'Bản dịch của mọi file đã khớp với lời thoại', 'success');
  };

  // Keeping the two languages in step: once the user stops typing, the rows whose script changed are
  // translated again by themselves. Each text is tried once; a row that failed waits for the button.
  const syncId = active?.id;
  const activeRows = active?.status === 'done' ? active.rows : null;
  const activeBusy = Boolean(active?.translating || active?.syncing || active?.revising);
  useEffect(() => {
    if (!syncId || !activeRows || activeBusy) return undefined;
    const pending = rowsToTranslate(activeRows).filter((row) => !triedRef.current.has(`${syncId}\n${row.script}`));
    if (!pending.length) return undefined;
    const timer = setTimeout(() => {
      pending.forEach((row) => triedRef.current.add(`${syncId}\n${row.script}`));
      translateRows(syncId, { plan: pending, lock: false });
    }, SYNC_DELAY_MS);
    return () => clearTimeout(timer);
    // translateRows only reads refs and the stable patchItem
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [syncId, activeRows, activeBusy]);

  const exportXlsx = async (list) => {
    if (!list.length || exporting) return;
    setExporting(true);
    try {
      const blob = await lectureScriptService.exportXlsx(list.map((item) => ({
        title: item.title, sheet: item.sheet, durationMinutes: estimatedMinutes(item.rows), rows: item.rows, language: item.language === 'en' ? 'en' : 'vi',
      })));
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = safeFileName(list.length === 1 ? list[0].title : (setName.trim() || suggestedSetName(list)));
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
      addToast(list.length === 1 ? 'Đã xuất file Excel' : `Đã xuất file Excel gồm ${list.length} sheet`, 'success');
    } catch (error) {
      addToast(error.message || 'Không xuất được file Excel', 'error');
    } finally {
      setExporting(false);
    }
  };

  // The script written into the speaker notes of the deck it was made from. The deck is the one picked
  // at the start when it is still in memory; a script reopened from the list asks for it again.
  // The .pptx of each finished script is stored with the saved set once the set exists, so the
  // narrated deck can be exported again after the page is reopened. A PDF source has no deck to keep.
  const keepDeck = useCallback(async (itemId, file) => {
    const setId = setIdRef.current;
    if (!setId || !file || !/\.pptx$/i.test(file.name)) return;
    if (keptDecksRef.current.has(itemId) || savingDecksRef.current.has(itemId)) return;
    savingDecksRef.current.add(itemId);
    try {
      await lectureScriptService.saveDeck(setId, itemId, file);
      if (setIdRef.current === setId) keptDecksRef.current.add(itemId);
    } catch {
      // Only a convenience: the export still works by choosing the file again.
    } finally {
      savingDecksRef.current.delete(itemId);
    }
  }, []);

  useEffect(() => {
    if (!savedText) return;
    done.forEach((item) => keepDeck(item.id, filesRef.current.get(item.id)));
  }, [savedText, done, keepDeck]);

  // `source` is the file the user has (or just picked), or nothing to use the deck kept with the set.
  const exportPptx = async (item, file) => {
    if (!item || exporting) return;
    if (file && !/\.pptx$/i.test(file.name)) {
      addToast('Chỉ ghi được lời thoại vào file .pptx', 'error');
      return;
    }
    const setId = setIdRef.current;
    if (!file && !(setId && keptDecksRef.current.has(item.id))) return;
    setExporting(true);
    try {
      const source = file || { setId, itemId: item.id };
      const blob = await lectureScriptService.exportPptx(source, item.rows, item.language);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      const base = file ? file.name.replace(/\.pptx$/i, '') : (item.fileName || item.sheet || 'slides').replace(/\.(pptx|pdf)$/i, '');
      link.download = `${base} - lời thoại.pptx`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
      if (file) {
        filesRef.current.set(item.id, file);
        keepDeck(item.id, file);
      }
      addToast('Đã xuất file PPTX: lời thoại nằm trong phần ghi chú của từng slide', 'success');
    } catch (error) {
      // The kept deck may be gone; then the file is asked for, as before.
      if (!file && error.status === 404) {
        keptDecksRef.current.delete(item.id);
        pptxPickerRef.current?.click();
      } else {
        addToast(error.message || 'Không xuất được file PPTX', 'error');
      }
    } finally {
      setExporting(false);
    }
  };
  const startPptxExport = () => {
    if (!active) return;
    const file = filesRef.current.get(active.id);
    if (file && /\.pptx$/i.test(file.name)) exportPptx(active, file);
    else if (setIdRef.current && keptDecksRef.current.has(active.id)) exportPptx(active, null);
    else pptxPickerRef.current?.click();
  };

  const setRows = (update) => active && patchItem(active.id, (item) => ({ rows: typeof update === 'function' ? update(item.rows) : update }));
  const updateRow = (index, patch) => setRows((current) => current.map((row, position) => (position === index ? { ...row, ...patch } : row)));
  const removeRow = (index) => setRows((current) => current.filter((_, position) => position !== index));
  const addRowAfter = (index) => setRows((current) => [
    ...current.slice(0, index + 1),
    { scene: 'Lời tiếp theo', slide: null, kind: 'extra', script: '', note: '' },
    ...current.slice(index + 1),
  ]);

  return (
    <div className="sp-page page-enter">
      <div className="container sp-container">
        <header className="sp-header">
          <div>
            <h1 className="sp-title"><Mic size={26} /> {tr('Kịch bản')} <span className="gradient-text">{tr('thuyết trình')}</span></h1>
          </div>
          {view === 'list' ? (
            // With no saved sets the empty state below carries this action.
            (setsLoading || sets.length > 0) && (
              <button type="button" className="btn btn-primary sp-new" onClick={() => navigate(`${SCRIPT_HOME}/new`)}>
                <Plus size={17} /> {tr('Tạo kịch bản mới')}
              </button>
            )
          ) : !opening && (
            <button type="button" className="btn btn-ghost btn-sm" onClick={backToList}>
              <ArrowLeft size={14} /> {tr('Danh sách kịch bản')}
            </button>
          )}
        </header>

        {view === 'set' && (opening || !started) && (
          <section className="sp-card sp-wait"><Loader2 size={28} className="spin" /><p>{tr('Đang mở bộ kịch bản…')}</p></section>
        )}

        {view === 'new' && !started && (
          <section className="sp-card sp-upload">
            <div
              className={`sp-drop${dragging ? ' dragging' : ''}${picked.length ? ' chosen' : ''}`}
              onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
              onDragLeave={() => setDragging(false)}
              onDrop={(event) => { event.preventDefault(); setDragging(false); choose(event.dataTransfer.files); }}
              onClick={() => inputRef.current?.click()}
              role="button"
              tabIndex={0}
              onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') inputRef.current?.click(); }}
            >
              <input ref={inputRef} type="file" accept=".pptx,.pdf" multiple hidden onChange={(event) => { choose(event.target.files); event.target.value = ''; }} />
              <FileUp size={30} />
              <strong>{tr(picked.length ? 'Kéo thả hoặc bấm để thêm file' : 'Kéo thả hoặc bấm để chọn file slide')}</strong>
              <span>{tr('.pptx hoặc .pdf, tối đa {{count}} file mỗi lần', { count: MAX_FILES })}</span>
            </div>

            {picked.length > 0 && (
              <ul className="sp-files">
                {picked.map((file) => (
                  <li key={file.name}>
                    <span title={file.name}>{file.name}</span>
                    <small>{(file.size / 1024 / 1024).toFixed(1)} MB</small>
                    <button type="button" title={tr('Bỏ file này')} onClick={() => setPicked((current) => current.filter((item) => item !== file))}><X size={14} /></button>
                  </li>
                ))}
              </ul>
            )}

            <label className="sp-label" htmlFor="sp-prompt">{tr('Mô tả thêm')} <em>{tr('(không bắt buộc)')}</em></label>
            <textarea
              id="sp-prompt"
              className="sp-prompt"
              rows={3}
              maxLength={1500}
              value={prompt}
              onChange={(event) => setPrompt(event.target.value)}
              placeholder={tr('Người nghe, hoàn cảnh, cách xưng hô…')}
            />
            <div className="sp-hints">
              {PROMPT_HINTS.map((hint) => (
                <button key={hint} type="button" onClick={() => setPrompt((current) => (current.trim() ? `${current.trim()}. ${tr(hint)}` : tr(hint)))}>
                  + {tr(hint)}
                </button>
              ))}
            </div>
            <label className="sp-switch">
              <input type="checkbox" checked={firstVideo} onChange={(event) => setFirstVideo(event.target.checked)} />
              <span>
                <strong>{tr('File đầu là phần mở đầu của cả bộ')}</strong>
                <small>{tr('Lời mở đầu của file này giới thiệu người trình bày và chủ đề chung.')}</small>
              </span>
            </label>

            <button type="button" className="btn btn-primary btn-lg sp-go" disabled={!picked.length} onClick={startAll}>
              <Sparkles size={18} /> {picked.length > 1 ? tr('Tạo kịch bản cho {{count}} file', { count: picked.length }) : tr('Tạo kịch bản')}
            </button>
            <p className="sp-note">{tr('AI đọc slide và mô tả để chọn giọng phù hợp. File .pptx được lưu kèm bộ kịch bản để xuất lại kèm lời thoại.')}</p>
          </section>
        )}

        {view === 'list' && (
          <section className="sp-library" aria-labelledby="sp-library-title">
            {!setsLoading && sets.length > 0 && (
              <div className="sp-library-summary" aria-label={tr('Tổng quan thư viện kịch bản')}>
                <div><span className="sp-summary-icon"><FolderOpen size={18} /></span><strong>{setSummary.setCount}</strong><small>{tr('Tổng số bộ')}</small></div>
                <div><span className="sp-summary-icon"><Files size={18} /></span><strong>{setSummary.itemCount}</strong><small>{tr('Tổng kịch bản')}</small></div>
                <div><span className="sp-summary-icon"><Clock3 size={18} /></span><strong>{setSummary.totalMinutes}</strong><small>{tr('Tổng thời lượng (phút)')}</small></div>
              </div>
            )}
            <div className="sp-library-bar">
              <div className="sp-library-heading">
                <h2 id="sp-library-title"><FolderOpen size={18} /> {tr('Bộ kịch bản đã lưu')} {sets.length > 0 && <small>{sets.length}</small>}</h2>
                {search && <span>{shownSets.length} {tr('kết quả')}</span>}
              </div>
              {sets.length > 0 && (
                <div className="sp-library-controls">
                  <label className="sp-search">
                    <Search size={14} />
                    <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder={tr('Tìm theo tên…')} aria-label={tr('Tìm bộ kịch bản')} />
                    {search && <button type="button" onClick={() => setSearch('')} title={tr('Xóa tìm kiếm')} aria-label={tr('Xóa tìm kiếm')}><X size={14} /></button>}
                  </label>
                  <div className="sp-sort">
                    <ArrowUpDown size={14} aria-hidden="true" />
                    <SelectMenu bare size="sm" align="end" ariaLabel={tr('Sắp xếp bộ kịch bản')} value={setSort}
                      options={SCRIPT_SET_SORT_OPTIONS.map((option) => ({ value: option.value, label: tr(option.label) }))}
                      onChange={setSetSort} />
                  </div>
                </div>
              )}
            </div>
            {setsLoading && (
              <div className="sp-grid" aria-label={tr('Đang tải…')}>
                {[0, 1, 2].map((key) => <div className="sp-set-skeleton" key={key} />)}
              </div>
            )}
            {!setsLoading && sets.length === 0 && (
              <div className="sp-empty">
                <span className="sp-empty-icon"><Mic size={26} /></span>
                <h3>{tr('Chưa có bộ kịch bản nào')}</h3>
                <p>{tr('Tải file slide lên, AI viết lời thoại cho từng slide. Kịch bản tạo xong sẽ tự lưu ở đây.')}</p>
                <button type="button" className="btn btn-primary" onClick={() => navigate(`${SCRIPT_HOME}/new`)}>
                  <Plus size={16} /> {tr('Tạo kịch bản mới')}
                </button>
                <small>{tr('PPTX hoặc PDF, tối đa 50 MB mỗi file')}</small>
              </div>
            )}
            {!setsLoading && sets.length > 0 && shownSets.length === 0 && <p className="sp-sets-empty">{tr('Không có bộ nào khớp “{{query}}”.', { query: search })}</p>}
            {!setsLoading && shownSets.length > 0 && (
              <ul className="sp-grid">
                {shownSets.map((set) => (
                  <li key={set.id} className="sp-set-card">
                    <button type="button" className="sp-set-open" onClick={() => navigate(`${SCRIPT_HOME}/${encodeURIComponent(set.id)}`)} title={tr('Mở bộ này')}>
                      <span className="sp-set-icon"><Mic size={18} /></span>
                      <strong>{set.name}</strong>
                      <span className="sp-set-stats">
                        <span><b>{set.itemCount}</b> {tr('kịch bản')}</span>
                        <span>≈ <b>{set.totalMinutes}</b> {tr('phút')}</span>
                        <span><b>{Number(set.totalWords || 0).toLocaleString(locale)}</b> {tr('từ')}</span>
                      </span>
                      <small>{tr('Sửa lần cuối')} {new Date(set.updatedAt).toLocaleString(locale, { dateStyle: 'short', timeStyle: 'short' })}</small>
                    </button>
                    <button type="button" className="sp-set-del" title={tr('Xoá bộ này')} aria-label={`${tr('Xoá bộ này')}: ${set.name}`} disabled={deletingSetId === set.id} onClick={() => deleteSet(set)}>
                      {deletingSetId === set.id ? <Loader2 size={15} className="spin" /> : <Trash2 size={15} />}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}

        {view !== 'list' && started && !opening && (
          <>
            <section className="sp-setbar">
              <label htmlFor="sp-setname">{tr('Tên bộ')}</label>
              <input
                id="sp-setname"
                value={setName}
                maxLength={200}
                placeholder={done.length ? suggestedSetName(done) : 'Ví dụ: Báo cáo quý 3'}
                onChange={(event) => setSetName(event.target.value)}
              />
              <span className={`sp-save${saveFailed ? ' failed' : ''}`}>
                {!done.length && tr('Sẽ tự lưu khi có kịch bản đầu tiên')}
                {done.length > 0 && saving && <><Loader2 size={13} className="spin" /> {tr('Đang lưu…')}</>}
                {done.length > 0 && !saving && saveFailed && (
                  <button type="button" onClick={() => saveNow(payload, payloadText)}><CloudOff size={13} /> {tr('Lưu lỗi · bấm để thử lại')}</button>
                )}
                {done.length > 0 && !saving && !saveFailed && unsaved && <><Cloud size={13} /> {tr('Chưa lưu')}</>}
                {done.length > 0 && !saving && !saveFailed && !unsaved && <><Cloud size={13} /> {tr('Đã lưu')}</>}
              </span>
            </section>

            <nav className="sp-tabs" aria-label={tr('Các file')}>
              {items.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={`sp-tab ${item.status}${item.id === active?.id ? ' active' : ''}`}
                  onClick={() => setActiveId(item.id)}
                  title={item.fileName}
                >
                  {item.status === 'done' && !item.revising && <Check size={13} />}
                  {(item.status === 'writing' || item.revising) && <Loader2 size={13} className="spin" />}
                  {item.status === 'queued' && <i className="sp-dot" />}
                  {item.status === 'error' && <AlertTriangle size={13} />}
                  <span>{item.sheet}</span>
                  {item.status === 'writing' && <small>{item.progress}%</small>}
                </button>
              ))}
              {items.length < MAX_FILES && (
                <button type="button" className="sp-tab add" onClick={() => addInputRef.current?.click()} title={tr('Thêm file slide')}>
                  <Plus size={14} /> {tr('Thêm file')}
                </button>
              )}
              <input ref={addInputRef} type="file" accept=".pptx,.pdf" multiple hidden onChange={(event) => { addMore(event.target.files); event.target.value = ''; }} />
            </nav>

            {active && active.status !== 'done' && (
              <section className="sp-card sp-wait">
                {active.status === 'error' ? (
                  <>
                    <AlertTriangle size={28} className="err" />
                    <strong>{active.fileName}</strong>
                    <p>{active.error}</p>
                    <div className="sp-wait-actions">
                      {active.canRetry && <button type="button" className="btn btn-secondary btn-sm" onClick={() => retry(active.id)}><RotateCw size={14} /> {tr('Thử lại')}</button>}
                      <button type="button" className="btn btn-ghost btn-sm" onClick={() => removeItem(active.id)}><Trash2 size={14} /> {tr('Bỏ file này')}</button>
                    </div>
                  </>
                ) : (
                  <>
                    <Loader2 size={28} className="spin" />
                    <strong>{active.fileName}</strong>
                    <p>{active.status === 'queued' ? tr('Đang chờ tới lượt…') : `${tr('Đang viết kịch bản…')} ${active.progress}%`}</p>
                    <div className="sp-bar"><i style={{ width: `${Math.max(4, active.progress)}%` }} /></div>
                    {done.length > 0 && <small>{tr('File đã xong mở được ở thanh phía trên.')}</small>}
                  </>
                )}
              </section>
            )}

            {active?.status === 'done' && (
              <>
                <section className="sp-card sp-meta">
                  <div className="sp-field sp-field-title">
                    <label htmlFor="sp-title">{tr('Tên bài')}</label>
                    <input id="sp-title" value={active.title} maxLength={200} onChange={(event) => patchItem(active.id, { title: event.target.value })} />
                  </div>
                  <div className="sp-field">
                    <span className="sp-field-label">{tr('Loại bài')}</span>
                    <SelectMenu ariaLabel={tr('Loại bài')} value={modeOf(active)} disabled={activeBusy}
                      options={MODE_OPTIONS.map((option) => ({ value: option.value, label: tr(option.label) }))}
                      onChange={changeMode} />
                  </div>
                  <div className="sp-field sp-field-sheet">
                    <label htmlFor="sp-sheet">{tr('Tên sheet')}</label>
                    <input id="sp-sheet" value={active.sheet} maxLength={31} onChange={(event) => patchItem(active.id, { sheet: event.target.value.replace(/[[\]:*?/\\]/g, '') })} />
                  </div>
                  <div className="sp-field sp-field-num">
                    <label htmlFor="sp-first">{tr('Slide bắt đầu từ số')}</label>
                    <input
                      id="sp-first"
                      type="number"
                      min={1}
                      max={999}
                      value={firstNumber ?? ''}
                      disabled={firstNumber === null}
                      title={tr('Dùng khi file là một phần của bộ slide dài (ví dụ bắt đầu từ Slide 27)')}
                      onChange={(event) => {
                        const next = Number.parseInt(event.target.value, 10);
                        if (Number.isInteger(next) && next >= 1) setRows((current) => renumberRows(current, next));
                      }}
                    />
                  </div>
                  <div className="sp-stats">
                    <span><b>{rows.length}</b> {tr('phần')}</span>
                    <span><b>{words.toLocaleString(locale)}</b> {tr('từ')}</span>
                    <span>≈ <b>{minutes}</b> {tr('phút')}</span>
                    <button type="button" title={tr('Bỏ file này khỏi danh sách')} onClick={() => removeItem(active.id)}><Trash2 size={14} /></button>
                  </div>
                </section>

                {active.missing?.length > 0 && rows.some((row) => !String(row.script || '').trim()) && (
                  <p className="sp-missing"><AlertTriangle size={14} /> Chưa có lời thoại cho {active.missing.join(', ')} (slide không có chữ và không có hình mang nội dung). Tự điền hoặc xoá dòng đó.</p>
                )}

                <section className="sp-card sp-revise">
                  <Wand2 size={18} />
                  <input
                    value={revisePrompt}
                    maxLength={1500}
                    disabled={active.revising}
                    onChange={(event) => setRevisePrompt(event.target.value)}
                    onKeyDown={(event) => { if (event.key === 'Enter') reviseActive(); }}
                    placeholder={`Cần chỉnh gì ở “${active.sheet}”? Ví dụ: ngắn hơn, thêm ví dụ, đổi xưng hô`}
                    aria-label={tr('Yêu cầu chỉnh sửa kịch bản')}
                  />
                  <button type="button" className="btn btn-secondary btn-sm" disabled={!revisePrompt.trim() || active.revising} onClick={reviseActive}>
                    {active.revising ? <><Loader2 size={14} className="spin" /> {active.progress}%</> : tr('Viết lại theo yêu cầu')}
                  </button>
                </section>

                {(() => {
                  const status = translationStatus(rows);
                  const need = status.missing + status.stale;
                  const other = languageName(subtitleLanguage(active));
                  return (
                    <section className="sp-card sp-en">
                      <Languages size={18} />
                      <div className="sp-en-text">
                        <strong>{tr('Bản dịch')} {other}</strong>
                        <small>
                          {active.syncing && tr('Đang cập nhật bản dịch theo lời thoại vừa sửa…')}
                          {!active.syncing && status.translated === 0 && tr('Chưa dịch.')}
                          {!active.syncing && status.translated > 0 && need === 0 && tr('Khớp với lời thoại. Sửa lời thoại thì bản dịch tự cập nhật.')}
                          {!active.syncing && status.translated > 0 && need > 0 && tr('{{count}} dòng chưa khớp với lời thoại.', { count: need })}
                        </small>
                      </div>
                      <div className="sp-en-actions">
                        {need > 0 && (
                          <button type="button" className="btn btn-secondary btn-sm" disabled={activeBusy} onClick={translateActive}>
                            {active.translating ? <><Loader2 size={14} className="spin" /> {active.progress}%</> : tr('Dịch {{count}} dòng', { count: need })}
                          </button>
                        )}
                        <button type="button" className="btn btn-ghost btn-sm" disabled={activeBusy || status.translated + status.missing === 0} onClick={retranslateActive}>
                          {active.translating && need === 0 ? <><Loader2 size={14} className="spin" /> {active.progress}%</> : <><RefreshCw size={13} /> {tr('Dịch lại toàn bộ')}</>}
                        </button>
                        {done.length > 1 && (
                          <button type="button" className="btn btn-ghost btn-sm" disabled={working} onClick={translateAll}>{tr('Dịch cả {{count}} file', { count: done.length })}</button>
                        )}
                      </div>
                    </section>
                  );
                })()}

                <section className={`sp-card sp-table${active.revising || active.translating ? ' dim' : ''}`}>
                  <div className="sp-row sp-head">
                    <div>{tr('PHẦN')}</div>
                    <div>{active.language === 'en' ? tr('LỜI THOẠI (ENGLISH)') : tr('LỜI THOẠI')}</div>
                    <div>{active.language === 'en' ? tr('LỜI THOẠI (TIẾNG VIỆT)') : tr('LỜI THOẠI (ENGLISH)')}</div>
                    <div>{tr('GHI CHÚ')}</div>
                    <div />
                  </div>
                  {rows.map((row, index) => (
                    <div className="sp-row" key={`${active.id}-${keyOf(row)}-${index}`}>
                      <div>
                        <input className="sp-scene" value={row.scene} maxLength={60} aria-label={tr('Phần')} onChange={(event) => updateRow(index, { scene: event.target.value })} />
                        <small className={countWords(row.script) ? '' : 'warn'}>{countWords(row.script) ? `${countWords(row.script)} ${tr('từ')}` : tr('Chưa có lời thoại')}</small>
                        {row.kind === 'slide' && active.slides?.find((slide) => slide.number === row.slide)?.figure && (
                          <small className="fig" title={active.slides.find((slide) => slide.number === row.slide).figure}>{tr('Đã xem hình trong slide')}</small>
                        )}
                      </div>
                      <div>
                        <ScriptCell value={row.script} label={`Lời thoại ${row.scene}`} onChange={(value) => updateRow(index, { script: value })} />
                      </div>
                      <div className="sp-en-cell">
                        <ScriptCell
                          className="sp-script sp-script-en"
                          value={row.alt || ''}
                          label={`Bản dịch ${row.scene}`}
                          placeholder={String(row.script || '').trim() ? 'Chưa dịch' : ''}
                          onChange={(value) => updateRow(index, { alt: value, altFor: String(row.script || '').trim() })}
                        />
                        {String(row.script || '').trim() && (
                          <small className="sp-rowsync">
                            {String(row.alt || '').trim() && row.altFor !== String(row.script || '').trim() && (
                              <span className="warn">{tr(active.syncing ? 'Đang cập nhật…' : 'Lời thoại đã đổi')}</span>
                            )}
                            <button type="button" disabled={activeBusy} onClick={() => retranslateRow(index)} title={tr('Dịch lại riêng dòng này từ lời thoại bên trái')}>
                              <RefreshCw size={11} /> {tr('Dịch lại')}
                            </button>
                          </small>
                        )}
                      </div>
                      <div>
                        <input className="sp-notecell" value={row.note || ''} maxLength={200} aria-label={tr('Ghi chú')} placeholder="—" onChange={(event) => updateRow(index, { note: event.target.value })} />
                      </div>
                      <div className="sp-rowtools">
                        <button type="button" title={tr('Thêm phần bên dưới')} onClick={() => addRowAfter(index)}><Plus size={14} /></button>
                        <button type="button" title={tr('Xoá phần này')} disabled={rows.length <= 1} onClick={() => removeRow(index)}><Trash2 size={14} /></button>
                      </div>
                    </div>
                  ))}
                </section>
              </>
            )}

            {done.length > 0 && (
              <footer className="sp-footer">
                <span>
                  {working && <><Loader2 size={14} className="spin" /> Đã xong {done.length}/{items.length} file. </>}
                  {!working && emptyRows > 0 && <><AlertTriangle size={14} /> Còn {emptyRows} phần chưa có lời thoại. </>}
                  {!working && emptyRows === 0 && (done.length > 1
                    ? `${done.length} sheet trong một file Excel.`
                    : (done.some((item) => translationStatus(item.rows).translated > 0)
                      ? 'Xuất Excel khi đã kiểm tra xong.'
                      : 'Xuất Excel khi đã kiểm tra xong.'))}
                </span>
                <div className="sp-footer-actions">
                  {active?.status === 'done' && /\.pptx$/i.test(active.fileName || '') && (
                    <>
                      <input
                        ref={pptxPickerRef}
                        type="file"
                        accept=".pptx"
                        hidden
                        onChange={(event) => {
                          const picked = event.target.files?.[0];
                          event.target.value = '';
                          if (picked) exportPptx(active, picked);
                        }}
                      />
                      <button
                        type="button"
                        className="btn btn-ghost"
                        disabled={exporting}
                        onClick={startPptxExport}
                        title="Ghi lời thoại vào phần ghi chú (Notes) của từng slide trong file PPTX gốc"
                      >
                        <Presentation size={16} /> PPTX kèm lời thoại
                      </button>
                    </>
                  )}
                  {done.length > 1 && active?.status === 'done' && (
                    <button type="button" className="btn btn-ghost" disabled={exporting} onClick={() => exportXlsx([active])}>{tr('Chỉ sheet này')}</button>
                  )}
                  <button type="button" className="btn btn-primary btn-lg" disabled={exporting} onClick={() => exportXlsx(done)}>
                    {exporting ? <Loader2 size={18} className="spin" /> : <Download size={18} />}
                    {done.length > 1 ? tr('Xuất Excel ({{count}} sheet)', { count: done.length }) : tr('Xuất Excel')}
                  </button>
                </div>
              </footer>
            )}
          </>
        )}
      </div>
    </div>
  );
}
