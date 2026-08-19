import React, { useState, useEffect } from 'react';
import ReactDOM from 'react-dom';
import { toast } from 'sonner';
import { useArea } from '@/contexts/AreaContext';
import { setAIMode, clearTrolleyEmpty, fetchAIModeStatus } from '@/services/mapService';
import { useTranslation } from 'react-i18next';

const INACTIVE_OPACITY = 0.4;

const getButtonStyle = (isActive, isKnown) => ({
  padding: '8px 20px',
  fontSize: '13px',
  opacity: isKnown ? (isActive ? 1 : INACTIVE_OPACITY) : 1,
});

const AREA_STRATEGIES = {
  // Nhóm mặc định (ID 1, 2)
  DEFAULT: {
    ids: [1, 2],
    endpoint: 'http://10.250.178.142:6050/monitor-service/api/area_enable/set',
  },
  // Nhóm mới (ID 3, 4) - Ví dụ API khác
  SPECIAL: {
    ids: [4],
    endpoint: 'http://10.250.178.132:9999/toggle-ai',
  },
  // Bạn có thể thêm nhóm mới cực kỳ dễ dàng ở đây
};

const CLEAR_TROLLEY_EMPTY_URL = 'http://10.250.178.142:6050/api/clear_trolley_empty';

const getStrategyByAreaId = (id) => {
  const numericId = Number(id);
  return Object.values(AREA_STRATEGIES).find(s => s.ids.includes(numericId));
};

/* ------------------------------------------------------------------ */
/*  Modal xác nhận — render ra document.body qua Portal (z-index cao) */
/* ------------------------------------------------------------------ */
const ConfirmModal = ({ enable, areaName, onConfirm, onCancel }) =>
  ReactDOM.createPortal(
    <>
      {/* Overlay che toàn bộ màn hình */}
      <div
        onClick={onCancel}
        style={{
          position: 'fixed',
          inset: 0,
          zIndex: 99998,
          background: 'rgba(0, 0, 0, 0.65)',
          backdropFilter: 'blur(4px)',
          WebkitBackdropFilter: 'blur(4px)',
        }}
      />

      {/* Hộp dialog */}
      <div
        style={{
          position: 'fixed',
          top: '50%',
          left: '50%',
          transform: 'translate(-50%, -50%)',
          zIndex: 99999,
          width: 420,
          maxWidth: 'calc(100vw - 32px)',
          background: 'rgba(14, 24, 56, 0.97)',
          border: '1px solid rgba(255,255,255,0.15)',
          borderRadius: 16,
          padding: '28px 28px 24px',
          color: '#e0f2fe',
          boxShadow: '0 25px 60px rgba(0,0,0,0.6), 0 0 0 1px rgba(255,255,255,0.05)',
        }}
      >
        {/* Tiêu đề */}
        <h3 style={{ margin: '0 0 16px', fontSize: 18, fontWeight: 700, color: '#e0f2fe' }}>
          Xác nhận thao tác
        </h3>

        {/* Nội dung */}
        <p style={{ margin: '0 0 16px', fontSize: 14, lineHeight: 1.7, color: '#cbd5e1' }}>
          Bạn có chắc chắn muốn{' '}
          <b style={{ color: enable ? '#10b981' : '#ef4444' }}>
            {enable ? 'BẬT' : 'TẮT'}
          </b>{' '}
          chế độ AI cho khu vực{' '}
          <b style={{ color: '#22BDBD' }}>{areaName}</b>?
        </p>

        {/* Info box: API + payload */}
        <div
          style={{
            padding: '10px 14px',
            borderRadius: 8,
            background: 'rgba(255,255,255,0.04)',
            border: '1px solid rgba(255,255,255,0.08)',
            fontFamily: 'monospace',
            fontSize: 11,
            color: '#94a3b8',
            lineHeight: 1.8,
            wordBreak: 'break-all',
            marginBottom: 24,
          }}
        >
          <div><span style={{ color: '#475569' }}>API:&nbsp;</span>{JSON.stringify(AREA_STRATEGIES)}</div>
          <div style={{ marginTop: 2 }}>
            <span style={{ color: '#475569' }}>Payload:&nbsp;</span>
            {JSON.stringify({ area_name: areaName, enable })}
          </div>
        </div>

        {/* Buttons */}
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
          <button
            type="button"
            onClick={onCancel}
            className="neon-btn"
            style={{ padding: '8px 22px', fontSize: '13px' }}
          >
            Hủy
          </button>
          <button
            type="button"
            onClick={onConfirm}
            className={`neon-btn ${enable ? 'green' : 'red'}`}
            style={{ padding: '8px 22px', fontSize: '13px' }}
          >
            Xác nhận
          </button>
        </div>
      </div>
    </>,
    document.body
  );

  /* ------------------------------------------------------------------ */
