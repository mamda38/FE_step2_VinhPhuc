// src/services/mapService.js
import api from './api';
import axios from 'axios';

const AREA_ENABLE_URL = 'http://10.250.178.142:6050/monitor-service/api/area_enable/set';
const CLEAR_TROLLEY_EMPTY_URL = 'http://10.250.178.142:6090/scm-service/scenario-logic/clear_trolley_empty';

/** Cấu hình GET trạng thái AI khi vào trang bản đồ — tự điền URL cho từng nhóm area */
export const AI_MODE_API = {
  getStatus: {
    area_1_2: 'http://10.250.178.142:6050/monitor-service/api/area_enable', // area_id 1 và 2 dùng chung 1 URL
    area_3: '',
    area_4: '',
  },
};

/** Cấu hình camera trên Map — fill URL cho từng nhóm area (cùng pattern AI_MODE_API) */
export const CAMERA_STATUS_API = {
  getStatus: {
    area_1_2: 'http://192.168.50.16:6050/monitor-service/api/camera_status/',
    area_3: '',
    area_4: '',
  },
  enable: {
    area_1_2: 'http://192.168.50.16:6050/monitor-service/api/enable_camera',
    area_3: '',
    area_4: '',
  },
  stream: {
    area_1_2: 'http://192.168.50.16:6050/monitor-service/api/stream_camera/',
    area_3: '',
    area_4: '',
  },
};

/**
 * @param {number|string|null} areaId
 * @returns {'area_1_2'|'area_3'|'area_4'|null}
 */
export function resolveAIApiGroup(areaId) {
  const id = Number(areaId);
  if (id === 1 || id === 2) return 'area_1_2';
  if (id === 3) return 'area_3';
  if (id === 4) return 'area_4';
  return null;
}

/**
 * @param {number|string|null} areaId
 * @returns {string|null}
 */
export function getAIStatusUrl(areaId) {
  const group = resolveAIApiGroup(areaId);
  if (!group) return null;
  const url = AI_MODE_API.getStatus[group]?.trim?.() ?? AI_MODE_API.getStatus[group];
  return url || null;
}

/**
 * @param {number|string|null} areaId
 * @param {'getStatus'|'enable'|'stream'} section
 * @returns {string|null}
 */
function getCameraApiUrl(areaId, section) {
  const group = resolveAIApiGroup(areaId);
  if (!group) return null;
  const url = CAMERA_STATUS_API[section]?.[group];
  return url?.trim?.() || null;
}

/** @param {number|string|null} areaId @returns {string|null} */
export function getCameraStatusUrl(areaId) {
  return getCameraApiUrl(areaId, 'getStatus');
}

/** @param {number|string|null} areaId @returns {string|null} */
export function getCameraEnableUrl(areaId) {
  return getCameraApiUrl(areaId, 'enable');
}

/** @param {number|string|null} areaId @returns {string|null} */
export function getCameraStreamUrl(areaId) {
  return getCameraApiUrl(areaId, 'stream');
}

/** @param {number|string|null} areaId @returns {boolean} */
export function hasCameraStatusApi(areaId) {
  return Boolean(getCameraStatusUrl(areaId));
}

/** Chuẩn hóa enable từ backend (Python True/False, string, number) */
function normalizeEnableValue(value) {
  if (value === true || value === 1) return true;
  if (value === false || value === 0) return false;
  if (typeof value === 'string') {
    const lower = value.trim().toLowerCase();
    if (lower === 'true' || lower === '1') return true;
    if (lower === 'false' || lower === '0') return false;
  }
  return null;
}

/**
 * GET trạng thái AI cho area hiện tại.
 * Response: { data: [{ area_name, enable, ... }] }
 * @returns {Promise<boolean|null>}
 */
export async function fetchAIModeStatus(areaId, areaName) {
  const url = getAIStatusUrl(areaId);
  if (!url || !areaName) return null;

  try {
    const response = await axios.get(url, {
      headers: { 'Content-Type': 'application/json' },
      timeout: 8000,
    });
    const list = response.data?.data;
    if (!Array.isArray(list)) {
      console.warn('[MapService] fetchAIModeStatus: response.data không phải mảng');
      return null;
    }
    const entry = list.find((item) => item?.area_name === areaName);
    if (!entry) {
      console.warn(`[MapService] fetchAIModeStatus: không tìm thấy area_name="${areaName}"`);
      return null;
    }
    return normalizeEnableValue(entry.enable);
  } catch (error) {
    console.error('[MapService] fetchAIModeStatus error:', error);
    return null;
  }
}

/**
 * Lưu map data lên backend
 * @param {number} area_id - ID của area
 * @param {Object} mapData - Dữ liệu map cần lưu
 * ccc
 */

