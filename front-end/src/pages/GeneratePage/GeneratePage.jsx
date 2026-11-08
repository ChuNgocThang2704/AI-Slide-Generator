import React, { useState } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import { useProjectStore, useUIStore } from '../../store';
import { projectService, documentService } from '../../services/documentService';
import { templateService } from '../../services/templateService';
import { evaluatePromptQuality } from '../../utils/promptQuality';
import { codeFromBrief, makeThemeCode } from '../../utils/generatedTheme';
import { explainGenerationError } from '../../utils/generationErrors';
import { BUILT_IN_TEMPLATES } from '../../utils/templateCatalog';
import { useI18n } from '../../i18n/I18nContext';
import TemplatePreview from '../../components/slides/TemplatePreview';
import { GenerationPreview, GenerationSteps } from '../../components/generation/GenerationProgress';
import { generationMessage } from '../../utils/generationStages';
import { moveOutlineSlideTo } from '../../utils/outlineOrder';
import {
  Sparkles, ChevronRight, Loader2, UploadCloud, FileText, X, Palette,
  LayoutDashboard, AlertCircle, CheckCircle2, Library, Search, PenLine, FolderOpen,
  Clock3, Presentation, ArrowUpRight, Check, Lightbulb, GraduationCap, Shapes,
  ArrowUp, ArrowDown, Trash2, Plus, ListChecks, GripVertical,
} from 'lucide-react';
import './GeneratePage.css';

// What each slide of a planned outline is for, as shown to the user while reviewing it.
const OUTLINE_ROLE_LABELS = {
  learning_objectives: 'Mục tiêu',
  worked_example: 'Ví dụ có lời giải',
  demonstration: 'Minh họa',
  practice: 'Bài tập',
  knowledge_check: 'Kiểm tra',
  summary: 'Tổng kết',
};

let outlineKeySeed = 0;
const nextOutlineKey = () => `outline-${Date.now()}-${outlineKeySeed++}`;

// What kind of deck to build. "auto" (the default) follows what the user wrote in the prompt and
// becomes a neutral informative deck when it cannot tell; picking a kind here overrides the prompt.
const DECK_MODES = [
  { value: 'auto', label: 'Tự động', hint: 'Theo nội dung bạn viết', icon: Sparkles },
  { value: 'lecture', label: 'Bài giảng', hint: 'Mục tiêu, ví dụ, câu hỏi', icon: GraduationCap },
  { value: 'presentation', label: 'Thuyết trình', hint: 'Báo cáo, giới thiệu', icon: Presentation },
];

const PROMPT_SUGGESTIONS = [
  {
    label: 'Giới thiệu sản phẩm',
    prompt: 'Tạo bài thuyết trình giới thiệu một sản phẩm công nghệ mới, gồm vấn đề cần giải quyết, khách hàng mục tiêu, tính năng nổi bật, lợi thế cạnh tranh và kế hoạch phát triển.',
  },
  {
    label: 'Báo cáo nghiên cứu',
    prompt: 'Tạo bài thuyết trình báo cáo kết quả nghiên cứu, gồm bối cảnh, mục tiêu, phương pháp, dữ liệu chính, phân tích kết quả, hạn chế và kết luận.',
  },
  {
    label: 'So sánh giải pháp',
    prompt: 'Tạo bài thuyết trình phân tích và so sánh các giải pháp theo chi phí, hiệu quả, khả năng triển khai, rủi ro và khả năng mở rộng; sử dụng bảng hoặc biểu đồ khi phù hợp.',
  },
  {
    label: 'Đề xuất dự án',
    prompt: 'Tạo bài thuyết trình đề xuất một dự án, gồm thực trạng, mục tiêu, giải pháp, kế hoạch triển khai, nguồn lực, ngân sách dự kiến, rủi ro và kết quả kỳ vọng.',
  },
];

