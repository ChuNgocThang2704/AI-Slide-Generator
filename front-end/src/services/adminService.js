import apiClient from './apiClient';

// Bóc lớp bọc {code, message, data} của backend: lỗi thì ném Error có thông báo, thành công thì trả phần data.
const normalizeApiResponse = (response) => {
  if (!response) {
    throw new Error('Không nhận được phản hồi từ máy chủ');
  }

  // Accept code 200 or 1000 as success (Spring Boot microservices use code 1000)
  if (response.code && response.code !== 200 && response.code !== 1000) {
    throw new Error(response.message || 'Yêu cầu thất bại');
  }

  if (typeof response.data !== 'undefined') {
    return response.data;
  }

  return response;
};

export const adminService = {
  // ── USER MANAGEMENT ──
  async getUsers({
    page = 0, size = 10, search = '', status = '', role = ''
  } = {}) {
    const response = await apiClient.get('/users', {
      params: {
        page,
        size,
        ...(search.trim() ? { search: search.trim() } : {}),
        ...(status !== '' ? { status } : {}),
        ...(role ? { role } : {})
      }
    });
    const usersPage = normalizeApiResponse(response.data);
    const users = usersPage?.items || usersPage?.content || [];
    const userIds = users.map(user => user.id).filter(Boolean);

    let packageCodes = {};
    let packageLookupSucceeded = userIds.length === 0;
    if (userIds.length > 0) {
      try {
        const packageResponse = await apiClient.post('/subscription/users/admin/package-codes', userIds);
        packageCodes = normalizeApiResponse(packageResponse.data) || {};
        packageLookupSucceeded = true;
      } catch (error) {
        console.warn('[adminService] Không thể lấy gói cước hiện tại của người dùng:', error);
      }
    }

    const enrichedUsers = users.map(user => ({
      ...user,
      // Người dùng chưa có subscription record sẽ được hệ thống cấp gói FREE khi sử dụng lần đầu.
      // Nếu lời gọi subscription-service lỗi thì giữ null để không hiển thị nhầm thành FREE.
      packageCode: packageCodes[user.id] || (packageLookupSucceeded ? 'FREE' : null)
    }));

    if (Array.isArray(usersPage?.items)) return { ...usersPage, items: enrichedUsers };
    return { ...usersPage, content: enrichedUsers };
  },

  async getUser(userId) {
    const response = await apiClient.get(`/users/admin/${userId}`);
    return normalizeApiResponse(response.data);
  },

  async createUser(payload) {
    const response = await apiClient.post('/users/admin', payload);
    return normalizeApiResponse(response.data);
  },

  async updateUser(userId, payload) {
    const response = await apiClient.put(`/users/admin/${userId}`, payload);
    return normalizeApiResponse(response.data);
  },

  async deleteUser(userId) {
    const response = await apiClient.delete(`/users/${userId}`);
    return normalizeApiResponse(response.data);
  },

  // Replaces the user's roles (admin only on the server); the change applies from their next sign-in.
  async updateUserRoles(userId, roles) {
    const response = await apiClient.post(`/users/${userId}`, { roles });
    return normalizeApiResponse(response.data);
  },

  // ── SUBSCRIPTION PACKAGE PRICES ──
  async getSubscriptionPackages() {
    const response = await apiClient.get('/subscription/packages');
    return normalizeApiResponse(response.data);
  },

  // The backend's update endpoint accepts all package fields. The admin screen
  // preserves the fixed fields and only changes the two price values.
  async updateSubscriptionPackage(packageId, payload) {
    const response = await apiClient.put(`/subscription/admin/packages/${packageId}`, payload);
    return normalizeApiResponse(response.data);
  },

  // ── STATISTIC & DASHBOARD APIS ──
  async getRevenueDashboard(startDate, endDate) {
    const response = await apiClient.get('/statistic/dashboard/revenue', {
      params: { startDate, endDate }
    });
    return normalizeApiResponse(response.data);
  },

  // report: 'revenue' | 'users'. Returns the .xlsx built by statistic-service for the same range as the dashboard.
  async exportDashboard(report, startDate, endDate) {
    const response = await apiClient.get('/statistic/dashboard/export', {
      params: { report, startDate, endDate },
      responseType: 'blob'
    });
    return response.data;
  },

  async getUsersDashboard(startDate, endDate) {
    const response = await apiClient.get('/statistic/dashboard/users', {
      params: { startDate, endDate }
    });
    return normalizeApiResponse(response.data);
  }
};
