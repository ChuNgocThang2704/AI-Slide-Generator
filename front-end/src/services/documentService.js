import apiClient from './apiClient';

// Bóc lớp bọc {code, message, data} của backend: lỗi thì ném Error có thông báo, thành công thì trả phần data.
const normalizeApiResponse = (response) => {
  if (!response) {
    throw new Error('Không nhận được phản hồi từ máy chủ');
  }

  if (response.code && response.code !== 200) {
    throw new Error(response.message || 'Yêu cầu thất bại');
  }

  if (typeof response.data !== 'undefined') {
    return response.data;
  }

  return response;
};

// ─────────────────────────────────────────────
// PROJECT SERVICE
// ─────────────────────────────────────────────
export const projectService = {
  // Tạo project mới
  async create(
    title,
    templateId = 'soft-blue',
    prompt = '',
    fileUrl = null,
    fileName = null,
    fileSize = null,
    sourceDocId = null,
    presentationMode = 'auto',
    // Writes the deck from the outline the user reviewed (see planOutline) instead of planning a new one.
    reviewedOutline = null
  ) {
    const response = await apiClient.post('/document/projects', {
      prompt: prompt || title,
      templateId,
      presentationMode,
      sourceDocId,
      fileUrl: sourceDocId ? null : fileUrl,
      fileName: sourceDocId ? null : fileName,
      fileSize: sourceDocId ? null : fileSize,
      outlineTaskId: reviewedOutline?.taskId || null,
      outline: reviewedOutline?.slides || null,
    });
    return normalizeApiResponse(response.data);
  },

  // Bước 1 khi duyệt dàn ý: AI chỉ lập dàn ý, chưa viết slide. Trả về taskId để hỏi kết quả bằng getOutline.
  async planOutline({ prompt, fileUrl = null, fileName = null, sourceDocId = null, presentationMode = 'auto' }) {
    const response = await apiClient.post('/document/outline', {
      prompt,
      presentationMode,
      sourceDocId,
      fileUrl: sourceDocId ? null : fileUrl,
      fileName: sourceDocId ? null : fileName,
    });
    return normalizeApiResponse(response.data)?.taskId;
  },

  // Tiến độ lập dàn ý: { status, progress, outline: [{source_index, title, purpose, role, layout}], errorMessage }.
  async getOutline(taskId) {
    const response = await apiClient.get(`/document/outline/${taskId}`);
    return normalizeApiResponse(response.data);
  },

  // AI sửa dàn ý đang duyệt theo yêu cầu của người dùng. `slides` là dàn ý đang hiển thị (gồm cả chỗ đã sửa tay):
  // [{source_index, title, purpose}]. Trả về { outline: [...], deckTitle }; lỗi thì dàn ý đang có giữ nguyên.
  async reviseOutline(taskId, slides, instruction) {
    const response = await apiClient.post(`/document/outline/${taskId}/revise`, { instruction, outline: slides });
    return normalizeApiResponse(response.data);
  },

  // Creates a project straight from an already-parsed file (see templateService.importSlides),
  // with no AI generation step — its slides are filled right after via syncSlidePages.
  async createImported(name, templateId) {
    const response = await apiClient.post('/document/projects/import', { name, templateId });
    return normalizeApiResponse(response.data);
  },

  // AI đọc chủ đề và đề xuất màu sắc, phong cách cho template; null nếu AI không phản hồi.
  async themeBrief(subject) {
    try {
      const response = await apiClient.post('/document/theme-brief', { subject }, { timeout: 35000 });
      const data = normalizeApiResponse(response.data);
      return data?.ok ? data.brief : null;
    } catch {
      return null;
    }
  },

  // Lấy danh sách projects của user
  // `status` (all|processing|completed|failed) và `sort` ("trường:asc|desc") được lọc/sắp xếp ở server
  // để áp dụng cho cả danh sách chứ không chỉ trang đang xem.
  async getAll(page = 0, size = 10, search = '', { status = 'all', sort = '' } = {}) {
    const [sortBy, sortDirection] = String(sort || '').split(':');
    const params = { page, size, search };
    if (status && status !== 'all') params.status = status;
    if (sortBy) {
      params.sortBy = sortBy;
      params.sortDirection = sortDirection || 'asc';
    }
    const response = await apiClient.get('/document/projects', { params });
    return normalizeApiResponse(response.data);
  },

  // Lấy chi tiết project
  async getById(id) {
    const response = await apiClient.get(`/document/projects/${id}`);
    return normalizeApiResponse(response.data);
  },

  // Cập nhật project
  async update(id, updates) {
    const response = await apiClient.post(`/document/projects/${id}`, updates);
    return normalizeApiResponse(response.data);
  },

  // Xóa nhiều projects
  async deleteMultiple(ids) {
    const response = await apiClient.delete('/document/projects', {
      data: ids,
    });
    return normalizeApiResponse(response.data);
  },

  // Lấy tất cả slide pages của project
  async getSlidePages(projectId) {
    const response = await apiClient.get(`/document/projects/${projectId}/pages`);
    return normalizeApiResponse(response.data);
  },

  async getProjectImage(projectId, url) {
    const response = await apiClient.get(`/document/projects/${projectId}/image-proxy`, {
      params: { url },
      responseType: 'blob',
    });
    return response.data;
  },

  // Cập nhật 1 slide page
  async updateSlidePage(projectId, pageId, updates) {
    const response = await apiClient.post(
      `/document/projects/${projectId}/pages/${pageId}`,
      updates
    );
    return normalizeApiResponse(response.data);
  },

  // Sync batch slide pages (cập nhật nhiều slides cùng lúc)
  async syncSlidePages(projectId, pageUpdates) {
    const response = await apiClient.post(
      `/document/projects/${projectId}/pages/sync`,
      pageUpdates
    );
    return normalizeApiResponse(response.data);
  },

  // Lấy AI task logs của project
  async getTaskLogs(projectId) {
    const response = await apiClient.get(`/document/projects/${projectId}/task-logs`);
    return normalizeApiResponse(response.data);
  },

  // Lấy tiến độ xử lý của project
  async getProgress(id) {
    const response = await apiClient.get(`/document/projects/${id}/progress`);
    return normalizeApiResponse(response.data);
  },

  // Hủy tác vụ sinh slide
  async cancel(id) {
    const response = await apiClient.post(`/document/projects/${id}/cancel`);
    return normalizeApiResponse(response.data);
  },

  // Chỉnh sửa slide bằng ngôn ngữ tự nhiên (AI Revise)
  async revise(projectId, payload) {
    const response = await apiClient.post(`/document/projects/${projectId}/revise`, payload);
    return normalizeApiResponse(response.data);
  },
};

