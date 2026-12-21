import React, { useState, useEffect, useRef } from 'react';
import DeckGL from '@deck.gl/react';
import { ScatterplotLayer, GeoJsonLayer, PathLayer, TextLayer, LineLayer } from '@deck.gl/layers';
import 'maplibre-gl/dist/maplibre-gl.css';

const INITIAL_VIEW_STATE = { longitude: 126.9780, latitude: 37.5665, zoom: 19.5, pitch: 45, bearing: 0 };

// FastAPI가 frontend build를 제공할 때는 현재 origin을 그대로 사용합니다.
// Vite 개발 서버(:5173/:5174)로 직접 실행할 때만 같은 hostname의 :8080을 사용합니다.
const IS_VITE_DEV = window.location.port === '5173' || window.location.port === '5174';
const API_ORIGIN = IS_VITE_DEV
  ? `${window.location.protocol}//${window.location.hostname}:8080`
  : window.location.origin;
const WS_PROTOCOL = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
const WS_HOST = IS_VITE_DEV ? `${window.location.hostname}:8080` : window.location.host;
const WS_URL = `${WS_PROTOCOL}//${WS_HOST}/ws/dashboard`;
const apiUrl = (path) => `${API_ORIGIN}${path}`;

const QUERY = new URLSearchParams(window.location.search);
const IS_MAP_EMBED = QUERY.get('embed') === 'map';

const REPORT_TYPE_LABELS = {
  ACCIDENT: '🚗 사고',
  OBSTACLE: '🚧 장애물',
  CONGESTION: '🚦 정체',
  LANE_BLOCKED: '⛔ 차선 통제',
  ROAD_CLOSED: '🚫 도로 통제',
  CONSTRUCTION: '🏗️ 공사',
  LANE_CHANGE_DIFFICULTY: '↔️ 차선 변경 어려움',
  OTHER: '기타',
};

