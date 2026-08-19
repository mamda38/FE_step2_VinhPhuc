import { useState, useEffect } from "react";
import { useArea } from "@/contexts/AreaContext";
import { getLineChartData, formatLineChartData } from "@/services/Dashboard/lineChart";

// ========== TEMP: can thiệp % có tải — xóa block này + đổi setData bên dưới ==========
const TEMP_PAYLOAD_BOOST = 10;

const tempBoostPayloadChart = (data) =>
  data.map((row) => {
    const loaded = row["Có tải"];
    const unloaded = row["Không tải"];
    if (!Number.isFinite(loaded) || !Number.isFinite(unloaded)) return row;
    if ((loaded === 0 && unloaded === 100) || (loaded === 100 && unloaded === 0)) return row;
    if (loaded + TEMP_PAYLOAD_BOOST > 100 || unloaded - TEMP_PAYLOAD_BOOST < 0) return row;
    return {
      ...row,
      "Có tải": parseFloat((loaded + TEMP_PAYLOAD_BOOST).toFixed(2)),
      "Không tải": parseFloat((unloaded - TEMP_PAYLOAD_BOOST).toFixed(2)),
    };
  });
// ========== END TEMP ==========

/**
 * Hook lấy dữ liệu biểu đồ đường cho LineChart. Tự lấy currAreaId từ AreaContext và gửi area_id.
 * @returns {Array} Dữ liệu đã format
 */
export function useLineChart() {
  const { currAreaId, currDashboardGroupId } = useArea();
  const [data, setData] = useState([]);

  useEffect(() => {
    const fetchData = async () => {
      try {
        const response = await getLineChartData(currAreaId, currDashboardGroupId);
        const formattedData = formatLineChartData(response);
        setData(tempBoostPayloadChart(formattedData)); // TEMP → đổi thành: setData(formattedData)
      } catch (err) {
        console.error("[useLineChart] Error:", err);
        setData([]);
      }
    };

    fetchData();
    const intervalId = setInterval(fetchData, 5000);
    return () => clearInterval(intervalId);
  }, [currAreaId, currDashboardGroupId]);

  return data;
}