export const saveMapToBackend = async (area_id, mapData) => {
  try {
    console.log(`[MapService] Đang lưu map cho area_id: ${area_id}`);
    
    const response = await api.post(`/areas/${area_id}/map`, mapData);
    
    if (response.data.success) {
      console.log(`[MapService] ✅ Map đã được lưu thành công cho area_id: ${area_id}`);
      return {
        success: true,
        data: response.data.data,
        message: response.data.message
      };
    } else {
      throw new Error(response.data.message || 'Không thể lưu map');
    }
  } catch (error) {
    console.error(`[MapService] ❌ Lỗi khi lưu map cho area_id ${area_id}:`, error);
    
    // Xử lý các loại lỗi khác nhau
    if (error.response) {
      // Lỗi từ server
      const status = error.response.status;
      const message = error.response.data?.detail || error.response.data?.message || 'Lỗi server';
      
      if (status === 404) {
        throw new Error(`Area với ID ${area_id} không tồn tại`);
      } else if (status === 401) {
        throw new Error('Bạn cần đăng nhập để lưu map');
      } else if (status === 403) {
        throw new Error('Bạn không có quyền lưu map');
      } else {
        throw new Error(`Lỗi server (${status}): ${message}`);
      }
    } else if (error.request) {
      // Lỗi network
      throw new Error('Không thể kết nối đến server. Vui lòng kiểm tra kết nối mạng.');
    } else {
      // Lỗi khác
      throw new Error(error.message || 'Có lỗi xảy ra khi lưu map');
    }
  }
};

/**
 * Lấy map data từ backend
 * @param {number} area_id - ID của area
 * @returns {Promise<Object>} - Dữ liệu map từ API
 */
export const getMapFromBackend = async (area_id) => {
  try {
    const response = await api.get(`/areas/${area_id}/map`);
    if (response.data.success) {
      console.log(`[MapService] ✅ Map đã được lấy thành công cho area_id: ${area_id}`);
      return {
        success: true,
        data: response.data.data
      };
    } else {
      throw new Error(response.data.message || 'Không thể lấy map');
    }
  } catch (error) {
    console.error(`[MapService] ❌ Lỗi khi lấy map cho area_id ${area_id}:`, error);
    
    if (error.response) {
      const status = error.response.status;
      const message = error.response.data?.detail || error.response.data?.message || 'Lỗi server';
      
      if (status === 404) {
        throw new Error(`Map cho area_id ${area_id} không tồn tại`);
      } else if (status === 401) {
        throw new Error('Bạn cần đăng nhập để lấy map');
      } else if (status === 403) {
        throw new Error('Bạn không có quyền truy cập map');
      } else {
        throw new Error(`Lỗi server (${status}): ${message}`);
      }
    } else if (error.request) {
      throw new Error('Không thể kết nối đến server. Vui lòng kiểm tra kết nối mạng.');
    } else {
      throw new Error(error.message || 'Có lỗi xảy ra khi lấy map');
    }
  }
};

/**
 * Bật / tắt chế độ AI cho một area
 * @param {string} area_name - Tên area hiện tại
 * @param {boolean} enable   - true = bật AI, false = tắt AI
 * @param {string} url       - API endpoint tương ứng với từng area
 */
export const setAIMode = async (area_name, enable, url) => {
  const payload = { area_name, enable };
  
  // Kiểm tra nếu không có URL thì throw lỗi ngay để tránh gửi nhầm
  if (!url) {
    throw { message: "API URL is required", payload };
  }

  try {
    const response = await axios.post(url, payload, {
      headers: { 'Content-Type': 'application/json' },
      timeout: 10000,
    });
    
    console.log(`[MapService] AI mode response from ${url}:`, response.data);
    return { data: response.data, payload };
  } catch (error) {
    console.error(`[MapService] ❌ Lỗi gọi AI mode API tại ${url}:`, error);
    
    const errData = error?.response?.data ?? null;
    const errObj = { 
      message: error.message, 
      data: errData, 
      payload,
      url // Trả thêm URL về để dễ debug khi lỗi
    };
    throw errObj;
  }
};

/**
 * Trả xe trống cho một area (chỉ áp dụng area_id ∈ [1, 2])
 * Payload cố định enable: true.
 * @param {string} area_name - Tên area hiện tại (vd: "MS2")
 * @returns {Promise<{ data: object, payload: object }>}
 */
export const clearTrolleyEmpty = async (area_name) => {
  const payload = { enable: true, area_name };
  try {
    const response = await axios.post(CLEAR_TROLLEY_EMPTY_URL, payload, {
      headers: { 'Content-Type': 'application/json' },
      timeout: 10000,
    });
    console.log(`[MapService] clear_trolley_empty response:`, response.data);
    return { data: response.data, payload };
  } catch (error) {
    console.error(`[MapService] ❌ Lỗi gọi clear_trolley_empty API:`, error);
    const errData = error?.response?.data ?? null;
    const errObj = { message: error.message, data: errData, payload };
    throw errObj;
  }
};

/**
 * Lấy danh sách tất cả areas
 * @returns {Promise<Array>} - Danh sách areas
 */
export const getAllAreas = async () => {
  try {
    const response = await api.get('/areas');
    return response.data;
  } catch (error) {
    console.error('[MapService] ❌ Lỗi khi lấy danh sách areas:', error);
    
    if (error.response) {
      const status = error.response.status;
      const message = error.response.data?.detail || error.response.data?.message || 'Lỗi server';
      
      if (status === 401) {
        throw new Error('Bạn cần đăng nhập để xem danh sách areas');
      } else if (status === 403) {
        throw new Error('Bạn không có quyền xem danh sách areas');
      } else {
        throw new Error(`Lỗi server (${status}): ${message}`);
      }
    } else if (error.request) {
      throw new Error('Không thể kết nối đến server. Vui lòng kiểm tra kết nối mạng.');
    } else {
      throw new Error(error.message || 'Có lỗi xảy ra khi lấy danh sách areas');
    }
  }
};