export default function App() {
  // 차량 및 경로 상태
  const [vehicles, setVehicles] = useState({});
  const [routes, setRoutes] = useState({});
  const [selectedVehicleId, setSelectedVehicleId] = useState(null);
  
  // 사고 및 차선 상태
  const [incidents, setIncidents] = useState([]); 
  const [isReportMode, setIsReportMode] = useState(false);
  const [lanes, setLanes] = useState([]);
  const [isLaneMode, setIsLaneMode] = useState(false);
  const [selectedLane, setSelectedLane] = useState(null);
  const [blockedLanes, setBlockedLanes] = useState(new Set()); 

  // 도로 지침(JSON) 관리 상태
  const [isGuidelineMode, setIsGuidelineMode] = useState(false);
  const [guidelines, setGuidelines] = useState([]);
  const [uploadDesc, setUploadDesc] = useState("");
  const [selectedGuidelineId, setSelectedGuidelineId] = useState(null);
  const [selectedGuidelineDetail, setSelectedGuidelineDetail] = useState(null);
  const [guidelineDescriptionEdit, setGuidelineDescriptionEdit] = useState('');
  const [guidelineJsonText, setGuidelineJsonText] = useState('');
  const [guidelineHistory, setGuidelineHistory] = useState([]);
  const [guidelineLoading, setGuidelineLoading] = useState(false);
  const [guidelineSaving, setGuidelineSaving] = useState(false);
  const [guidelineError, setGuidelineError] = useState('');

  // 도로 제보 분석 상태
  const [roadReports, setRoadReports] = useState([]);
  const [reportStats, setReportStats] = useState({ total_reports: 0, total_segments: 0, segments: [] });
  const [isReportAnalysisMode, setIsReportAnalysisMode] = useState(false);
  const [selectedReportSegmentId, setSelectedReportSegmentId] = useState(null);
  const [selectedSegmentStats, setSelectedSegmentStats] = useState(null);
  const [selectedSegmentReports, setSelectedSegmentReports] = useState([]);
  const [reportAnalysisLoading, setReportAnalysisLoading] = useState(false);

  // LLM 기반 지침 후보 상태
  const [aiGuidelineLoading, setAiGuidelineLoading] = useState(false);
  const [aiGuidelineCandidate, setAiGuidelineCandidate] = useState(null);
  const [aiGuidelineError, setAiGuidelineError] = useState('');
  const [aiCandidateActionLoading, setAiCandidateActionLoading] = useState(false);
  
  const ignoredVehicles = useRef(new Set());
  const fileInputRef = useRef(null);
  const selectedReportSegmentRef = useRef(null);

  // --------------------------------------------------------
  // React Native WebView 브리지
  // --------------------------------------------------------
  const postToNative = (type, data = null) => {
    if (window.ReactNativeWebView?.postMessage) {
      window.ReactNativeWebView.postMessage(JSON.stringify({ type, data }));
    }
  };

  const clearMapSelection = () => {
    setSelectedVehicleId(null);
    setSelectedLane(null);
    postToNative('MAP_SELECTION_CLEARED');
  };

  useEffect(() => {
    selectedReportSegmentRef.current = selectedReportSegmentId;
  }, [selectedReportSegmentId]);

  useEffect(() => {
    window.clearMapSelection = clearMapSelection;
    postToNative('MAP_READY');
    return () => { delete window.clearMapSelection; };
  }, []);

  // --------------------------------------------------------
  // 데이터 로드 및 통신 함수
  // --------------------------------------------------------
  const fetchLanes = async () => {
    try {
      const res = await fetch(apiUrl('/api/map/lanes'));
      const data = await res.json();
      setLanes(data);
    } catch (error) {
      console.error("차선 데이터를 불러오지 못했습니다.", error);
    }
  };

  const fetchGuidelines = async () => {
    try {
      const res = await fetch(apiUrl('/api/guidelines'));
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setGuidelines(Array.isArray(data) ? data : []);
      return Array.isArray(data) ? data : [];
    } catch (e) {
      console.error("지침 로드 실패", e);
      setGuidelineError(`지침 목록을 불러오지 못했습니다: ${e instanceof Error ? e.message : String(e)}`);
      return [];
    }
  };

  const fetchRoadReports = async () => {
    try {
      const res = await fetch(apiUrl('/api/reports'));
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setRoadReports(Array.isArray(data) ? data : []);
    } catch (e) {
      console.error('도로 제보 로드 실패', e);
    }
  };

  const fetchReportStats = async () => {
    try {
      const res = await fetch(apiUrl('/api/reports/stats'));
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setReportStats(data);
      return data;
    } catch (e) {
      console.error('도로 제보 통계 로드 실패', e);
      return null;
    }
  };

  const loadReportSegmentDetail = async (segmentId, { focusLane = true } = {}) => {
    if (segmentId == null) return;

    setSelectedReportSegmentId(segmentId);
    setReportAnalysisLoading(true);

    try {
      const [statsRes, reportsRes] = await Promise.all([
        fetch(apiUrl(`/api/reports/stats/${segmentId}`)),
        fetch(apiUrl(`/api/reports/segment/${segmentId}`)),
      ]);

      if (!statsRes.ok) throw new Error(`통계 HTTP ${statsRes.status}`);
      if (!reportsRes.ok) throw new Error(`제보 HTTP ${reportsRes.status}`);

      const statsData = await statsRes.json();
      const reportsData = await reportsRes.json();

      setSelectedSegmentStats(statsData);
      setSelectedSegmentReports(Array.isArray(reportsData.reports) ? reportsData.reports : []);

      if (focusLane) {
        const lane = lanes.find(item => item.segment_id === segmentId);
        if (lane) {
          setSelectedLane(lane);
          setSelectedVehicleId(null);
        }
      }
    } catch (e) {
      console.error(`Segment ${segmentId} 상세 통계 로드 실패`, e);
    } finally {
      setReportAnalysisLoading(false);
    }
  };

  const refreshReportAnalysis = async () => {
    await Promise.all([fetchRoadReports(), fetchReportStats()]);
    if (selectedReportSegmentId != null) {
      await loadReportSegmentDetail(selectedReportSegmentId, { focusLane: false });
    }
  };

  const formatReportTime = (unixTime) => {
    if (!unixTime) return '-';
    return new Date(unixTime * 1000).toLocaleString('ko-KR');
  };

  const extractApiError = async (response) => {
    try {
      const data = await response.json();
      if (typeof data.detail === 'string') return data.detail;
      if (data.detail?.message) {
        const errors = Array.isArray(data.detail.errors)
          ? `\n- ${data.detail.errors.join('\n- ')}`
          : '';
        return `${data.detail.message}${errors}`;
      }
      return JSON.stringify(data.detail ?? data);
    } catch {
      return `HTTP ${response.status}`;
    }
  };

  const closeGuidelineEditor = () => {
    setSelectedGuidelineId(null);
    setSelectedGuidelineDetail(null);
    setGuidelineDescriptionEdit('');
    setGuidelineJsonText('');
    setGuidelineHistory([]);
    setGuidelineError('');
  };

  const fetchGuidelineHistory = async (guidelineId) => {
    try {
      const res = await fetch(apiUrl(`/api/guidelines/manual/${guidelineId}/history`));
      if (!res.ok) throw new Error(await extractApiError(res));
      const data = await res.json();
      const history = Array.isArray(data.data) ? data.data : [];
      setGuidelineHistory(history);
      return history;
    } catch (error) {
      console.error('지침 이력 로드 실패', error);
      setGuidelineHistory([]);
      return [];
    }
  };

  const loadGuidelineDetail = async (guidelineId) => {
    setSelectedGuidelineId(guidelineId);
    setGuidelineLoading(true);
    setGuidelineError('');

    try {
      const res = await fetch(apiUrl(`/api/guidelines/manual/${guidelineId}`));
      if (!res.ok) throw new Error(await extractApiError(res));
      const data = await res.json();
      const detail = data.data;
      setSelectedGuidelineDetail(detail);
      setGuidelineDescriptionEdit(detail.description || '');
      setGuidelineJsonText(JSON.stringify(detail.content, null, 2));
      await fetchGuidelineHistory(guidelineId);
    } catch (error) {
      console.error('지침 상세 로드 실패', error);
      setGuidelineError(error instanceof Error ? error.message : String(error));
    } finally {
      setGuidelineLoading(false);
    }
  };

  const saveGuidelineDescription = async () => {
    if (selectedGuidelineId == null) return;
    setGuidelineSaving(true);
    setGuidelineError('');

    try {
      const res = await fetch(
        apiUrl(`/api/guidelines/manual/${selectedGuidelineId}/description`),
        {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ description: guidelineDescriptionEdit }),
        }
      );
      if (!res.ok) throw new Error(await extractApiError(res));
      const data = await res.json();
      setSelectedGuidelineDetail(prev => prev ? { ...prev, ...data.data } : data.data);
      await fetchGuidelines();
      alert('지침 설명을 저장했습니다.');
    } catch (error) {
      setGuidelineError(error instanceof Error ? error.message : String(error));
    } finally {
      setGuidelineSaving(false);
    }
  };

  const parseGuidelineJsonEditor = () => {
    try {
      const parsed = JSON.parse(guidelineJsonText);
      if (parsed == null || (typeof parsed !== 'object')) {
        throw new Error('JSON 최상위 값은 객체 또는 배열이어야 합니다.');
      }
      return parsed;
    } catch (error) {
      throw new Error(`JSON 형식 오류: ${error instanceof Error ? error.message : String(error)}`);
    }
  };

  const validateGuidelineJsonText = () => {
    try {
      parseGuidelineJsonEditor();
      alert('JSON 형식이 정상입니다.');
    } catch (error) {
      alert(error instanceof Error ? error.message : String(error));
    }
  };

  const saveGuidelineContent = async () => {
    if (selectedGuidelineId == null) return;

    let parsed;
    try {
      parsed = parseGuidelineJsonEditor();
    } catch (error) {
      setGuidelineError(error instanceof Error ? error.message : String(error));
      return;
    }

    setGuidelineSaving(true);
    setGuidelineError('');

    try {
      const res = await fetch(
        apiUrl(`/api/guidelines/manual/${selectedGuidelineId}/content`),
        {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ content: parsed }),
        }
      );
      if (!res.ok) throw new Error(await extractApiError(res));
      const data = await res.json();
      setSelectedGuidelineDetail(data.data);
      setGuidelineJsonText(JSON.stringify(data.data.content, null, 2));
      await Promise.all([fetchGuidelines(), fetchGuidelineHistory(selectedGuidelineId)]);
      alert('지침 JSON을 저장했습니다. 수정 전 버전은 자동 백업되었습니다.');
    } catch (error) {
      setGuidelineError(error instanceof Error ? error.message : String(error));
    } finally {
      setGuidelineSaving(false);
    }
  };

  const deleteGuideline = async () => {
    if (selectedGuidelineId == null || !selectedGuidelineDetail) return;
    if (!window.confirm(`${selectedGuidelineDetail.name} 지침을 삭제하시겠습니까? 삭제 전 버전은 history에 백업됩니다.`)) return;

    setGuidelineSaving(true);
    setGuidelineError('');

    try {
      const res = await fetch(
        apiUrl(`/api/guidelines/manual/${selectedGuidelineId}`),
        { method: 'DELETE' }
      );
      if (!res.ok) throw new Error(await extractApiError(res));
      closeGuidelineEditor();
      await fetchGuidelines();
      alert('지침을 삭제했습니다.');
    } catch (error) {
      setGuidelineError(error instanceof Error ? error.message : String(error));
    } finally {
      setGuidelineSaving(false);
    }
  };

  const restoreGuidelineBackup = async (backupName) => {
    if (selectedGuidelineId == null) return;
    if (!window.confirm('선택한 백업 버전으로 복구하시겠습니까? 현재 버전도 복구 전에 자동 백업됩니다.')) return;

    setGuidelineSaving(true);
    setGuidelineError('');

    try {
      const res = await fetch(
        apiUrl(`/api/guidelines/manual/${selectedGuidelineId}/restore`),
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ backup_name: backupName }),
        }
      );
      if (!res.ok) throw new Error(await extractApiError(res));
      const data = await res.json();
      setSelectedGuidelineDetail(data.data);
      setGuidelineDescriptionEdit(data.data.description || guidelineDescriptionEdit);
      setGuidelineJsonText(JSON.stringify(data.data.content, null, 2));
      await Promise.all([fetchGuidelines(), fetchGuidelineHistory(selectedGuidelineId)]);
      alert('백업 버전으로 복구했습니다.');
    } catch (error) {
      setGuidelineError(error instanceof Error ? error.message : String(error));
    } finally {
      setGuidelineSaving(false);
    }
  };

  const formatDirective = (directive) => {
    if (!directive) return '-';

    switch (directive.action) {
      case 'TARGET_SPEED':
        return `목표 속도 ${directive.value} km/h`;
      case 'KEEP_LANE':
        return '현재 차선 유지';
      case 'CHANGE_LANE_LEFT':
        return `좌측 차선 변경 (${directive.trigger_distance_m ?? '-'}m 전)`;
      case 'CHANGE_LANE_RIGHT':
        return `우측 차선 변경 (${directive.trigger_distance_m ?? '-'}m 전)`;
      case 'AVOID_SEGMENT':
        return '해당 Segment 우회';
      case 'STOP':
        return '안전 정지';
      case 'LIMIT_STEERING':
        return `조향 제한 ${directive.value}`;
      case 'RESUME_NORMAL':
        return '정상 주행 복귀';
      default:
        return directive.action || '-';
    }
  };

  const generateAIGuideline = async () => {
    if (selectedReportSegmentId == null) return;

    setAiGuidelineLoading(true);
    setAiGuidelineError('');
    setAiGuidelineCandidate(null);

    try {
      const res = await fetch(
        apiUrl(`/api/guidelines/generate/${selectedReportSegmentId}`),
        { method: 'POST' }
      );

      if (!res.ok) {
        throw new Error(await extractApiError(res));
      }

      const data = await res.json();
      setAiGuidelineCandidate(data.data);
    } catch (error) {
      console.error('AI 지침 생성 실패', error);
      setAiGuidelineError(error instanceof Error ? error.message : String(error));
    } finally {
      setAiGuidelineLoading(false);
    }
  };

  const approveAIGuideline = async () => {
    const candidateId = aiGuidelineCandidate?.candidate_id;
    if (!candidateId) return;

    setAiCandidateActionLoading(true);
    setAiGuidelineError('');

    try {
      const res = await fetch(
        apiUrl(`/api/guidelines/candidates/${candidateId}/approve`),
        { method: 'POST' }
      );

      if (!res.ok) {
        throw new Error(await extractApiError(res));
      }

      const data = await res.json();
      setAiGuidelineCandidate(data.data);
      alert('AI 지침 후보를 승인했습니다. approved 폴더에 저장되었습니다.');
    } catch (error) {
      console.error('AI 지침 승인 실패', error);
      setAiGuidelineError(error instanceof Error ? error.message : String(error));
    } finally {
      setAiCandidateActionLoading(false);
    }
  };

  const rejectAIGuideline = async () => {
    const candidateId = aiGuidelineCandidate?.candidate_id;
    if (!candidateId) return;

    setAiCandidateActionLoading(true);
    setAiGuidelineError('');

    try {
      const res = await fetch(
        apiUrl(`/api/guidelines/candidates/${candidateId}/reject`),
        { method: 'POST' }
      );

      if (!res.ok) {
        throw new Error(await extractApiError(res));
      }

      const data = await res.json();
      setAiGuidelineCandidate(data.data);
      alert('AI 지침 후보를 거절했습니다. rejected 폴더에 보관됩니다.');
    } catch (error) {
      console.error('AI 지침 거절 실패', error);
      setAiGuidelineError(error instanceof Error ? error.message : String(error));
    } finally {
      setAiCandidateActionLoading(false);
    }
  };

  useEffect(() => {
    fetchLanes();
    fetchGuidelines();
    fetchRoadReports();
    fetchReportStats();

    const ws = new WebSocket(WS_URL);
    
    ws.onmessage = (event) => {
      const message = JSON.parse(event.data);
      
      if (message.type === 'route') {
        setRoutes(prev => ({ ...prev, [message.vehicle_id]: message.path }));
      } 
      else if (message.type === 'snapshot') {
        const newVehicles = {};
        message.data.forEach(v => { 
          if (!ignoredVehicles.current.has(v.vehicle_id)) {
            newVehicles[v.vehicle_id] = v; 
          }
        });
        setVehicles(newVehicles);
      } 
      else if (message.type === 'live') {
        const v = message.data;
        if (ignoredVehicles.current.has(v.vehicle_id)) return;
        setVehicles(prev => ({ ...prev, [v.vehicle_id]: v }));
      }
      else if (message.type === 'incident') {
        setIncidents(prev => {
          if (prev.find(i => i.id === message.data.id)) return prev;
          return [...prev, message.data];
        });
      }
      else if (message.type === 'lane_status') {
        const segId = message.data.segment_id;
        if (message.data.status === 'BLOCKED') {
          setBlockedLanes(prev => new Set(prev).add(segId));
        } else {
          setBlockedLanes(prev => {
            const next = new Set(prev);
            next.delete(segId);
            return next;
          });
        }
      }
      else if (message.type === 'road_report') {
        const report = message.data;

        setRoadReports(prev => {
          if (prev.some(item => item.report_id === report.report_id)) return prev;
          return [report, ...prev];
        });

        fetchReportStats();

        if (selectedReportSegmentRef.current === report.segment_id) {
          loadReportSegmentDetail(report.segment_id, { focusLane: false });
        }
      }
    };

    const cleanupTimer = setInterval(() => {
      const now = Date.now() / 1000;
      setVehicles(prev => {
        let isChanged = false;
        const nextVehicles = { ...prev };
        Object.keys(nextVehicles).forEach(id => {
          if (now - nextVehicles[id].timestamp > 120.0) {
            delete nextVehicles[id];
            setRoutes(rPrev => { const rCopy = { ...rPrev }; delete rCopy[id]; return rCopy; });
            isChanged = true;
          }
        });
        return isChanged ? nextVehicles : prev;
      });
    }, 5000);

    return () => {
      ws.close();
      clearInterval(cleanupTimer);
    };
  }, []);

  const hideVehicle = () => {
    if (!selectedVehicleId) return;
    ignoredVehicles.current.add(selectedVehicleId);
    setVehicles(prev => { const copy = { ...prev }; delete copy[selectedVehicleId]; return copy; });
    setRoutes(prev => { const copy = { ...prev }; delete copy[selectedVehicleId]; return copy; });
    setSelectedVehicleId(null);
  };

  const reportIncident = async (lon, lat, type = 'OBSTACLE', incidentId = null) => {
    const id = incidentId || `INC_${Date.now()}`;
    const newIncident = { id, lon, lat, type };
    setIncidents(prev => [...prev.filter(i => i.id !== id), newIncident]); 
    try {
      await fetch(apiUrl('/api/incident/report'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(newIncident)
      });
    } catch (error) { console.error("제보 전송 실패:", error); }
  };

  const removeIncident = (id) => {
    setIncidents(prev => prev.filter(incident => incident.id !== id));
    if (id.startsWith('LANE_')) {
      const segmentId = parseInt(id.replace('LANE_', ''));
      setBlockedLanes(prev => { const next = new Set(prev); next.delete(segmentId); return next; });
    }
  };

  const clearAllIncidents = async () => {
    // 차선 차단은 UI만 지우면 CARLA 에이전트의 blocked_road_ids가 남을 수 있으므로
    // 각 차단 Segment를 NORMAL로 복구한 뒤 화면 상태를 정리한다.
    const blockedSegmentIds = Array.from(blockedLanes);

    try {
      for (const segmentId of blockedSegmentIds) {
        const lane = lanes.find(item => item.segment_id === segmentId);
        if (!lane) continue;

        const midLon = (lane.start_lon + lane.end_lon) / 2;
        const midLat = (lane.start_lat + lane.end_lat) / 2;

        await fetch(apiUrl('/api/incident/lane'), {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            segment_id: segmentId,
            status: 'NORMAL',
            lon: midLon,
            lat: midLat
          })
        });
      }
    } catch (e) {
      console.error('전체 차단 복구 실패', e);
    }

    setIncidents([]);
    setBlockedLanes(new Set());
  };

  const toggleLaneStatus = async (lane) => {
    const isCurrentlyBlocked = blockedLanes.has(lane.segment_id);
    const nextStatus = isCurrentlyBlocked ? 'NORMAL' : 'BLOCKED';
    const midLon = (lane.start_lon + lane.end_lon) / 2;
    const midLat = (lane.start_lat + lane.end_lat) / 2;
    const incidentId = `LANE_${lane.segment_id}`;

    try {
      const response = await fetch(apiUrl('/api/incident/lane'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          segment_id: lane.segment_id,
          status: nextStatus,
          lon: midLon,
          lat: midLat
        })
      });

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }

      // 서버 전송에 성공한 뒤 로컬 UI도 즉시 갱신한다.
      // /api/incident/report를 별도로 호출하지 않아 CARLA에
      // OBSTACLE_DETECTED가 중복 전송되는 것을 방지한다.
      if (nextStatus === 'BLOCKED') {
        setBlockedLanes(prev => new Set(prev).add(lane.segment_id));
        setIncidents(prev => [
          ...prev.filter(item => item.id !== incidentId),
          { id: incidentId, lon: midLon, lat: midLat, type: 'LANE_BLOCKED' }
        ]);
      } else {
        setBlockedLanes(prev => {
          const next = new Set(prev);
          next.delete(lane.segment_id);
          return next;
        });
        removeIncident(incidentId);
      }
    } catch (e) {
      console.error('차선 상태 변경 실패', e);
      alert('차선 상태 변경에 실패했습니다. FastAPI 서버 연결을 확인하세요.');
    }
  };

  const setLaneAsDestination = async (lane) => {
    const vehicleIds = Object.keys(vehicles);
    let targetVehicleId = selectedVehicleId;

    // 차량이 한 대뿐이면 별도 선택 없이 자동으로 해당 차량을 사용한다.
    if (!targetVehicleId && vehicleIds.length === 1) {
      targetVehicleId = vehicleIds[0];
    }

    // 여러 차량이 연결된 경우에는 잘못된 차량 변경을 막기 위해 선택을 요구한다.
    if (!targetVehicleId && vehicleIds.length > 1) {
      alert('먼저 지도에서 목적지를 변경할 차량을 선택한 뒤 차선을 선택하세요.');
      return;
    }

    if (vehicleIds.length === 0) {
      alert('현재 관제 서버에 연결된 CARLA 차량이 없습니다.');
      return;
    }

    const midLon = (lane.start_lon + lane.end_lon) / 2;
    const midLat = (lane.start_lat + lane.end_lat) / 2;

    try {
      const response = await fetch(apiUrl('/api/destination'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          vehicle_id: targetVehicleId,
          segment_id: lane.segment_id,
          lon: midLon,
          lat: midLat
        })
      });

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }

      alert(
        `차량 ${targetVehicleId}의 목적지를 Segment ${lane.segment_id}로 변경했습니다.`
      );
    } catch (e) {
      console.error('목적지 변경 실패', e);
      alert('목적지 변경에 실패했습니다. CARLA/FastAPI 연결 상태를 확인하세요.');
    }
  };

  const sendCommand = async (command) => {
    if (!selectedVehicleId) return;
    try {
      await fetch(apiUrl('/api/command'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ vehicle_id: selectedVehicleId, command: command })
      });
    } catch (error) { console.error("명령 전송 실패:", error); }
  };

  const handleFileUpload = async (event) => {
    const file = event.target.files[0];
    if (!file) return;

    const formData = new FormData();
    formData.append("file", file);
    formData.append("description", uploadDesc || "설명 없음");
    setGuidelineError('');

    try {
      const res = await fetch(apiUrl('/api/guidelines'), {
        method: 'POST',
        body: formData,
      });
      if (!res.ok) throw new Error(await extractApiError(res));
      const data = await res.json();
      alert("지침 파일이 성공적으로 등록되었습니다.");
      setUploadDesc("");
      await fetchGuidelines();
      if (data.data?.id != null) await loadGuidelineDetail(data.data.id);
    } catch (e) {
      console.error("업로드 실패", e);
      setGuidelineError(e instanceof Error ? e.message : String(e));
    } finally {
      event.target.value = '';
    }
  };

  const buildingLayer = new GeoJsonLayer({
    id: 'carla-buildings', data: apiUrl('/api/map/buildings'),
    extruded: true, wireframe: true, getElevation: d => d.properties.height,
    getFillColor: [30, 30, 40, 220], getLineColor: [50, 50, 80],
  });

  const roadSurfaceLayer = new GeoJsonLayer({
    id: 'carla-road-surface', data: apiUrl('/api/map/roads'),
    filled: false, stroked: true, getLineColor: [50, 50, 50, 255], getLineWidth: 8, lineWidthUnits: 'meters',
  });

  const navigationLayer = new PathLayer({
    id: 'navigation-layer',
    data: Object.keys(routes).map(id => ({ vehicle_id: id, path: routes[id] })),
    pickable: false, widthScale: 1, widthMinPixels: 6, getPath: d => d.path,
    getColor: d => d.vehicle_id === selectedVehicleId ? [255, 255, 0, 255] : [255, 100, 0, 200],
    getWidth: d => d.vehicle_id === selectedVehicleId ? 6 : 3,
    parameters: { depthTest: false } 
  });

  const laneLayer = new LineLayer({
    id: 'lane-network-layer', data: lanes, visible: IS_MAP_EMBED || isLaneMode || isReportAnalysisMode, pickable: true,
    getSourcePosition: d => [d.start_lon, d.start_lat], getTargetPosition: d => [d.end_lon, d.end_lat],
    getColor: d => selectedReportSegmentId === d.segment_id
      ? [255, 215, 0, 255]
      : (blockedLanes.has(d.segment_id) ? [255, 0, 0, 255] : [0, 255, 128, 200]), 
    getWidth: 4,
    onClick: ({object}) => {
      if (object && !isReportMode) {
        setSelectedLane(object);
        // 선택된 차량을 유지한다.
        // 차량 선택 → 차선 선택 → 목적지 변경 순서로 사용할 수 있다.
        postToNative('LANE_SELECTED', object);
      }
    },
    parameters: { depthTest: false }
  });

  const incidentBgLayer = new ScatterplotLayer({
    id: 'incident-bg-layer', data: incidents, getPosition: d => [d.lon, d.lat],
    getFillColor: [255, 100, 0, 200], getRadius: 8, radiusUnits: 'meters', pickable: true, 
    onClick: ({object}) => { if (object) removeIncident(object.id); }, parameters: { depthTest: false }
  });

  const incidentLayer = new TextLayer({
    id: 'incident-layer', data: incidents, getPosition: d => [d.lon, d.lat],
    getText: d => '🚧', getSize: 30, characterSet: ['🚧'], pickable: true, 
    onClick: ({object}) => { if (object) removeIncident(object.id); }, parameters: { depthTest: false }
  });

  const vehicleLayer = new ScatterplotLayer({
    id: 'vehicle-layer', data: Object.values(vehicles), getPosition: d => [d.location.lon, d.location.lat],
    getFillColor: d => d.vehicle_id === selectedVehicleId ? [255, 50, 50] : [0, 255, 128],
    getRadius: 4, radiusMinPixels: 8, radiusMaxPixels: 25, transitions: { getPosition: 100, getFillColor: 200 },
    pickable: true, parameters: { depthTest: false },
    onClick: ({object}) => {
      if (object && !isReportMode) {
        setSelectedVehicleId(object.vehicle_id);
        setSelectedLane(null);
        postToNative('VEHICLE_SELECTED', object);
      }
    }
  });

  const layers = [buildingLayer, roadSurfaceLayer, laneLayer, navigationLayer, incidentBgLayer, incidentLayer, vehicleLayer];

  return (
    <div style={{ width: '100vw', height: '100vh', margin: 0, padding: 0, overflow: 'hidden', position: 'relative' }}>
      <DeckGL 
        initialViewState={INITIAL_VIEW_STATE} 
        controller={true} 
        layers={layers}
        getCursor={({isDragging}) => isReportMode ? 'crosshair' : (isDragging ? 'grabbing' : 'grab')}
        onClick={(info) => {
          if (isReportMode && info.coordinate) {
            const [clickLon, clickLat] = info.coordinate;
            
            let nearestLane = null;
            let minDistance = Infinity;
            
            lanes.forEach(lane => {
              const x = clickLon, y = clickLat;
              const x1 = lane.start_lon, y1 = lane.start_lat;
              const x2 = lane.end_lon, y2 = lane.end_lat;
              
              const C = x2 - x1, D = y2 - y1;
              const dot = (x - x1) * C + (y - y1) * D;
              const len_sq = C * C + D * D;
              
              let param = -1;
              if (len_sq !== 0) param = dot / len_sq;
              
              let xx, yy;
              if (param < 0) { xx = x1; yy = y1; }
              else if (param > 1) { xx = x2; yy = y2; }
              else { xx = x1 + param * C; yy = y1 + param * D; }
              
              const dx = x - xx;
              const dy = y - yy;
              const dist = dx * dx + dy * dy;
              
              if (dist < minDistance) {
                minDistance = dist;
                nearestLane = lane;
              }
            });

            if (nearestLane && minDistance < 0.0000005) { 
              if (!blockedLanes.has(nearestLane.segment_id)) {
                console.log(`[차선 연동 완료] Segment ${nearestLane.segment_id} 자동 차단`);
                toggleLaneStatus(nearestLane);
              } else {
                reportIncident(clickLon, clickLat);
              }
            } else {
              reportIncident(clickLon, clickLat);
            }
            
            setIsReportMode(false);
          } else if (!info.object) {
            clearMapSelection();
          }
        }}
        style={{ backgroundColor: '#050505' }}
      />

      {IS_MAP_EMBED && (
        <button
          onClick={() => setIsReportMode(!isReportMode)}
          style={{
            position: 'absolute', top: 10, left: 10, zIndex: 30,
            padding: '9px 12px', border: 'none', borderRadius: 8,
            background: isReportMode ? '#ffaa00' : 'rgba(0,0,0,0.78)',
            color: isReportMode ? '#111' : '#fff', fontWeight: 'bold', fontSize: 13
          }}
        >
          {isReportMode ? '📍 지도 터치로 제보' : '🚧 사고 제보'}
        </button>
      )}
      
      {/* ---------------- 좌측 메인 관제 패널 ---------------- */}
      <div style={{
        display: IS_MAP_EMBED ? 'none' : 'block', position: 'absolute', top: 20, left: 20, color: 'white', 
        background: 'rgba(0,0,0,0.8)', padding: '15px 20px', 
        borderRadius: 8, zIndex: 10, border: '1px solid #333', fontFamily: 'sans-serif', maxHeight: '90vh', overflowY: 'auto'
      }}>
        <h3 style={{ margin: '0 0 10px 0', color: '#00FF80' }}>C-ITS Live 관제소</h3>
        <p style={{ margin: '0 0 10px 0', fontSize: '14px' }}>📡 수신 차량: {Object.keys(vehicles).length}대</p>
        
        <button 
          onClick={() => setIsReportMode(!isReportMode)}
          style={{ width: '100%', padding: '10px', marginTop: '10px', background: isReportMode ? '#ffaa00' : '#444', color: 'white', border: 'none', borderRadius: '4px', fontSize: '14px', fontWeight: 'bold', cursor: 'pointer' }}
        >
          {isReportMode ? '📍 맵 클릭하여 핀 꽂기' : '🚧 길 막힘/사고 생성'}
        </button>

        <button 
          onClick={() => setIsLaneMode(!isLaneMode)}
          style={{ width: '100%', padding: '10px', marginTop: '10px', background: isLaneMode ? '#007bff' : '#444', color: 'white', border: 'none', borderRadius: '4px', fontSize: '14px', fontWeight: 'bold', cursor: 'pointer' }}
        >
          {isLaneMode ? '🛣️ 차선 관리 모드 종료' : '🛣️ 도로망 상세 관리'}
        </button>

        <button
          onClick={() => {
            const next = !isReportAnalysisMode;
            setIsReportAnalysisMode(next);
            if (next) refreshReportAnalysis();
          }}
          style={{ width: '100%', padding: '10px', marginTop: '10px', background: isReportAnalysisMode ? '#00a0c6' : '#444', color: 'white', border: 'none', borderRadius: '4px', fontSize: '14px', fontWeight: 'bold', cursor: 'pointer' }}
        >
          {isReportAnalysisMode ? '📊 도로 제보 분석 닫기' : '📊 도로 제보 분석'}
        </button>

        {isReportAnalysisMode && (
          <div style={{ marginTop: '12px', padding: '12px', background: '#101a20', border: '1px solid #164b5d', borderRadius: '6px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px' }}>
              <h4 style={{ margin: 0, color: '#43d9ff' }}>모바일 도로 제보 통계</h4>
              <button
                onClick={refreshReportAnalysis}
                style={{ padding: '5px 8px', background: '#29434e', color: 'white', border: 'none', borderRadius: '4px', cursor: 'pointer', fontSize: '11px' }}
              >
                새로고침
              </button>
            </div>

            <div style={{ marginTop: '10px', padding: '8px', background: '#172229', borderRadius: '5px', fontSize: '12px' }}>
              <div>전체 제보: <strong style={{ color: '#fff' }}>{reportStats.total_reports ?? roadReports.length}건</strong></div>
              <div style={{ marginTop: '4px' }}>제보 발생 Segment: <strong style={{ color: '#fff' }}>{reportStats.total_segments ?? 0}개</strong></div>
            </div>

            <div style={{ marginTop: '10px' }}>
              <div style={{ color: '#bbb', fontSize: '12px', marginBottom: '6px' }}>제보가 많은 Segment</div>
              {(reportStats.segments || []).length === 0 ? (
                <div style={{ color: '#888', fontSize: '12px' }}>저장된 도로 제보가 없습니다.</div>
              ) : (
                (reportStats.segments || []).map(segment => {
                  const selected = selectedReportSegmentId === segment.segment_id;
                  return (
                    <button
                      key={segment.segment_id}
                      onClick={() => {
                        setAiGuidelineCandidate(null);
                        setAiGuidelineError('');
                        loadReportSegmentDetail(segment.segment_id);
                      }}
                      style={{
                        width: '100%', textAlign: 'left', marginBottom: '6px', padding: '8px',
                        background: selected ? '#624f00' : '#202d33',
                        color: 'white', border: selected ? '1px solid #ffd700' : '1px solid #34444c',
                        borderRadius: '5px', cursor: 'pointer'
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', fontWeight: 'bold' }}>
                        <span>Segment {segment.segment_id}</span>
                        <span>{segment.total_reports}건</span>
                      </div>
                      <div style={{ marginTop: '5px', color: '#aebcc3', fontSize: '11px' }}>
                        최근 24시간 {segment.recent_24h ?? 0}건 / 활성 {segment.active_reports ?? 0}건
                      </div>
                    </button>
                  );
                })
              )}
            </div>

            {selectedReportSegmentId != null && (
              <div style={{ marginTop: '12px', paddingTop: '10px', borderTop: '1px solid #36515c' }}>
                <h4 style={{ margin: '0 0 8px 0', color: '#ffd700' }}>Segment {selectedReportSegmentId} 상세</h4>

                {reportAnalysisLoading && (
                  <div style={{ color: '#aaa', fontSize: '12px', marginBottom: '8px' }}>불러오는 중...</div>
                )}

                {selectedSegmentStats && (
                  <>
                    <div style={{ fontSize: '12px', lineHeight: 1.6 }}>
                      <div>총 제보: <strong>{selectedSegmentStats.total_reports ?? 0}</strong></div>
                      <div>활성 제보: <strong>{selectedSegmentStats.active_reports ?? 0}</strong></div>
                      <div>최근 24시간: <strong>{selectedSegmentStats.recent_24h ?? 0}</strong></div>
                    </div>

                    <div style={{ marginTop: '8px' }}>
                      {Object.entries(selectedSegmentStats.types || {})
                        .filter(([, count]) => count > 0)
                        .sort((a, b) => b[1] - a[1])
                        .map(([type, count]) => (
                          <div key={type} style={{ display: 'flex', justifyContent: 'space-between', fontSize: '12px', padding: '3px 0' }}>
                            <span>{REPORT_TYPE_LABELS[type] || type}</span>
                            <strong>{count}건</strong>
                          </div>
                        ))}
                    </div>
                  </>
                )}

                <div style={{ marginTop: '10px', color: '#bbb', fontSize: '12px' }}>최근 제보</div>
                <div style={{ marginTop: '5px', maxHeight: '180px', overflowY: 'auto' }}>
                  {selectedSegmentReports.length === 0 ? (
                    <div style={{ color: '#777', fontSize: '11px' }}>제보가 없습니다.</div>
                  ) : (
                    selectedSegmentReports.slice(0, 10).map(report => (
                      <div key={report.report_id} style={{ marginBottom: '6px', padding: '7px', background: '#1c272c', borderRadius: '4px' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', gap: '8px', fontSize: '11px' }}>
                          <strong style={{ color: '#ffcf5a' }}>{REPORT_TYPE_LABELS[report.report_type] || report.report_type}</strong>
                          <span style={{ color: '#82939b' }}>{formatReportTime(report.created_at)}</span>
                        </div>
                        <div style={{ marginTop: '4px', color: '#eee', fontSize: '12px', whiteSpace: 'pre-wrap' }}>
                          {report.description}
                        </div>
                        <div style={{ marginTop: '4px', color: '#72838b', fontSize: '10px' }}>
                          Road {report.road_id ?? '-'} / Lane {report.lane_id ?? '-'} / {report.source || '-'}
                        </div>
                      </div>
                    ))
                  )}
                </div>

                <button
                  onClick={generateAIGuideline}
                  disabled={aiGuidelineLoading || aiCandidateActionLoading}
                  style={{
                    width: '100%', padding: '9px', marginTop: '10px',
                    background: aiGuidelineLoading ? '#555' : '#7048c8',
                    color: '#fff', border: '1px solid #916cff', borderRadius: '4px',
                    fontWeight: 'bold', cursor: aiGuidelineLoading ? 'wait' : 'pointer',
                    opacity: aiGuidelineLoading ? 0.7 : 1
                  }}
                >
                  {aiGuidelineLoading ? '🤖 AI 분석 중...' : '🤖 AI 지침 생성'}
                </button>

                {aiGuidelineError && (
                  <div style={{
                    marginTop: '8px', padding: '8px', background: '#3a1515',
                    border: '1px solid #8d3333', borderRadius: '4px',
                    color: '#ffb3b3', fontSize: '11px', whiteSpace: 'pre-wrap'
                  }}>
                    {aiGuidelineError}
                  </div>
                )}

                {aiGuidelineCandidate && (
                  <div style={{
                    marginTop: '10px', padding: '10px', background: '#1b1730',
                    border: '1px solid #674fb2', borderRadius: '6px'
                  }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', gap: '8px', alignItems: 'center' }}>
                      <strong style={{ color: '#c7b5ff', fontSize: '13px' }}>AI 지침 후보</strong>
                      <span style={{
                        fontSize: '10px', padding: '3px 6px', borderRadius: '10px',
                        background: aiGuidelineCandidate.status === 'APPROVED'
                          ? '#176c39'
                          : (aiGuidelineCandidate.status === 'REJECTED' ? '#7a2727' : '#665000'),
                        color: '#fff'
                      }}>
                        {aiGuidelineCandidate.status}
                      </span>
                    </div>

                    <div style={{ marginTop: '8px', fontSize: '11px', color: '#cabfff', wordBreak: 'break-all' }}>
                      {aiGuidelineCandidate.candidate_id}
                    </div>

                    {aiGuidelineCandidate.guideline && (
                      <>
                        <div style={{ marginTop: '9px', fontSize: '12px', lineHeight: 1.6 }}>
                          <div>위험도: <strong style={{ color: '#ffca58' }}>{aiGuidelineCandidate.guideline.risk_level}</strong></div>
                          <div>신뢰도: <strong>{Math.round((aiGuidelineCandidate.guideline.confidence ?? 0) * 100)}%</strong></div>
                          <div>Road/Lane: <strong>{aiGuidelineCandidate.guideline.road_id} / {aiGuidelineCandidate.guideline.lane_id}</strong></div>
                        </div>

                        <div style={{ marginTop: '8px', padding: '8px', background: '#231e3a', borderRadius: '4px' }}>
                          <div style={{ color: '#a99ddd', fontSize: '10px', marginBottom: '3px' }}>분석 근거</div>
                          <div style={{ color: '#eee', fontSize: '12px', lineHeight: 1.5 }}>
                            {aiGuidelineCandidate.guideline.reason}
                          </div>
                        </div>

                        <div style={{ marginTop: '8px' }}>
                          <div style={{ color: '#a99ddd', fontSize: '10px', marginBottom: '4px' }}>제안된 조치</div>
                          {(aiGuidelineCandidate.guideline.directives || []).map((directive, index) => (
                            <div
                              key={`${directive.action}_${index}`}
                              style={{
                                padding: '6px 7px', marginBottom: '4px', background: '#28233e',
                                borderLeft: '3px solid #8c6cff', borderRadius: '3px', fontSize: '11px'
                              }}
                            >
                              <strong>{index + 1}. {formatDirective(directive)}</strong>
                              <div style={{ marginTop: '2px', color: '#81799b', fontSize: '9px' }}>
                                {directive.action}
                              </div>
                            </div>
                          ))}
                        </div>
                      </>
                    )}

                    {aiGuidelineCandidate.status === 'CANDIDATE' && (
                      <div style={{ display: 'flex', gap: '6px', marginTop: '9px' }}>
                        <button
                          onClick={rejectAIGuideline}
                          disabled={aiCandidateActionLoading}
                          style={{
                            flex: 1, padding: '7px', background: '#7a2727', color: '#fff',
                            border: 'none', borderRadius: '4px', cursor: 'pointer', fontWeight: 'bold'
                          }}
                        >
                          거절
                        </button>
                        <button
                          onClick={() => alert(JSON.stringify(aiGuidelineCandidate.guideline, null, 2))}
                          disabled={aiCandidateActionLoading}
                          style={{
                            flex: 1, padding: '7px', background: '#444', color: '#fff',
                            border: 'none', borderRadius: '4px', cursor: 'pointer', fontWeight: 'bold'
                          }}
                        >
                          JSON 보기
                        </button>
                        <button
                          onClick={approveAIGuideline}
                          disabled={aiCandidateActionLoading}
                          style={{
                            flex: 1, padding: '7px', background: '#1f7a45', color: '#fff',
                            border: 'none', borderRadius: '4px', cursor: 'pointer', fontWeight: 'bold'
                          }}
                        >
                          {aiCandidateActionLoading ? '처리 중' : '승인'}
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        <button 
          onClick={() => { setIsGuidelineMode(!isGuidelineMode); fetchGuidelines(); }}
          style={{ width: '100%', padding: '10px', marginTop: '10px', background: isGuidelineMode ? '#8a2be2' : '#444', color: 'white', border: 'none', borderRadius: '4px', fontSize: '14px', fontWeight: 'bold', cursor: 'pointer' }}
        >
          {isGuidelineMode ? '📁 지침 관리 닫기' : '📁 도로 지침(JSON) 관리'}
        </button>

        {isGuidelineMode && (
          <div style={{ marginTop: '15px', padding: '12px', background: '#222', borderRadius: '6px', border: '1px solid #4c3b71' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px' }}>
              <h4 style={{ margin: 0, color: '#b993ff' }}>📁 등록된 수동 지침</h4>
              <span style={{ color: '#aaa', fontSize: '11px' }}>{guidelines.length}개</span>
            </div>

            <div style={{ marginTop: '9px', maxHeight: '260px', overflowY: 'auto' }}>
              {guidelines.length === 0 ? (
                <div style={{ color: '#888', fontSize: '12px', padding: '8px 0' }}>등록된 파일이 없습니다.</div>
              ) : (
                guidelines.map(g => (
                  <div
                    key={g.id}
                    style={{
                      marginBottom: '7px', padding: '9px', background: '#171717',
                      border: selectedGuidelineId === g.id ? '1px solid #a77cff' : '1px solid #383838',
                      borderRadius: '5px'
                    }}
                  >
                    <div style={{ color: '#fff', fontSize: '12px', fontWeight: 'bold', wordBreak: 'break-all' }}>{g.name}</div>
                    <div style={{ marginTop: '4px', color: '#c8c8c8', fontSize: '11px', whiteSpace: 'pre-wrap' }}>
                      {g.description || '설명 없음'}
                    </div>
                    <div style={{ marginTop: '5px', color: '#777', fontSize: '9px' }}>
                      수정: {formatReportTime(g.updated_at || g.created_at)} · {g.size_bytes ?? 0} bytes
                    </div>
                    {!g.file_exists && (
                      <div style={{ marginTop: '4px', color: '#ff7777', fontSize: '10px' }}>⚠️ 실제 JSON 파일을 찾을 수 없음</div>
                    )}
                    <button
                      onClick={() => loadGuidelineDetail(g.id)}
                      disabled={!g.file_exists}
                      style={{
                        width: '100%', marginTop: '7px', padding: '6px', background: g.file_exists ? '#5f3d9b' : '#444',
                        color: '#fff', border: 'none', borderRadius: '4px', cursor: g.file_exists ? 'pointer' : 'not-allowed', fontSize: '11px'
                      }}
                    >
                      🔎 상세보기 / 편집
                    </button>
                  </div>
                ))
              )}
            </div>

            {guidelineError && (
              <div style={{ marginTop: '8px', padding: '7px', background: '#3b1717', color: '#ffb0b0', borderRadius: '4px', fontSize: '10px', whiteSpace: 'pre-wrap' }}>
                {guidelineError}
              </div>
            )}

            <div style={{ marginTop: '12px', paddingTop: '10px', borderTop: '1px solid #444' }}>
              <div style={{ color: '#bbb', fontSize: '11px', marginBottom: '6px' }}>새 JSON 지침 등록</div>
              <input
                type="text" placeholder="지침 설명 입력" value={uploadDesc} onChange={(e) => setUploadDesc(e.target.value)}
                style={{ boxSizing: 'border-box', width: '100%', padding: '8px', marginBottom: '8px', borderRadius: '4px', border: '1px solid #555', background: '#111', color: 'white' }}
              />
              <input type="file" accept=".json,application/json" style={{ display: 'none' }} ref={fileInputRef} onChange={handleFileUpload} />
              <button
                onClick={() => fileInputRef.current?.click()}
                style={{ width: '100%', padding: '8px', background: '#555', color: 'white', border: 'none', borderRadius: '4px', cursor: 'pointer' }}
              >
                ⬆️ 새 JSON 지침 등록
              </button>
            </div>
          </div>
        )}

        {incidents.length > 0 && (
          <button 
            onClick={clearAllIncidents}
            style={{ width: '100%', padding: '10px', marginTop: '15px', background: '#aa3333', color: 'white', border: 'none', borderRadius: '4px', fontSize: '14px', fontWeight: 'bold', cursor: 'pointer' }}
          >
            🧹 모든 사고/제보 지우기
          </button>
        )}
      </div>

      {/* ---------------- 수동 지침 상세/편집 Modal ---------------- */}
      {selectedGuidelineId != null && (
        <div style={{
          position: 'absolute', inset: 0, zIndex: 100, background: 'rgba(0,0,0,0.72)',
          display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '24px'
        }}>
          <div style={{
            width: 'min(900px, 92vw)', height: 'min(780px, 90vh)', background: '#15131b', color: '#fff',
            border: '1px solid #7051a8', borderRadius: '10px', boxShadow: '0 20px 60px rgba(0,0,0,0.55)',
            display: 'flex', flexDirection: 'column', overflow: 'hidden', fontFamily: 'sans-serif'
          }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '14px 16px', borderBottom: '1px solid #383043' }}>
              <div>
                <div style={{ color: '#c8a9ff', fontWeight: 'bold' }}>📄 지침 상세 관리</div>
                <div style={{ marginTop: '3px', color: '#aaa', fontSize: '11px', wordBreak: 'break-all' }}>
                  {selectedGuidelineDetail?.name || '불러오는 중...'}
                </div>
              </div>
              <button
                onClick={closeGuidelineEditor}
                style={{ background: '#333', color: '#fff', border: 'none', borderRadius: '5px', padding: '7px 11px', cursor: 'pointer' }}
              >
                ✕ 닫기
              </button>
            </div>

            {guidelineLoading ? (
              <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#bbb' }}>지침을 불러오는 중...</div>
            ) : selectedGuidelineDetail ? (
              <div style={{ flex: 1, overflowY: 'auto', padding: '16px' }}>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px', fontSize: '11px', color: '#aaa' }}>
                  <div>등록: <span style={{ color: '#ddd' }}>{formatReportTime(selectedGuidelineDetail.created_at)}</span></div>
                  <div>수정: <span style={{ color: '#ddd' }}>{formatReportTime(selectedGuidelineDetail.updated_at)}</span></div>
                </div>

                <div style={{ marginTop: '16px' }}>
                  <div style={{ color: '#c8a9ff', fontSize: '12px', fontWeight: 'bold', marginBottom: '6px' }}>설명 관리</div>
                  <textarea
                    value={guidelineDescriptionEdit}
                    onChange={(e) => setGuidelineDescriptionEdit(e.target.value)}
                    rows={3}
                    style={{ boxSizing: 'border-box', width: '100%', resize: 'vertical', background: '#0d0c10', color: '#fff', border: '1px solid #51465f', borderRadius: '5px', padding: '9px' }}
                  />
                  <button
                    onClick={saveGuidelineDescription}
                    disabled={guidelineSaving}
                    style={{ marginTop: '7px', padding: '7px 12px', background: '#6845a4', color: '#fff', border: 'none', borderRadius: '4px', cursor: 'pointer' }}
                  >
                    💾 설명 저장
                  </button>
                </div>

                <div style={{ marginTop: '18px' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', marginBottom: '6px' }}>
                    <div style={{ color: '#c8a9ff', fontSize: '12px', fontWeight: 'bold' }}>JSON 내용 관리</div>
                    <div style={{ color: '#777', fontSize: '9px' }}>저장 시 기존 파일 자동 백업</div>
                  </div>
                  <textarea
                    value={guidelineJsonText}
                    onChange={(e) => setGuidelineJsonText(e.target.value)}
                    spellCheck={false}
                    style={{
                      boxSizing: 'border-box', width: '100%', minHeight: '300px', resize: 'vertical',
                      background: '#090b0d', color: '#d8f6e5', border: '1px solid #365348', borderRadius: '5px',
                      padding: '10px', fontFamily: 'monospace', fontSize: '11px', lineHeight: 1.45
                    }}
                  />
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '7px', marginTop: '8px' }}>
                    <button onClick={validateGuidelineJsonText} style={{ padding: '7px 10px', background: '#3d515c', color: '#fff', border: 'none', borderRadius: '4px', cursor: 'pointer' }}>✓ JSON 검사</button>
                    <button onClick={() => loadGuidelineDetail(selectedGuidelineId)} disabled={guidelineSaving} style={{ padding: '7px 10px', background: '#444', color: '#fff', border: 'none', borderRadius: '4px', cursor: 'pointer' }}>↻ 다시 불러오기</button>
                    <button onClick={saveGuidelineContent} disabled={guidelineSaving} style={{ padding: '7px 12px', background: '#167447', color: '#fff', border: 'none', borderRadius: '4px', cursor: 'pointer', fontWeight: 'bold' }}>💾 JSON 저장</button>
                  </div>
                </div>

                <div style={{ marginTop: '18px', padding: '11px', background: '#101116', border: '1px solid #343641', borderRadius: '6px' }}>
                  <div style={{ color: '#c8a9ff', fontSize: '12px', fontWeight: 'bold' }}>수정 이력 / 자동 백업</div>
                  {guidelineHistory.length === 0 ? (
                    <div style={{ marginTop: '7px', color: '#777', fontSize: '10px' }}>아직 생성된 백업이 없습니다.</div>
                  ) : (
                    <div style={{ marginTop: '7px', maxHeight: '150px', overflowY: 'auto' }}>
                      {guidelineHistory.slice(0, 15).map(item => (
                        <div key={item.backup_name} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', marginBottom: '5px', padding: '6px', background: '#181a20', borderRadius: '4px' }}>
                          <div style={{ minWidth: 0 }}>
                            <div style={{ color: '#ccc', fontSize: '10px' }}>{formatReportTime(item.created_at)}</div>
                            <div style={{ color: '#666', fontSize: '8px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{item.backup_name}</div>
                          </div>
                          <button
                            onClick={() => restoreGuidelineBackup(item.backup_name)}
                            disabled={guidelineSaving}
                            style={{ flexShrink: 0, padding: '5px 8px', background: '#51436c', color: '#fff', border: 'none', borderRadius: '4px', cursor: 'pointer', fontSize: '9px' }}
                          >
                            복구
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {guidelineError && (
                  <div style={{ marginTop: '12px', padding: '9px', background: '#3b1717', border: '1px solid #7d3333', color: '#ffb0b0', borderRadius: '5px', fontSize: '11px', whiteSpace: 'pre-wrap' }}>
                    {guidelineError}
                  </div>
                )}

                <div style={{ marginTop: '18px', paddingTop: '12px', borderTop: '1px solid #40343f', display: 'flex', justifyContent: 'flex-end' }}>
                  <button
                    onClick={deleteGuideline}
                    disabled={guidelineSaving}
                    style={{ padding: '8px 12px', background: '#842f37', color: '#fff', border: 'none', borderRadius: '4px', cursor: 'pointer', fontWeight: 'bold' }}
                  >
                    🗑️ 지침 삭제
                  </button>
                </div>
              </div>
            ) : (
              <div style={{ padding: '20px', color: '#aaa' }}>지침 상세 정보를 불러오지 못했습니다.</div>
            )}
          </div>
        </div>
      )}

      {/* ---------------- 우측 차선 상세 제어 패널 ---------------- */}
      {(IS_MAP_EMBED || isLaneMode || isReportAnalysisMode) && selectedLane && (
        <div style={{
          position: 'absolute', top: 20, right: 20, color: 'white', 
          background: 'rgba(10, 30, 50, 0.9)', padding: '20px', 
          borderRadius: 8, zIndex: 10, border: '1px solid #00aaff', fontFamily: 'sans-serif', minWidth: '250px'
        }}>
          <h3 style={{ margin: '0 0 15px 0', color: '#00aaff' }}>🛣️ 차선 정보 (Segment {selectedLane.segment_id})</h3>
          <p style={{ margin: '0 0 5px 0', fontSize: '14px' }}>Road ID: {selectedLane.road_id} | Lane ID: {selectedLane.lane_id}</p>
          <p style={{ margin: '0 0 5px 0', fontSize: '14px' }}>
            차선 변경: 좌측({selectedLane.change_left ? 'O' : 'X'}) / 우측({selectedLane.change_right ? 'O' : 'X'})
          </p>
          <p style={{ margin: '0 0 15px 0', fontSize: '14px' }}>
            상태: <strong style={{ color: blockedLanes.has(selectedLane.segment_id) ? '#ff3333' : '#00ff80'}}>
              {blockedLanes.has(selectedLane.segment_id) ? '차단됨 (BLOCKED)' : '정상 (NORMAL)'}
            </strong>
          </p>
          
          <button 
            onClick={() => toggleLaneStatus(selectedLane)}
            style={{ width: '100%', padding: '12px', background: blockedLanes.has(selectedLane.segment_id) ? '#228B22' : '#ff3333', color: 'white', border: 'none', borderRadius: '4px', fontSize: '14px', fontWeight: 'bold', cursor: 'pointer' }}
          >
            {blockedLanes.has(selectedLane.segment_id) ? '✅ 차단 해제 및 복구' : '🚧 강제 차단 (사고 처리)'}
          </button>

          <button
            onClick={() => setLaneAsDestination(selectedLane)}
            style={{ width: '100%', padding: '12px', marginTop: '10px', background: '#0066cc', color: 'white', border: 'none', borderRadius: '4px', fontSize: '14px', fontWeight: 'bold', cursor: 'pointer' }}
          >
            🎯 이 차선을 목적지로 설정
          </button>
          
          <button 
            onClick={() => setSelectedLane(null)}
            style={{ width: '100%', padding: '10px', marginTop: '10px', background: '#555', color: 'white', border: 'none', borderRadius: '4px', cursor: 'pointer' }}
          >
            닫기
          </button>
        </div>
      )}

      {/* ---------------- 우측 차량 타겟 제어 패널 ---------------- */}
      {selectedVehicleId && vehicles[selectedVehicleId] && (
        <div style={{
          position: 'absolute', top: (!IS_MAP_EMBED && isLaneMode && selectedLane) ? 280 : 20, right: 20, color: 'white', 
          background: 'rgba(50, 10, 10, 0.9)', padding: '20px', 
          borderRadius: 8, zIndex: 10, border: '1px solid #ff3333', fontFamily: 'sans-serif', minWidth: '250px'
        }}>
          <h3 style={{ margin: '0 0 15px 0', color: '#ff5555' }}>⚡ 타겟 제어 활성화</h3>
          <p style={{ margin: '0 0 5px 0', fontSize: '14px' }}>차량: {selectedVehicleId}</p>
          <p style={{ margin: '0 0 15px 0', fontSize: '14px' }}>현재 속도: {vehicles[selectedVehicleId].speed} km/h</p>
          
          <button 
            onClick={() => sendCommand('EMERGENCY_STOP')}
            style={{ width: '100%', padding: '12px', background: '#ff3333', color: 'white', border: 'none', borderRadius: '4px', fontSize: '16px', fontWeight: 'bold', cursor: 'pointer', marginBottom: '10px' }}
          >
            🚨 강제 긴급 정지
          </button>

          <button 
            onClick={hideVehicle}
            style={{ width: '100%', padding: '12px', background: '#555555', color: 'white', border: 'none', borderRadius: '4px', fontSize: '14px', fontWeight: 'bold', cursor: 'pointer' }}
          >
            🗑️ 레이더에서 추적 제외
          </button>
        </div>
      )}
    </div>
  );
}