/*  Modal xác nhận TRẢ XE TRỐNG (chỉ có hành động enable: true)        */
/* ------------------------------------------------------------------ */
const TrolleyConfirmModal = ({ areaName, t, onConfirm, onCancel }) =>
  ReactDOM.createPortal(
    <>
      <div
        onClick={onCancel}
        style={{
          position: 'fixed',
          inset: 0,
          zIndex: 99998,
          background: 'rgba(0, 0, 0, 0.65)',
          backdropFilter: 'blur(4px)',
          WebkitBackdropFilter: 'blur(4px)',
        }}
      />

      <div
        style={{
          position: 'fixed',
          top: '50%',
          left: '50%',
          transform: 'translate(-50%, -50%)',
          zIndex: 99999,
          width: 420,
          maxWidth: 'calc(100vw - 32px)',
          background: 'rgba(14, 24, 56, 0.97)',
          border: '1px solid rgba(255,255,255,0.15)',
          borderRadius: 16,
          padding: '28px 28px 24px',
          color: '#e0f2fe',
          boxShadow: '0 25px 60px rgba(0,0,0,0.6), 0 0 0 1px rgba(255,255,255,0.05)',
        }}
      >
        <h3 style={{ margin: '0 0 16px', fontSize: 18, fontWeight: 700, color: '#e0f2fe' }}>
          {t('map.trolley.confirmTitle')}
        </h3>

        <p style={{ margin: '0 0 16px', fontSize: 14, lineHeight: 1.7, color: '#cbd5e1' }}>
          {t('map.trolley.confirmDescPrefix')}{' '}
          <b style={{ color: '#8b5cf6' }}>{t('map.trolley.actionLabel')}</b>{' '}
          {t('map.trolley.confirmDescMiddle')}{' '}
          <b style={{ color: '#22BDBD' }}>{areaName}</b>?
        </p>

        <div
          style={{
            padding: '10px 14px',
            borderRadius: 8,
            background: 'rgba(255,255,255,0.04)',
            border: '1px solid rgba(255,255,255,0.08)',
            fontFamily: 'monospace',
            fontSize: 11,
            color: '#94a3b8',
            lineHeight: 1.8,
            wordBreak: 'break-all',
            marginBottom: 24,
          }}
        >
          <div><span style={{ color: '#475569' }}>API:&nbsp;</span>{CLEAR_TROLLEY_EMPTY_URL}</div>
          <div style={{ marginTop: 2 }}>
            <span style={{ color: '#475569' }}>Payload:&nbsp;</span>
            {JSON.stringify({ enable: true, area_name: areaName })}
          </div>
        </div>

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
          <button
            type="button"
            onClick={onCancel}
            className="neon-btn"
            style={{ padding: '8px 22px', fontSize: '13px' }}
          >
            {t('map.trolley.cancel')}
          </button>
          <button
            type="button"
            onClick={onConfirm}
            className="neon-btn purple"
            style={{ padding: '8px 22px', fontSize: '13px' }}
          >
            {t('map.trolley.confirm')}
          </button>
        </div>
      </div>
    </>,
    document.body
  );

