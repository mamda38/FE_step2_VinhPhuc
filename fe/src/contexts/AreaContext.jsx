import React, { createContext, useContext, useState, useEffect, useRef } from 'react';
import { getAllAreas } from '../services/mapService';
import { useAuth } from '../hooks/useAuth';

const AreaContext = createContext();

function resolveOperatorDashboardGroup(areaId, groupId) {
  if (Number(areaId) !== 1) return null;
  const g = Number(groupId);
  if (g === 2 || g === 4) return g;
  return null;
}

function findAreaById(areas, areaId) {
  return areas.find((a) => Number(a.area_id) === Number(areaId));
}

function applyOperatorAreaState(areas, user, { setCurrAreaName, setCurrAreaId, setCurrDashboardGroupId, setError }) {
  const userAreaId = user?.area_id;

  if (userAreaId == null || Number(userAreaId) <= 0) {
    setError('Operator chưa được gán area_id hợp lệ');
    setCurrAreaName('');
    setCurrAreaId(null);
    setCurrDashboardGroupId(null);
    return;
  }

  const userArea = findAreaById(areas, userAreaId);
  if (!userArea) {
    setError(`Không tìm thấy area_id=${userAreaId} trong hệ thống`);
    setCurrAreaName('');
    setCurrAreaId(null);
    setCurrDashboardGroupId(null);
    return;
  }

  setCurrAreaName(userArea.area_name);
  setCurrAreaId(userArea.area_id);
  setCurrDashboardGroupId(
    resolveOperatorDashboardGroup(userArea.area_id, user?.group_id)
  );
}

export const useArea = () => {
  const context = useContext(AreaContext);
  if (!context) {
    throw new Error('useArea must be used within an AreaProvider');
  }
  return context;
};