// ─────────────────────────────────────────────
// SOURCE DOCUMENT SERVICE
// ─────────────────────────────────────────────
export const documentService = {
  // Upload file
  async upload(file, onProgress) {
    const formData = new FormData();
    formData.append('file', file);

    const response = await apiClient.post(
      '/document/source-documents/upload',
      formData,
      {
        headers: {
          'Content-Type': 'multipart/form-data',
        },
        onUploadProgress: onProgress ? (event) => {
          const total = Number(event.total) || file.size || 1;
          onProgress(Math.min(100, Math.round((event.loaded / total) * 100)));
        } : undefined,
      }
    );
    return normalizeApiResponse(response.data);
  },

  // Lấy danh sách documents của user
  async getAll(page = 0, size = 10, search = '', sortBy = 'createdAt', sortDirection = 'desc') {
    const response = await apiClient.get('/document/source-documents', {
      params: { page, size, search, sortBy, sortDirection },
    });
    return normalizeApiResponse(response.data);
  },

  // Lấy chi tiết document
  async getById(id) {
    const response = await apiClient.get(`/document/source-documents/${id}`);
    return normalizeApiResponse(response.data);
  },

  // Lấy presigned URL để xem file (S3)
  async getViewUrl(id) {
    const response = await apiClient.get(`/document/source-documents/${id}/view`);
    return normalizeApiResponse(response.data);
  },

  async getViewUrlByStorageUrl(url) {
    const response = await apiClient.get('/document/source-documents/view-url', {
      params: { url },
    });
    return normalizeApiResponse(response.data);
  },

  // Xóa nhiều documents
  async deleteMultiple(ids) {
    const response = await apiClient.delete('/document/source-documents', {
      data: ids,
    });
    return normalizeApiResponse(response.data);
  },
};
