import apiClient from './apiClient';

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
  async getUsers(page = 0, size = 10) {
    const response = await apiClient.get('/users', {
      params: { page, size }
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

  async deleteUser(userId) {
    const response = await apiClient.delete(`/users/${userId}`);
    return normalizeApiResponse(response.data);
  },

  // ── ROLE MANAGEMENT ──
  async getRoles() {
    const response = await apiClient.get('/roles');
    return normalizeApiResponse(response.data);
  },

  async createRole(roleObj) {
    const response = await apiClient.post('/roles', roleObj);
    return normalizeApiResponse(response.data);
  },

  async deleteRole(roleName) {
    const response = await apiClient.delete(`/roles/${roleName}`);
    return normalizeApiResponse(response.data);
  },

  // ── PERMISSION MANAGEMENT ──
  async getPermissions() {
    const response = await apiClient.get('/permissions');
    return normalizeApiResponse(response.data);
  },

  async createPermission(permObj) {
    const response = await apiClient.post('/permissions', permObj);
    return normalizeApiResponse(response.data);
  },

  async deletePermission(permName) {
    const response = await apiClient.delete(`/permissions/${permName}`);
    return normalizeApiResponse(response.data);
  },

  // ── STATISTIC & DASHBOARD APIS ──
  async getRevenueDashboard(startDate, endDate) {
    const response = await apiClient.get('/statistic/dashboard/revenue', {
      params: { startDate, endDate }
    });
    return normalizeApiResponse(response.data);
  },

  async getUsersDashboard(startDate, endDate) {
    const response = await apiClient.get('/statistic/dashboard/users', {
      params: { startDate, endDate }
    });
    return normalizeApiResponse(response.data);
  }
};
