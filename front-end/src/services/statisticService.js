import apiClient from './apiClient';

// Bóc lớp bọc {code, message, data} của backend: lỗi thì ném Error có thông báo, thành công thì trả phần data.
const normalizeApiResponse = (response) => {
  if (!response) {
    throw new Error('Không nhận được phản hồi từ máy chủ');
  }

  if (response.code && response.code !== 200 && response.code !== 1000) {
    throw new Error(response.message || 'Yêu cầu thất bại');
  }

  return typeof response.data !== 'undefined' ? response.data : response;
};

export const statisticService = {
  // Thống kê cá nhân của người đang đăng nhập; ngày dạng yyyy-MM-dd
  async getMyDashboard(startDate, endDate) {
    const response = await apiClient.get('/statistic/dashboard/me', {
      params: { startDate, endDate }
    });
    return normalizeApiResponse(response.data);
  }
};