export const AreaProvider = ({ children }) => {
  const { auth } = useAuth();
  const [currAreaName, setCurrAreaName] = useState('');
  const [currAreaId, setCurrAreaId] = useState(null);
  const [areaData, setAreaData] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  // Chỉ dùng ở trang Dashboard khi area_id = 1: null = Tất cả, 2 = MS, 4 = PA
  const [currDashboardGroupId, setCurrDashboardGroupId] = useState(null);

  // Ref để track previous user - Cách 2: Tốt nhất cho user change detection
  const prevUserRef = useRef(null);

  // Kiểm tra role của user
  const isAdmin = auth?.user?.roles?.includes('admin');
  const isOperator = auth?.user?.roles?.includes('operator');

  // Lưu area vào localStorage khi thay đổi - chỉ cho admin với user-specific keys
  useEffect(() => {
    if (isAdmin && currAreaId !== null && currAreaName && auth?.user?.username) {
      const storageKey = `selectedAreaId_${auth.user.username}`;
      const storageNameKey = `selectedAreaName_${auth.user.username}`;
      localStorage.setItem(storageKey, currAreaId.toString());
      localStorage.setItem(storageNameKey, currAreaName);
    }
  }, [currAreaId, currAreaName, isAdmin, auth?.user?.username]);

  // Khi đổi area khỏi 1: reset route Dashboard (MS/PA) về Tất cả
  useEffect(() => {
    if (currAreaId != null && Number(currAreaId) !== 1) {
      setCurrDashboardGroupId(null);
    }
  }, [currAreaId]);

  useEffect(() => {
    const currentUsername = auth?.user?.username;
    const prevUsername = prevUserRef.current;

    // Nếu user thay đổi (bao gồm logout và login user mới)
    if (prevUsername !== currentUsername) {

      // Reset state hoàn toàn
      setCurrAreaName('');
      setCurrAreaId(null);
      setCurrDashboardGroupId(null);
      setAreaData([]);
      setError(null);

      // Update ref để track user hiện tại
      prevUserRef.current = currentUsername;

      // Trigger fetch nếu có user mới
      if (currentUsername) {
        setLoading(true);
      } else {
        setLoading(false);
      }
    }
  }, [auth?.user?.username]);

  // Logic force refresh đã được thay thế bởi track previous user ở trên

  // Fetch areas từ API khi component mount
  useEffect(() => {
    const fetchAreas = async () => {
      // Chỉ fetch khi có user
      if (!auth?.user) {
        console.log('[AreaContext] No user - skipping fetch');
        setLoading(false);
        return;
      }

      try {
        setLoading(true);
        setError(null);

        console.log('[AreaContext] 🔄 Fetching areas for user:', auth.user.username);
        const areas = await getAllAreas();
        setAreaData(areas);

        // Logic khác nhau cho admin và operator
        if (areas && areas.length > 0) {
          if (isOperator && !isAdmin) {
            applyOperatorAreaState(areas, auth.user, {
              setCurrAreaName,
              setCurrAreaId,
              setCurrDashboardGroupId,
              setError,
            });
          } else if (isAdmin) {
            // Admin: Khôi phục area đã chọn từ localStorage theo user
            const storageKey = `selectedAreaId_${auth.user.username}`;
            const storageNameKey = `selectedAreaName_${auth.user.username}`;
            const savedAreaId = localStorage.getItem(storageKey);
            const savedAreaName = localStorage.getItem(storageNameKey);

            // Tìm area đã lưu trong danh sách areas
            if (savedAreaId && savedAreaName) {
              const savedArea = areas.find(
                (a) => a.area_id.toString() === savedAreaId || a.area_name === savedAreaName
              );

              if (savedArea) {
                // Khôi phục area đã chọn
                setCurrAreaName(savedArea.area_name);
                setCurrAreaId(savedArea.area_id);
              } else {
                // Area đã lưu không còn tồn tại, dùng area đầu tiên
                const firstArea = areas[0];
                setCurrAreaName(firstArea.area_name);
                setCurrAreaId(firstArea.area_id);
              }
            } else {
              // Chưa có area nào được lưu, dùng area đầu tiên
              const firstArea = areas[0];
              setCurrAreaName(firstArea.area_name);
              setCurrAreaId(firstArea.area_id);
            }
          } else {
            // Default fallback cho các role khác
            const firstArea = areas[0];
            setCurrAreaName(firstArea.area_name);
            setCurrAreaId(firstArea.area_id);
          }
        }
      } catch (error) {
        console.error('[AreaContext] ❌ Lỗi khi fetch areas:', error);
        setError(error.message);
      } finally {
        setLoading(false);
      }
    };

    fetchAreas();
  }, [auth?.user?.username, auth?.user?.area_id, auth?.user?.group_id, isAdmin, isOperator]);

  const value = {
    areaData,
    currAreaName,
    setCurrAreaName,
    currAreaId,
    setCurrAreaId,
    currDashboardGroupId,
    setCurrDashboardGroupId,
    loading,
    error,
    refetchAreas: async () => {
      try {
        setLoading(true);
        setError(null);
        const areas = await getAllAreas();
        setAreaData(areas);

        // Logic khác nhau cho admin và operator khi refetch
        if (areas && areas.length > 0) {
          if (isOperator && !isAdmin) {
            applyOperatorAreaState(areas, auth.user, {
              setCurrAreaName,
              setCurrAreaId,
              setCurrDashboardGroupId,
              setError,
            });
          } else if (isAdmin) {
            // Admin: Giữ nguyên area hiện tại nếu vẫn tồn tại
            const currentAreaExists = areas.find(
              (a) => a.area_id === currAreaId || a.area_name === currAreaName
            );

            if (currentAreaExists) {
              // Giữ nguyên area hiện tại
              setCurrAreaName(currentAreaExists.area_name);
              setCurrAreaId(currentAreaExists.area_id);
            } else {
              // Area hiện tại không còn tồn tại, dùng area đầu tiên
              setCurrAreaName(areas[0].area_name);
              setCurrAreaId(areas[0].area_id);
            }
          } else {
            // Default fallback
            setCurrAreaName(areas[0].area_name);
            setCurrAreaId(areas[0].area_id);
          }
        }
      } catch (error) {
        setError(error.message);
      } finally {
        setLoading(false);
      }
    }
  };

  return (
    <AreaContext.Provider value={value}>
      {children}
    </AreaContext.Provider>
  );
};