/* ------------------------------------------------------------------ */
/*  Component chính                                                     */
/* ------------------------------------------------------------------ */
const AIControlButtons = () => {
  const { t } = useTranslation()
  const { currAreaId, areaData } = useArea();
  const [aiEnabled, setAiEnabled] = useState(null);
  const [loading, setLoading] = useState(false);
  const [statusLoading, setStatusLoading] = useState(false);
  const [confirmAction, setConfirmAction] = useState(null); // null | true | false
  const [showTrolleyConfirm, setShowTrolleyConfirm] = useState(false);

  const [trolleyLoading, setTrolleyLoading] = useState(false);

  const currentArea = areaData?.find((a) => a.area_id === currAreaId);
  const areaName = currentArea?.area_name ?? '';

  // Tìm "chiến lược" cho Area hiện tại
  const strategy = getStrategyByAreaId(currAreaId);
  const isAllowed = !!strategy; // Nếu có strategy thì mới cho phép hiển thị

  useEffect(() => {
    if (!isAllowed || !areaName) {
      setAiEnabled(null);
      return;
    }

    let cancelled = false;
    setAiEnabled(null);
    setStatusLoading(true);

    fetchAIModeStatus(currAreaId, areaName)
      .then((enable) => {
        if (!cancelled && enable !== null) {
          setAiEnabled(enable);
        }
      })
      .finally(() => {
        if (!cancelled) setStatusLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [currAreaId, areaName, isAllowed]);

  const openConfirm = (enable) => {
    if (loading || statusLoading || aiEnabled === enable || !isAllowed) return;
    setConfirmAction(enable);
  };

  const handleConfirm = async () => {
    const enable = confirmAction;
    setConfirmAction(null);
    setLoading(true);

    const payload = { area_name: areaName, enable };

    try {
      const result = await setAIMode(areaName, enable, strategy.endpoint);
      const code = result?.data?.code;

      if (code === 1000) {
        setAiEnabled(enable);
        toast.success(`${enable ? 'Bật' : 'Tắt'} AI thành công`, {
          description: 'Hệ thống đã nhận lệnh.',
        });
      } else {
        toast.error('Không thành công', {
          description: (
            <div style={{ fontSize: 12, lineHeight: 1.6 }}>
              <div><b>Code trả về:</b> {String(code ?? 'N/A')}</div>
              <div><b>Payload gửi:</b> {JSON.stringify(result.payload)}</div>
              <div><b>Response:</b> {JSON.stringify(result.data)}</div>
            </div>
          ),
          duration: 8000,
        });
      }
    } catch (err) {
      toast.error('Lỗi kết nối đến server', {
        description: (
          <div style={{ fontSize: 12, lineHeight: 1.6 }}>
            <div><b>Lỗi:</b> {err.message ?? 'Unknown error'}</div>
            <div><b>Payload gửi:</b> {JSON.stringify(err.payload)}</div>
            {err.data && <div><b>Response:</b> {JSON.stringify(err.data)}</div>}
          </div>
        ),
        duration: 8000,
      });
    } finally {
      setLoading(false);
    }
  };

    const openTrolleyConfirm = () => {
    if (trolleyLoading || !isAllowed) return;
    setShowTrolleyConfirm(true);
  };

  const handleTrolleyConfirm = async () => {
    setShowTrolleyConfirm(false);
    setTrolleyLoading(true);

    const payload = { enable: true, area_name: areaName };
    console.log(`[TrolleyControl] 📡 Gửi lên API: ${CLEAR_TROLLEY_EMPTY_URL}`);
    console.log(`[TrolleyControl] 📦 Payload:`, payload);

    try {
      const result = await clearTrolleyEmpty(areaName);
      const code = result?.data?.code;
      const isSuccess = code === 1000 || code === 200 || result?.data?.success === true;

      if (isSuccess) {
        toast.success(t('map.trolley.toastSuccessTitle'), {
          description: t('map.trolley.toastSuccessDesc'),
        });
      } else {
        toast.error(t('map.trolley.toastFailTitle'), {
          description: (
            <div style={{ fontSize: 12, lineHeight: 1.6 }}>
              <div><b>Code:</b> {String(code ?? 'N/A')}</div>
              <div><b>Payload:</b> {JSON.stringify(result.payload)}</div>
              <div><b>Response:</b> {JSON.stringify(result.data)}</div>
            </div>
          ),
          duration: 8000,
        });
      }
    } catch (err) {
      toast.error(t('map.trolley.toastErrorTitle'), {
        description: (
          <div style={{ fontSize: 12, lineHeight: 1.6 }}>
            <div><b>{t('map.trolley.errorLabel')}:</b> {err.message ?? 'Unknown error'}</div>
            <div><b>Payload:</b> {JSON.stringify(err.payload)}</div>
            {err.data && <div><b>Response:</b> {JSON.stringify(err.data)}</div>}
          </div>
        ),
        duration: 8000,
      });
    } finally {
      setTrolleyLoading(false);
    }
  };

  if (!isAllowed) return null;

  const isKnown = aiEnabled !== null;
  const buttonBusy = loading || statusLoading;
  const buttonLabel = buttonBusy ? '...' : undefined;

  return (
    <>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        {/* <button
          type="button"
          onClick={openTrolleyConfirm}
          disabled={trolleyLoading}
          className="neon-btn purple"
          style={{ padding: '8px 20px', fontSize: '13px' }}
          title={`${t('map.trolley.buttonLabel')} - ${areaName}`}
        >
          {trolleyLoading ? '...' : t('map.trolley.buttonLabel')}
        </button> */}

        <button
          type="button"
          onClick={() => openConfirm(true)}
          disabled={buttonBusy || aiEnabled === true}
          className={`neon-btn green ${aiEnabled === true ? 'neon-active' : ''}`}
          style={getButtonStyle(aiEnabled === true, isKnown)}
          title={`Bật AI cho ${areaName}`}
        >
          {buttonLabel ?? 'Bật AI'}
        </button>

        <button
          type="button"
          onClick={() => openConfirm(false)}
          disabled={buttonBusy || aiEnabled === false}
          className={`neon-btn red ${aiEnabled === false ? 'neon-active' : ''}`}
          style={getButtonStyle(aiEnabled === false, isKnown)}
          title={`Tắt AI cho ${areaName}`}
        >
          {buttonLabel ?? 'Tắt AI'}
        </button>
      </div>

      {confirmAction !== null && (
        <ConfirmModal
          enable={confirmAction}
          areaName={areaName}
          onConfirm={handleConfirm}
          onCancel={() => setConfirmAction(null)}
        />
      )}

      {showTrolleyConfirm && (
        <TrolleyConfirmModal
          areaName={areaName}
          t={t}
          onConfirm={handleTrolleyConfirm}
          onCancel={() => setShowTrolleyConfirm(false)}
        />
      )}
    </>
  );
};

export default AIControlButtons;