export default function GeneratePage() {
  const { addProject, updateProject } = useProjectStore();
  const { addToast } = useUIStore();
  const navigate = useNavigate();
  const location = useLocation();
  const { tr, locale } = useI18n();

  const [loading, setLoading] = useState(false);
  const [file, setFile] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [uploadedFileData, setUploadedFileData] = useState(null);
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [libraryLoading, setLibraryLoading] = useState(false);
  const [libraryDocuments, setLibraryDocuments] = useState([]);
  const [librarySearch, setLibrarySearch] = useState('');
  // The user's own PowerPoint templates: uploaded here without a deck, picked before generating.
  const [myTemplates, setMyTemplates] = useState([]);
  const [templateId, setTemplateId] = useState(null);
  const [templateUploading, setTemplateUploading] = useState(false);
  const [recentProjects, setRecentProjects] = useState([]);
  const [recentLoading, setRecentLoading] = useState(true);
  const [form, setForm] = useState({
    prompt: '',
    slideCount: 8,
  });
  const [deckMode, setDeckMode] = useState('auto');
  // Review the outline before any slide is written (on by default); the deck is created only after approval.
  const [reviewOutline, setReviewOutline] = useState(true);
  // The outline being reviewed: { taskId, slides: [{ key, source_index, title, purpose, role }] }.
  const [outlineDraft, setOutlineDraft] = useState(null);
  // Drag to reorder the outline: a row is draggable only while its grip is held, so the text fields
  // inside it still select text normally. `gap` is where the dragged slide would land (a line above that row).
  const [outlineDrag, setOutlineDrag] = useState({ armed: null, from: null, gap: null });
  // What the progress dialog is waiting for: the outline ('outline') or the whole deck ('deck').
  const [progressKind, setProgressKind] = useState('deck');
  React.useEffect(() => {
    let cancelled = false;
    templateService.getAll()
      .then((items) => { if (!cancelled) setMyTemplates(items.filter((item) => item.sourceType === 'CUSTOM_PPTX')); })
      .catch(() => {});
    return () => { cancelled = true; };
  }, []);

  React.useEffect(() => {
    let cancelled = false;
    projectService.getAll(0, 6, '')
      .then((data) => {
        if (!cancelled) {
          const items = Array.isArray(data) ? data : (data?.items || data?.content || []);
          setRecentProjects(items.slice(0, 6));
        }
      })
      .catch((error) => {
        console.warn('Cannot load recent presentations:', error);
      })
      .finally(() => {
        if (!cancelled) setRecentLoading(false);
      });
    return () => { cancelled = true; };
  }, []);

  const handleTemplateUpload = async (event) => {
    const picked = event.target.files?.[0];
    event.target.value = '';
    if (!picked) return;
    const extension = picked.name.slice(picked.name.lastIndexOf('.')).toLowerCase();
    if (!['.pptx', '.potx'].includes(extension)) {
      addToast('Chỉ hỗ trợ template PowerPoint định dạng PPTX hoặc POTX', 'error');
      return;
    }
    if (picked.size > 50 * 1024 * 1024) {
      addToast('Dung lượng template tối đa là 50MB', 'error');
      return;
    }
    setTemplateUploading(true);
    try {
      const template = await templateService.uploadCustom(picked);
      setMyTemplates((current) => [template, ...current.filter((item) => item.id !== template.id)]);
      setTemplateId(template.id);
      addToast(`Đã lưu template "${template.name}" vào thư viện của bạn`, 'success');
    } catch (error) {
      addToast(error.message || 'Không thể phân tích template PowerPoint', 'error');
    } finally {
      setTemplateUploading(false);
    }
  };

  const handleTemplateDelete = async (template) => {
    try {
      await templateService.deleteCustom(template.id);
      setMyTemplates((current) => current.filter((item) => item.id !== template.id));
      if (templateId === template.id) setTemplateId(null);
    } catch (error) {
      addToast(error.message || 'Không thể xóa template', 'error');
    }
  };

  // Why the last attempt failed, shown right under the prompt (not a toast that disappears).
  const [genError, setGenError] = useState(null);
  const promptQuality = evaluatePromptQuality(form.prompt, { hasFile: Boolean(uploadedFileData) });

  // Progress states
  const [showProgress, setShowProgress] = useState(false);
  // The outline, then the draft, of the deck being generated: shown blurred until the final deck is ready.
  const [preview, setPreview] = useState(null);
  const [previewRevealed, setPreviewRevealed] = useState(false);
  const [drawingImages, setDrawingImages] = useState(false);
  const [progressVal, setProgressVal] = useState(0);
  const [progressStatus, setProgressStatus] = useState(() => tr('Đang gửi nội dung để xử lý...'));
  const [currentProjectId, setCurrentProjectId] = useState(null);
  const [pollingIntervalId, setPollingIntervalId] = useState(null);

  // Dọn dẹp bộ đếm khi unmount
  React.useEffect(() => {
    return () => {
      if (pollingIntervalId) {
        clearInterval(pollingIntervalId);
      }
    };
  }, [pollingIntervalId]);

  React.useEffect(() => {
    const { preSelectedFile, preSelectedTemplateId } = location.state || {};
    if (preSelectedTemplateId) setTemplateId(preSelectedTemplateId);
    if (preSelectedFile) {
      const { id, fileName, fileSize, fileUrl } = preSelectedFile;
      setFile({ name: fileName, size: fileSize });
      setUploadedFileData({ sourceDocId: id, fileName, fileSize, fileUrl });
      addToast(`Đã chọn tài liệu: ${fileName}`, 'success');
    }
    if (preSelectedFile || preSelectedTemplateId) window.history.replaceState({}, document.title);
  }, [location.state]);

  const handleFileChange = async (e) => {
    const selectedFile = e.target.files[0];
    if (!selectedFile) return;

    const allowedTypes = ['application/pdf', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'];
    const allowedExtensions = ['.pdf', '.docx'];
    const fileExtension = selectedFile.name.substring(selectedFile.name.lastIndexOf('.')).toLowerCase();

    if (!allowedTypes.includes(selectedFile.type) && !allowedExtensions.includes(fileExtension)) {
      addToast('Chỉ hỗ trợ tệp tin định dạng PDF hoặc DOCX', 'error');
      return;
    }

    if (selectedFile.size > 50 * 1024 * 1024) {
      addToast('Dung lượng tệp tối đa là 50MB', 'error');
      return;
    }

    setFile(selectedFile);
    setUploading(true);
    addToast('Đang tải tệp tin lên máy chủ...', 'info');

    try {
      const data = await documentService.upload(selectedFile);
      if (data) {
        setUploadedFileData({
          sourceDocId: data.id || null,
          fileUrl: data.url || data.s3Url || data.fileUrl,
          fileName: data.fileName || selectedFile.name,
          fileSize: data.fileSize || selectedFile.size
        });
        addToast('🎉 Tải tệp tin lên thành công!', 'success');
      }
    } catch (err) {
      addToast(err.message || 'Không thể tải tệp tin lên', 'error');
      setFile(null);
      setUploadedFileData(null);
    } finally {
      setUploading(false);
    }
  };

  const handleRemoveFile = () => {
    setFile(null);
    setUploadedFileData(null);
  };

  const handleOpenLibrary = async () => {
    setLibraryOpen(true);
    setLibraryLoading(true);
    try {
      const data = await documentService.getAll(0, 100, '');
      setLibraryDocuments(
        Array.isArray(data) ? data : (Array.isArray(data?.items) ? data.items : [])
      );
    } catch (err) {
      addToast(err.message || 'Không thể tải thư viện tài liệu', 'error');
      setLibraryOpen(false);
    } finally {
      setLibraryLoading(false);
    }
  };

  const handleSelectLibraryDocument = (doc) => {
    const selected = {
      sourceDocId: doc.id,
      fileUrl: doc.s3Url || doc.url || doc.fileUrl,
      fileName: doc.fileName,
      fileSize: doc.fileSize || 0,
    };
    setFile({ name: selected.fileName, size: selected.fileSize });
    setUploadedFileData(selected);
    setLibraryOpen(false);
    setLibrarySearch('');
    addToast(`Đã chọn tài liệu: ${selected.fileName}`, 'success');
  };

  const formatFileSize = (bytes) => {
    const value = Number(bytes || 0);
    if (value >= 1024 * 1024) return `${(value / (1024 * 1024)).toFixed(2)} MB`;
    return `${Math.max(0, Math.round(value / 1024))} KB`;
  };

  const visibleLibraryDocuments = libraryDocuments.filter((doc) =>
    String(doc.fileName || '').toLowerCase().includes(librarySearch.trim().toLowerCase())
  );

  const selectedTemplate = myTemplates.find((template) => template.id === templateId)
    || BUILT_IN_TEMPLATES.find((template) => template.id === templateId);
  // With no template picked, the deck gets a theme derived from its subject; the preview shows that one.
  const deferredPrompt = React.useDeferredValue(form.prompt);
  const autoThemeCode = React.useMemo(() => makeThemeCode(deferredPrompt.trim() || 'LecGen'), [deferredPrompt]);
  const previewTheme = selectedTemplate ? selectedTemplate.id : autoThemeCode;
  const promptTitle = deferredPrompt.trim().replace(/\s+/g, ' ');
  const previewTitle = promptTitle
    ? (promptTitle.length > 72 ? `${promptTitle.slice(0, 70).replace(/\s+\S*$/, '')}…` : promptTitle)
    : tr('Tiêu đề bài thuyết trình');
  const sampleTitle = tr('Tiêu đề bài trình chiếu');
  // A template picked on the library page may sit below the fold of the scrolling grid.
  const templateGridRef = React.useRef(null);
  React.useEffect(() => {
    const grid = templateGridRef.current;
    const tile = grid?.querySelector('.gen2-tpl-tile.selected');
    if (!grid || !tile) return;
    const top = tile.offsetTop - grid.offsetTop;
    if (top < grid.scrollTop || top + tile.offsetHeight > grid.scrollTop + grid.clientHeight) {
      grid.scrollTop = Math.max(0, top - 8);
    }
  }, [templateId, myTemplates.length]);
  const templateTiles = [
    ...BUILT_IN_TEMPLATES.map((template) => ({ id: template.id, name: template.name, fallback: template.preview })),
    ...myTemplates.map((template) => ({
      id: template.id, name: template.name, fallback: template.backgroundColor || '#ffffff', custom: template,
    })),
  ];

  const formatRecentDate = (value) => {
    if (!value) return '';
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return '';
    return new Intl.DateTimeFormat(locale, { month: 'short', day: 'numeric' }).format(date);
  };

  const getProgressMessage = (pct, aiStatus, drawingImages = false) => tr(generationMessage(pct, aiStatus, drawingImages));

  // Hủy tác vụ
  const handleCancel = async () => {
    if (pollingIntervalId) {
      clearInterval(pollingIntervalId);
      setPollingIntervalId(null);
    }
    setShowProgress(false);
    setLoading(false);
    // While only the outline is being planned there is no project yet: nothing to cancel on the server.
    if (progressKind === 'deck' && currentProjectId) {
      try {
        await projectService.cancel(currentProjectId);
        addToast('Đã gửi yêu cầu hủy tác vụ tạo slide', 'info');
      } catch (e) {
        console.error('Failed to cancel task:', e);
      }
    }
  };

  const handleTrackOnDashboard = () => {
    if (pollingIntervalId) {
      clearInterval(pollingIntervalId);
      setPollingIntervalId(null);
    }
    setShowProgress(false);
    setLoading(false);
    navigate('/dashboard');
  };

  // Step one when reviewing: the AI plans the outline only, then the review dialog opens.
  const handlePlanOutline = async () => {
    if (!promptQuality.valid) {
      addToast(promptQuality.message, 'error');
      return;
    }
    setGenError(null);
    setOutlineDraft(null);
    setProgressKind('outline');
    setLoading(true);
    setProgressVal(0);
    setProgressStatus(tr('AI đang đọc yêu cầu và lập dàn ý...'));
    setShowProgress(true);
    let intervalId = null;
    try {
      const taskId = await projectService.planOutline({
        prompt: form.prompt.trim(),
        fileUrl: uploadedFileData?.fileUrl || null,
        fileName: uploadedFileData?.fileName || null,
        sourceDocId: uploadedFileData?.sourceDocId || null,
        presentationMode: deckMode,
      });
      intervalId = setInterval(async () => {
        try {
          const res = await projectService.getOutline(taskId);
          setProgressVal(Math.min(95, res.progress || 0));
          if (res.status === 'completed') {
            clearInterval(intervalId);
            setPollingIntervalId(null);
            setShowProgress(false);
            setLoading(false);
            const slides = (res.outline || []).map((slide) => ({
              key: nextOutlineKey(),
              source_index: slide.source_index,
              title: slide.title || '',
              purpose: slide.purpose || '',
              role: slide.role || '',
            }));
            setOutlineDraft({ taskId, slides });
          } else if (res.status === 'error' || res.status === 'failed' || res.status === 'cancelled') {
            clearInterval(intervalId);
            setPollingIntervalId(null);
            setShowProgress(false);
            setLoading(false);
            setGenError(explainGenerationError(res.errorMessage));
          }
        } catch (pollErr) {
          console.error('Lỗi khi kiểm tra dàn ý:', pollErr);
        }
      }, 1500);
      setPollingIntervalId(intervalId);
    } catch (err) {
      if (intervalId) clearInterval(intervalId);
      setGenError(explainGenerationError(err.message, { status: err.status }));
      setShowProgress(false);
      setLoading(false);
    }
  };

  const handleSubmit = () => (reviewOutline ? handlePlanOutline() : handleCreate());

  // Editing the outline under review. The cover and the closing slide stay first and last.
  const updateOutlineSlide = (index, field, value) => setOutlineDraft((draft) => ({
    ...draft,
    slides: draft.slides.map((slide, i) => (i === index ? { ...slide, [field]: value } : slide)),
  }));
  const moveOutlineSlide = (index, step) => setOutlineDraft((draft) => {
    const target = index + step;
    if (index <= 0 || index >= draft.slides.length - 1 || target <= 0 || target >= draft.slides.length - 1) return draft;
    const slides = [...draft.slides];
    [slides[index], slides[target]] = [slides[target], slides[index]];
    return { ...draft, slides };
  });
  const dropOutlineSlide = () => {
    const { from, gap } = outlineDrag;
    if (from != null && gap != null) {
      setOutlineDraft((draft) => ({ ...draft, slides: moveOutlineSlideTo(draft.slides, from, gap) }));
    }
    setOutlineDrag({ armed: null, from: null, gap: null });
  };
  const outlineDragOver = (event, index) => {
    if (outlineDrag.from == null) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
    const rect = event.currentTarget.getBoundingClientRect();
    const below = event.clientY > rect.top + rect.height / 2;
    const last = outlineDraft.slides.length - 1;
    const gap = Math.max(1, Math.min(last, below ? index + 1 : index));
    if (gap !== outlineDrag.gap) setOutlineDrag((drag) => ({ ...drag, gap }));
  };
  const removeOutlineSlide = (index) => setOutlineDraft((draft) => ({
    ...draft,
    slides: draft.slides.filter((_, i) => i !== index || i === 0 || i === draft.slides.length - 1),
  }));
  const addOutlineSlide = () => setOutlineDraft((draft) => {
    const slides = [...draft.slides];
    slides.splice(slides.length - 1, 0, { key: nextOutlineKey(), source_index: null, title: '', purpose: '', role: '' });
    return { ...draft, slides };
  });
  const outlineReady = Boolean(outlineDraft?.slides?.length >= 2)
    && outlineDraft.slides.every((slide) => slide.title.trim());

  const handleApproveOutline = () => {
    if (!outlineReady) {
      addToast(tr('Slide nào cũng cần có tiêu đề'), 'error');
      return;
    }
    const reviewed = {
      taskId: outlineDraft.taskId,
      slides: outlineDraft.slides.map(({ source_index, title, purpose }) => ({
        source_index: Number.isInteger(source_index) ? source_index : null,
        title: title.trim(),
        purpose: purpose.trim(),
      })),
    };
    setOutlineDraft(null);
    handleCreate(reviewed);
  };

  // Create project
  const handleCreate = async (reviewedOutline = null) => {
    if (!promptQuality.valid) {
      addToast(promptQuality.message, 'error');
      return;
    }

    let intervalId = null;
    setGenError(null);
    setProgressKind('deck');
    setPreview(null);
    setPreviewRevealed(false);
    setDrawingImages(false);

    try {
      setLoading(true);
      setProgressVal(0);
      setProgressStatus(tr('Đang chuẩn bị bài trình chiếu...'));
      setShowProgress(true);
      const promptText = form.prompt.trim();

      const project = await projectService.create(
        promptText,
        // Every prompt gets its own template, derived from the subject, unless the user picked one.
        templateId || makeThemeCode(promptText),
        promptText,
        uploadedFileData?.fileUrl || null,
        uploadedFileData?.fileName || null,
        uploadedFileData?.fileSize || null,
        uploadedFileData?.sourceDocId || null,
        false,
        deckMode,
        reviewedOutline,
      );
      
      addProject(project);
      // The keyword-based template is applied at once; the AI's design for the same subject
      // replaces it in the background (the slides are still being generated meanwhile).
      if (!templateId) projectService.themeBrief(promptText).then((brief) => {
        if (!brief) return null;
        const code = codeFromBrief(brief, promptText);
        return projectService.update(project.id, { templateId: code }).then(() => {
          updateProject(project.id, { templateId: code });
        });
      }).catch(() => {});
      setCurrentProjectId(project.id);
      setProgressVal(0);
      setProgressStatus(tr('Đang bắt đầu tạo slide...'));
      setShowProgress(true);

      // Bắt đầu vòng lặp check status mỗi 1.5 giây
      intervalId = setInterval(async () => {
        try {
          const res = await projectService.getProgress(project.id);
          const pct = res.progress || 0;
          const status = res.aiStatus || 'processing';
          
          setProgressVal(pct);
          setDrawingImages(Boolean(res.result?.images));
          setProgressStatus(getProgressMessage(pct, status, Boolean(res.result?.images)));
          const previewSlides = res.result?.preview?.slides;
          if (Array.isArray(previewSlides) && previewSlides.length) {
            setPreview({ stage: res.result.preview.stage, slides: previewSlides });
          }

          if (res.projectStatus === 1) {
            clearInterval(intervalId);
            setPollingIntervalId(null);
            updateProject(project.id, { status: 1 });
            addToast('🎉 Tạo slide thành công!', 'success');
            // The blurred draft comes into focus for a moment before the finished deck opens.
            setPreviewRevealed(true);
            setTimeout(() => {
              setShowProgress(false);
              setLoading(false);
              navigate(`/editor/${project.id}`);
            }, 700);
          } else if (status === 'failed' || status === 'error' || res.projectStatus === 2) {
            clearInterval(intervalId);
            setPollingIntervalId(null);
            setShowProgress(false);
            setLoading(false);
            setGenError(explainGenerationError(res.errorMessage));
          } else if (status === 'cancelled') {
            clearInterval(intervalId);
            setPollingIntervalId(null);
            setShowProgress(false);
            setLoading(false);
            addToast('Tác vụ tạo slide đã bị hủy', 'info');
          }
        } catch (pollErr) {
          console.error('Lỗi khi kiểm tra tiến độ:', pollErr);
          // Không ngắt vòng lặp, để nó thử lại lần tiếp theo
        }
      }, 1500);

      setPollingIntervalId(intervalId);

    } catch (err) {
      setGenError(explainGenerationError(err.message, { status: err.status }));
      setShowProgress(false);
      setLoading(false);
    }
  };

  return (
    <div className="gen2-page page-enter">
      <div className="gen2-bg" />
      <div className="gen2-header">
        <h1 className="gen2-title">
          <Sparkles size={26} className="gen2-title-icon" /> {tr('Tạo slide với AI')}
        </h1>
        <p className="gen2-desc">{tr('Nhập chủ đề, AI sẽ tạo slide thuyết trình cho bạn')}</p>
      </div>
      <div className="gen2-workspace">
        <aside className="gen2-context-panel gen2-recent-panel" aria-labelledby="gen-recent-title">
          <div className="gen2-context-heading">
            <div className="gen2-context-title-wrap">
              <Clock3 size={17} />
              <h2 id="gen-recent-title">{tr('Bài gần đây')}</h2>
            </div>
            <Link to="/dashboard" className="gen2-context-link" title={tr('Xem dashboard')} aria-label={tr('Xem dashboard')}>
              <ArrowUpRight size={16} />
            </Link>
          </div>

          {recentLoading ? (
            <div className="gen2-recent-list" aria-label={tr('Đang tải projects...')}>
              {[0, 1, 2].map((item) => <div className="gen2-recent-skeleton" key={item} />)}
            </div>
          ) : recentProjects.length ? (
            <div className="gen2-recent-list">
              {recentProjects.map((project) => (
                <Link
                  to={`/editor/${project.id}`}
                  className="gen2-recent-item"
                  key={project.id}
                  title={project.name || project.title}
                >
                  <span className="gen2-recent-icon"><Presentation size={16} /></span>
                  <span className="gen2-recent-copy">
                    <strong>{project.name || project.title || tr('Bài thuyết trình')}</strong>
                    <small>{formatRecentDate(project.createdAt) || tr('Vừa tạo')}</small>
                  </span>
                  <ChevronRight size={15} className="gen2-recent-arrow" />
                </Link>
              ))}
            </div>
          ) : (
            <div className="gen2-recent-empty">
              <Presentation size={20} />
              <span>{tr('Chưa có bài gần đây')}</span>
            </div>
          )}

          <Link to="/dashboard" className="gen2-recent-all">
            {tr('Xem tất cả bài trình chiếu')} <ChevronRight size={14} />
          </Link>

          <div className="gen2-tips">
            <h3><Lightbulb size={15} /> {tr('Mẹo viết yêu cầu')}</h3>
            <ul>
              <li>{tr('Nêu rõ đối tượng người nghe và mục tiêu bài.')}</li>
              <li>{tr('Liệt kê các ý chính cần có, theo thứ tự.')}</li>
              <li>{tr('Đính kèm tài liệu để AI bám sát nội dung gốc.')}</li>
            </ul>
          </div>
        </aside>

        <main className="gen2-main-column">
          <div className="gen2-form-card">
          {/* Prompt */}
          <div className="gen2-field">
            <label className="gen2-label"><PenLine size={15} /> {tr('Chủ đề thuyết trình')}</label>
            <textarea
              id="gen-prompt"
              className="input gen2-textarea"
              rows={4}
              placeholder={tr('Ví dụ: Giới thiệu về Trí Tuệ Nhân Tạo và ứng dụng trong giáo dục hiện đại...')}
              value={form.prompt}
              onChange={(e) => { setForm({ ...form, prompt: e.target.value }); if (genError) setGenError(null); }}
              disabled={loading || uploading}
            />
            {genError ? (
              <div className="gen2-prompt-quality error" role="alert">
                <AlertCircle size={16} aria-hidden="true" />
                <div>
                  <strong>{genError.title}</strong>
                  <span>{genError.detail}</span>
                  {genError.action && (
                    <div className="gen2-error-actions">
                      {genError.action === 'upgrade' && (
                        <button type="button" className="gen2-error-btn primary" onClick={() => navigate('/pricing')}>{tr('Nâng cấp gói')}</button>
                      )}
                      {genError.action === 'retry' && (
                        <button type="button" className="gen2-error-btn primary" onClick={handleSubmit} disabled={loading}>{tr('Thử lại')}</button>
                      )}
                      <button type="button" className="gen2-error-btn" onClick={() => setGenError(null)}>{tr('Đóng')}</button>
                    </div>
                  )}
                </div>
              </div>
            ) : (
              <div className={`gen2-prompt-quality ${promptQuality.level}`} role="status">
                {promptQuality.valid
                  ? <CheckCircle2 size={16} aria-hidden="true" />
                  : <AlertCircle size={16} aria-hidden="true" />}
                <div>
                  <strong>{promptQuality.label}</strong>
                  <span>{promptQuality.message}</span>
                </div>
              </div>
            )}
            <div className="gen2-suggestions">
              {PROMPT_SUGGESTIONS.map((suggestion) => (
                <button
                  key={suggestion.label}
                  className="chip"
                  type="button"
                  onClick={() => setForm({ ...form, prompt: tr(suggestion.prompt) })}
                  disabled={loading || uploading}
                >
                  {tr(suggestion.label)}
                </button>
              ))}
            </div>
          </div>

          {/* Kind of deck */}
          <div className="gen2-field">
            <label className="gen2-label"><Shapes size={15} /> {tr('Loại bài')}</label>
            <div className="gen2-mode-grid" role="radiogroup" aria-label={tr('Loại bài')}>
              {DECK_MODES.map(({ value, label, hint, icon: Icon }) => (
                <button
                  key={value}
                  type="button"
                  role="radio"
                  aria-checked={deckMode === value}
                  className={`gen2-count-btn gen2-mode-btn${deckMode === value ? ' active' : ''}`}
                  onClick={() => setDeckMode(value)}
                  disabled={loading || uploading}
                >
                  <Icon size={18} aria-hidden="true" />
                  <b>{tr(label)}</b>
                  <span>{tr(hint)}</span>
                </button>
              ))}
            </div>
          </div>

          {/* File Upload Zone */}
          <div className="gen2-field">
            <div className="gen2-source-heading">
              <label className="gen2-label"><FolderOpen size={15} /> {tr('Tài liệu nguồn (PDF / DOCX)')}</label>
              <button
                type="button"
                className="gen2-library-trigger"
                onClick={handleOpenLibrary}
                disabled={loading || uploading}
              >
                <Library size={16} />
                {tr('Chọn tài liệu đã tải lên')}
              </button>
            </div>
            {!file ? (
              <div className={`gen2-upload-zone ${uploading ? 'disabled' : ''}`}>
                <input
                  type="file"
                  id="file-upload"
                  className="gen2-file-input"
                  accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                  onChange={handleFileChange}
                  disabled={loading || uploading}
                />
                <label htmlFor="file-upload" className="gen2-upload-label">
                  <UploadCloud size={32} className="gen2-upload-icon" style={{ marginBottom: 8 }} />
                  <span>{tr('Kéo thả tệp tin hoặc nhấp vào đây để tải lên')}</span>
                  <span className="gen2-upload-hint">{tr('Định dạng hỗ trợ: PDF, DOCX (Tối đa 50MB)')}</span>
                </label>
              </div>
            ) : (
              <div className="gen2-uploaded-file">
                <div className="gen2-uf-info">
                  <FileText size={20} className="gen2-file-icon" />
                  <div className="gen2-uf-details">
                    <span className="gen2-uf-name">{file.name}</span>
                    <span className="gen2-uf-size">{formatFileSize(file.size)}</span>
                  </div>
                </div>
                {uploading ? (
                  <Loader2 size={16} className="spin" />
                ) : (
                  <button type="button" className="gen2-remove-file-btn" onClick={handleRemoveFile} disabled={loading}>
                    <X size={16} />
                  </button>
                )}
              </div>
            )}
          </div>

          <div className={`gen2-review-toggle${reviewOutline ? ' is-on' : ''}`}>
            <ListChecks size={18} className="gen2-review-icon" aria-hidden="true" />
            <span className="gen2-review-text" id="gen-review-label">
              <strong>{tr('Xem và sửa dàn ý trước khi tạo slide')}</strong>
              <small>{reviewOutline ? tr('Bạn duyệt dàn ý, rồi AI mới viết slide') : tr('AI viết thẳng toàn bộ bài')}</small>
            </span>
            <button
              type="button"
              role="switch"
              aria-checked={reviewOutline}
              aria-labelledby="gen-review-label"
              className={`gen2-switch${reviewOutline ? ' on' : ''}`}
              onClick={() => setReviewOutline((value) => !value)}
              disabled={loading}
            />
          </div>

          <button
            id="create-btn"
            className="btn btn-primary btn-lg gen2-submit"
            onClick={handleSubmit}
            disabled={loading || uploading || !promptQuality.valid}
          >
            {loading && !showProgress ? (
              <>
                <Loader2 size={18} className="spin" /> {tr('Đang chuẩn bị bài trình chiếu...')}
              </>
            ) : reviewOutline ? (
              <>
                <ListChecks size={18} /> {tr('Lập dàn ý')} <ChevronRight size={18} />
              </>
            ) : (
              <>
                <Sparkles size={18} /> {tr('Tạo slide ngay')} <ChevronRight size={18} />
              </>
            )}
          </button>
          </div>
        </main>

        <aside className="gen2-context-panel gen2-template-panel" aria-labelledby="gen-template-title">
          <div className="gen2-context-heading">
            <div className="gen2-context-title-wrap">
              <Palette size={17} />
              <h2 id="gen-template-title">Template</h2>
            </div>
            <Link to="/templates" className="gen2-context-link" title={tr('Thư viện template')} aria-label={tr('Thư viện template')}>
              <ArrowUpRight size={16} />
            </Link>
          </div>

          <div className="gen2-cover-preview-wrap">
            <TemplatePreview
              className="gen2-cover-preview"
              theme={previewTheme}
              title={previewTitle}
              fallback={selectedTemplate?.preview || selectedTemplate?.backgroundColor || '#ffffff'}
            />
            <div className="gen2-cover-caption">
              <strong title={selectedTemplate?.name || undefined}>{selectedTemplate?.name || tr('Tự động theo chủ đề')}</strong>
              <span>{selectedTemplate ? tr('Bìa xem trước') : tr('Màu theo chủ đề')}</span>
            </div>
          </div>

          <div className="gen2-tpl-grid" ref={templateGridRef} role="radiogroup" aria-label={tr('Chọn template')}>
            <button
              type="button"
              role="radio"
              aria-checked={!templateId}
              className={`gen2-tpl-tile${templateId ? '' : ' selected'}`}
              onClick={() => setTemplateId(null)}
              disabled={loading}
              title={tr('Tự động theo chủ đề')}
            >
              <TemplatePreview theme={autoThemeCode} title={sampleTitle} />
              <span className="gen2-tpl-name"><Sparkles size={11} /> {tr('Tự động')}</span>
              {!templateId && <span className="gen2-tpl-check"><Check size={11} /></span>}
            </button>
            {templateTiles.map((tile) => (
              <div key={tile.id} className={`gen2-tpl-tile-wrap${templateId === tile.id ? ' selected' : ''}`}>
                <button
                  type="button"
                  role="radio"
                  aria-checked={templateId === tile.id}
                  className={`gen2-tpl-tile${templateId === tile.id ? ' selected' : ''}`}
                  onClick={() => setTemplateId(tile.id)}
                  disabled={loading}
                  title={tile.name}
                >
                  <TemplatePreview theme={tile.id} title={sampleTitle} fallback={tile.fallback} />
                  <span className="gen2-tpl-name">{tile.name}</span>
                  {templateId === tile.id && <span className="gen2-tpl-check"><Check size={11} /></span>}
                </button>
                {tile.custom && (
                  <button
                    type="button"
                    className="gen2-tpl-del"
                    onClick={() => handleTemplateDelete(tile.custom)}
                    disabled={loading}
                    title={tr('Xóa template')}
                    aria-label={`${tr('Xóa template')} ${tile.name}`}
                  >
                    <X size={12} />
                  </button>
                )}
              </div>
            ))}
          </div>

          <label className={`gen2-tpl-upload${templateUploading || loading ? ' disabled' : ''}`}>
            {templateUploading ? <Loader2 size={14} className="spin" /> : <UploadCloud size={14} />}
            {templateUploading ? tr('Đang phân tích...') : tr('Upload template PPTX')}
            <input type="file" accept=".pptx,.potx" hidden onChange={handleTemplateUpload} disabled={templateUploading || loading} />
          </label>

          <div className="gen2-setup-summary">
            <div className="gen2-summary-row">
              <span>{tr('Tài liệu nguồn')}</span>
              <strong title={uploadedFileData?.fileName || undefined}>
                {uploadedFileData?.fileName || tr('Chưa chọn')}
              </strong>
            </div>
            <div className="gen2-summary-row">
              <span>{tr('Template')}</span>
              <strong title={selectedTemplate?.name || undefined}>
                {selectedTemplate?.name || tr('Tự động theo chủ đề')}
              </strong>
            </div>
          </div>
        </aside>
      </div>

      {/* Progress Loading Glassmorphism Modal */}
      {showProgress && (
        <div className="gen2-progress-overlay">
          <div className="gen2-progress-modal">
            <div className="gen2-progress-header">
              <Sparkles size={32} className="gen2-progress-sparkle spin-slow" />
              <h3>{progressKind === 'outline' ? tr('Đang lập dàn ý') : tr('Đang tạo bài trình chiếu')}</h3>
            </div>
            
            <div className="gen2-progress-circle-container">
              <div className="gen2-progress-circle" style={{ '--pct': progressVal }}>
                <span className="gen2-progress-percent">{progressVal}%</span>
              </div>
            </div>
            
            <div className="gen2-progress-bar-wrapper">
              <div className="gen2-progress-bar-bg">
                <div className="gen2-progress-bar-fill" style={{ width: `${progressVal}%` }}></div>
              </div>
            </div>
            
            <p className="gen2-progress-status">{progressStatus}</p>

            <div className="gen2-preview">
              {progressKind === 'deck' && <GenerationSteps pct={progressVal} drawingImages={drawingImages} />}
              <GenerationPreview
                preview={progressKind === 'deck' ? preview : null}
                revealed={previewRevealed}
                placeholders={progressKind === 'deck' ? 10 : 6}
              />
            </div>

            <div className="gen2-progress-actions">
              {progressKind === 'deck' && (
                <button
                  type="button"
                  className="btn gen2-progress-track"
                  onClick={handleTrackOnDashboard}
                >
                  <LayoutDashboard size={16} />
                  {tr('Theo dõi ở Dashboard')}
                </button>
              )}
              <button
                type="button"
                className="btn gen2-progress-cancel"
                onClick={handleCancel}
              >
                {tr('Hủy tác vụ')}
              </button>
            </div>
          </div>
        </div>
      )}

      {outlineDraft && (
        <div className="gen2-outline-overlay" role="presentation">
          <div className="gen2-outline-dialog" role="dialog" aria-modal="true" aria-labelledby="outline-title">
            <div className="gen2-outline-head">
              <h2 id="outline-title">{tr('Dàn ý bài trình chiếu')}</h2>
              <p>{tr('Sửa tiêu đề và nội dung chính, thêm, xóa hoặc kéo ⋮⋮ để đổi thứ tự slide. AI sẽ viết từng slide đúng theo dàn ý này.')}</p>
            </div>
            <div className="gen2-outline-list">
              {outlineDraft.slides.map((slide, index) => {
                const fixed = index === 0 || index === outlineDraft.slides.length - 1;
                const roleLabel = index === 0 ? 'Bìa' : OUTLINE_ROLE_LABELS[slide.role];
                const dragging = outlineDrag.from === index;
                const showGap = outlineDrag.from != null
                  && outlineDrag.gap !== outlineDrag.from && outlineDrag.gap !== outlineDrag.from + 1;
                const lineAbove = showGap && outlineDrag.gap === index;
                const lineBelow = showGap && outlineDrag.gap === index + 1 && index === outlineDraft.slides.length - 2;
                return (
                  <div
                    key={slide.key}
                    className={`outline-item${fixed ? ' fixed' : ''}${dragging ? ' is-dragging' : ''}${lineAbove ? ' drop-above' : ''}${lineBelow ? ' drop-below' : ''}`}
                    draggable={!fixed && outlineDrag.armed === index}
                    onDragStart={(event) => {
                      event.dataTransfer.effectAllowed = 'move';
                      event.dataTransfer.setData('text/plain', String(index));
                      setOutlineDrag({ armed: index, from: index, gap: null });
                    }}
                    onDragOver={(event) => outlineDragOver(event, index)}
                    onDrop={(event) => { event.preventDefault(); dropOutlineSlide(); }}
                    onDragEnd={() => setOutlineDrag({ armed: null, from: null, gap: null })}
                  >
                    {fixed ? (
                      <span className="outline-grip is-fixed" aria-hidden="true" />
                    ) : (
                      <span
                        className="outline-grip"
                        title={tr('Kéo để đổi vị trí')}
                        aria-hidden="true"
                        onPointerDown={() => setOutlineDrag((drag) => ({ ...drag, armed: index }))}
                        onPointerUp={() => setOutlineDrag((drag) => (drag.from == null ? { ...drag, armed: null } : drag))}
                      >
                        <GripVertical size={16} />
                      </span>
                    )}
                    <span className="outline-num">{index + 1}</span>
                    <div className="outline-fields">
                      <div className="outline-title-row">
                        <input
                          className="outline-title-input"
                          value={slide.title}
                          onChange={(event) => updateOutlineSlide(index, 'title', event.target.value)}
                          placeholder={tr('Tiêu đề slide')}
                          maxLength={200}
                          aria-label={`${tr('Tiêu đề slide')} ${index + 1}`}
                        />
                        {roleLabel && <span className="outline-role">{tr(roleLabel)}</span>}
                      </div>
                      <textarea
                        className="outline-purpose-input"
                        value={slide.purpose}
                        onChange={(event) => updateOutlineSlide(index, 'purpose', event.target.value)}
                        placeholder={tr('Slide này trình bày gì')}
                        maxLength={600}
                        rows={2}
                        aria-label={`${tr('Nội dung chính của slide')} ${index + 1}`}
                      />
                    </div>
                    <div className="outline-actions">
                      <button type="button" className="outline-action-btn" onClick={() => moveOutlineSlide(index, -1)}
                        disabled={fixed || index <= 1} title={tr('Đưa lên')} aria-label={tr('Đưa lên')}>
                        <ArrowUp size={14} />
                      </button>
                      <button type="button" className="outline-action-btn" onClick={() => moveOutlineSlide(index, 1)}
                        disabled={fixed || index >= outlineDraft.slides.length - 2} title={tr('Đưa xuống')} aria-label={tr('Đưa xuống')}>
                        <ArrowDown size={14} />
                      </button>
                      <button type="button" className="outline-action-btn del" onClick={() => removeOutlineSlide(index)}
                        disabled={fixed} title={tr('Xóa slide')} aria-label={tr('Xóa slide')}>
                        <Trash2 size={14} />
                      </button>
                    </div>
                  </div>
                );
              })}
              <button type="button" className="gen2-add-slide" onClick={addOutlineSlide} disabled={outlineDraft.slides.length >= 40}>
                <Plus size={15} /> {tr('Thêm slide')}
              </button>
            </div>
            <div className="gen2-outline-foot">
              <span className="gen2-outline-count">{outlineDraft.slides.length} {tr('slide')}</span>
              <div className="gen2-outline-buttons">
                <button type="button" className="btn btn-secondary" onClick={() => setOutlineDraft(null)}>
                  {tr('Quay lại')}
                </button>
                <button type="button" className="btn btn-primary" onClick={handleApproveOutline} disabled={!outlineReady}>
                  <Sparkles size={16} /> {tr('Tạo slide theo dàn ý')}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {libraryOpen && (
        <div
          className="gen2-library-overlay"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setLibraryOpen(false);
          }}
        >
          <div className="gen2-library-dialog" role="dialog" aria-modal="true" aria-labelledby="library-title">
            <div className="gen2-library-header">
              <div>
                <h2 id="library-title">{tr('Tài liệu đã tải lên')}</h2>
                <p>{tr('Chọn một tài liệu để sử dụng lại, không cần tải lên lần nữa.')}</p>
              </div>
              <button type="button" className="gen2-library-close" onClick={() => setLibraryOpen(false)} title={tr('Đóng')}>
                <X size={18} />
              </button>
            </div>
            <div className="gen2-library-search">
              <Search size={17} />
              <input
                autoFocus
                value={librarySearch}
                onChange={(event) => setLibrarySearch(event.target.value)}
                placeholder={tr('Tìm theo tên tài liệu')}
              />
            </div>
            <div className="gen2-library-list">
              {libraryLoading ? (
                <div className="gen2-library-state"><Loader2 size={22} className="spin" /> {tr('Đang tải tài liệu...')}</div>
              ) : visibleLibraryDocuments.length === 0 ? (
                <div className="gen2-library-state">{tr('Không tìm thấy tài liệu phù hợp.')}</div>
              ) : (
                visibleLibraryDocuments.map((doc) => (
                  <button
                    type="button"
                    className="gen2-library-item"
                    key={doc.id}
                    onClick={() => handleSelectLibraryDocument(doc)}
                  >
                    <span className="gen2-library-file-icon"><FileText size={19} /></span>
                    <span className="gen2-library-file-info">
                      <strong title={doc.fileName}>{doc.fileName}</strong>
                      <small>{formatFileSize(doc.fileSize)}</small>
                    </span>
                    <ChevronRight size={17} />
                  </button>
                ))
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
