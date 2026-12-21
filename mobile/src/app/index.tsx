import React, { useState, useEffect, useRef } from 'react';
import { StyleSheet, View, Text, TouchableOpacity, Alert, Modal, TextInput, FlatList, KeyboardAvoidingView, Platform } from 'react-native';
import { WebView } from 'react-native-webview';
import * as DocumentPicker from 'expo-document-picker';

// 백엔드 주소: .env 의 EXPO_PUBLIC_BACKEND_HOST (서버 PC에서 `hostname -I`로 확인)
const BACKEND_HOST = process.env.EXPO_PUBLIC_BACKEND_HOST ?? 'localhost';
const SERVER_ORIGIN = `http://${BACKEND_HOST}:8080`;

const API_URL = `${SERVER_ORIGIN}/api/incident/report`;
const MAP_LANES_URL = `${SERVER_ORIGIN}/api/map/lanes`;
const GUIDELINE_URL = `${SERVER_ORIGIN}/api/guidelines`;
const CHAT_URL = `${SERVER_ORIGIN}/api/chat`;
const REPORT_URL = `${SERVER_ORIGIN}/api/reports`;
const WS_URL = `ws://${BACKEND_HOST}:8080/ws/dashboard`;
const MAP_URL = `${SERVER_ORIGIN}/?embed=map`;

type SelectedLane = {
  segment_id: number;
  road_id: number;
  lane_id: number;
  start_lon: number;
  start_lat: number;
  end_lon: number;
  end_lat: number;
  change_left?: boolean;
  change_right?: boolean;
};

type ReportType =
  | 'ACCIDENT'
  | 'OBSTACLE'
  | 'CONGESTION'
  | 'LANE_BLOCKED'
  | 'ROAD_CLOSED'
  | 'CONSTRUCTION'
  | 'LANE_CHANGE_DIFFICULTY'
  | 'OTHER';

const REPORT_TYPES: { value: ReportType; label: string }[] = [
  { value: 'ACCIDENT', label: '🚗 사고' },
  { value: 'OBSTACLE', label: '🚧 장애물' },
  { value: 'CONGESTION', label: '🚦 정체' },
  { value: 'LANE_BLOCKED', label: '⛔ 차선 통제' },
  { value: 'ROAD_CLOSED', label: '🚫 도로 통제' },
  { value: 'CONSTRUCTION', label: '🏗️ 공사' },
  { value: 'LANE_CHANGE_DIFFICULTY', label: '↔️ 차선 변경 어려움' },
  { value: 'OTHER', label: '기타' },
];

export default function App() {
  const [vehicles, setVehicles] = useState({});
  const [incidents, setIncidents] = useState([]);
  const [lanes, setLanes] = useState([]);
  const [routes, setRoutes] = useState({});
  const [blockedLanes, setBlockedLanes] = useState(new Set());
  const [notification, setNotification] = useState(null);

  const [isChatOpen, setIsChatOpen] = useState(false);
  const [chatMessages, setChatMessages] = useState([]);
  const [chatInput, setChatInput] = useState('');
  const [selectedLane, setSelectedLane] = useState<SelectedLane | null>(null);
  const [selectedReportType, setSelectedReportType] = useState<ReportType>('OTHER');
  const flatListRef = useRef(null);
  const webViewRef = useRef<any>(null);

  const [mapRegion, setMapRegion] = useState({
    latitude: 37.5665, longitude: 126.9780, latitudeDelta: 0.002, longitudeDelta: 0.002,
  });

  const showNotification = (msg) => {
    setNotification(msg);
    setTimeout(() => setNotification(null), 4000);
  };

  useEffect(() => {
    fetch(MAP_LANES_URL).then(res => res.json()).then(data => setLanes(data)).catch(console.error);
    fetch(CHAT_URL).then(res => res.json()).then(data => setChatMessages(data)).catch(console.error);

    const ws = new WebSocket(WS_URL);
    ws.onopen = () => console.log('✅ 웹소켓 연결 성공');
    
    ws.onmessage = (event) => {
      try {
        const message = JSON.parse(event.data);
        if (message.type === 'snapshot') {
          const newVehicles = {};
          message.data.forEach(v => { newVehicles[v.vehicle_id] = v; });
          setVehicles(newVehicles);
        } else if (message.type === 'live') {
          setVehicles(prev => ({ ...prev, [message.data.vehicle_id]: message.data }));
        } else if (message.type === 'route') {
          setRoutes(prev => ({ ...prev, [message.vehicle_id]: message.path }));
        } else if (message.type === 'incident') {
          setIncidents(prev => prev.find(i => i.id === message.data.id) ? prev : [...prev, message.data]);
          if(message.data.type === 'USER_REPORT') showNotification(`📢 [이슈 제보] ${message.data.description}`);
          else showNotification('⚠️ 전방 새로운 위험 요소 보고됨');
        } else if (message.type === 'lane_status') {
          const segId = message.data.segment_id;
          if (message.data.status === 'BLOCKED') {
            setBlockedLanes(prev => new Set(prev).add(segId));
          } else {
            setBlockedLanes(prev => { const next = new Set(prev); next.delete(segId); return next; });
          }
        } else if (message.type === 'road_report') {
          console.log('📊 Road Report 실시간 수신:', message.data);
        } else if (message.type === 'chat_message') {
          setChatMessages(prev => [...prev, message.data]);
        }
      } catch (e) {}
    };
    return () => ws.close();
  }, []);


  const handleMapMessage = (event: any) => {
    try {
      const message = JSON.parse(event.nativeEvent.data);

      if (message.type === 'LANE_SELECTED') {
        const lane: SelectedLane = message.data;
        setSelectedLane(lane);
        setSelectedReportType('OTHER');

        console.log('🛣️ 선택 차선:', {
          segment_id: lane.segment_id,
          road_id: lane.road_id,
          lane_id: lane.lane_id,
        });

        showNotification(
          `Segment ${lane.segment_id} / Road ${lane.road_id} / Lane ${lane.lane_id}`
        );
      } else if (message.type === 'VEHICLE_SELECTED') {
        const vehicle = message.data;
        showNotification(
          `차량 ${vehicle.vehicle_id} 선택 | 속도 ${vehicle.speed ?? 0} km/h`
        );
      } else if (message.type === 'MAP_SELECTION_CLEARED') {
        setSelectedLane(null);
        setSelectedReportType('OTHER');
      } else if (message.type === 'MAP_READY') {
        console.log('✅ WebView 3D 지도 준비 완료');
      }
    } catch (e) {
      console.error('WebView 메시지 처리 실패:', e);
    }
  };

  const clearMapSelection = () => {
    setSelectedLane(null);
    setSelectedReportType('OTHER');

    webViewRef.current?.injectJavaScript(`
      if (window.clearMapSelection) {
        window.clearMapSelection();
      }
      true;
    `);
  };

  const reportIncident = async (coordinate) => {
    const newIncident = { id: `APP_INC_${Date.now()}`, lon: coordinate.longitude, lat: coordinate.latitude, type: 'OBSTACLE' };
    setIncidents(prev => [...prev, newIncident]);
    showNotification('📍 현장 핀 제보 전송 완료');
    fetch(API_URL, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(newIncident) }).catch(console.error);
  };

  const saveRoadReport = async (
    lane: SelectedLane,
    description: string,
    reportType: ReportType = 'OTHER'
  ) => {
    const payload = {
      segment_id: lane.segment_id,
      road_id: lane.road_id,
      lane_id: lane.lane_id,
      report_type: reportType,
      description,
      source: 'MOBILE_USER',
      lon: (lane.start_lon + lane.end_lon) / 2,
      lat: (lane.start_lat + lane.end_lat) / 2,
    };

    const response = await fetch(REPORT_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });

    if (!response.ok) {
      const errorText = await response.text();
      throw new Error(`Road Report 저장 실패: HTTP ${response.status} ${errorText}`);
    }

    return response.json();
  };

  const sendChatMessage = async () => {
    const messageText = chatInput.trim();
    if (!messageText) return;

    // 전송 시작 시점의 차선 정보를 보존합니다.
    // 이후 state가 변경되어도 동일한 차선 정보로 제보/채팅이 저장됩니다.
    const lane = selectedLane;

    const chatPayload = {
      user: `운전자_${Math.floor(Math.random() * 1000)}`,
      text: messageText,
      segment_id: lane?.segment_id ?? null,
    };

    try {
      // 차선이 첨부된 게시글은 분석 가능한 Road Report로 먼저 영구 저장합니다.
      // 차선이 첨부된 게시글은 사용자가 선택한 유형으로 Road Report에 저장합니다.
      if (lane) {
        const reportResult = await saveRoadReport(lane, messageText, selectedReportType);
        console.log('✅ Road Report 저장 성공:', reportResult);
      }

      const chatResponse = await fetch(CHAT_URL, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(chatPayload),
      });

      if (!chatResponse.ok) {
        throw new Error(`게시판 전송 실패: HTTP ${chatResponse.status}`);
      }

      setChatInput('');
      setSelectedReportType('OTHER');

      if (lane) {
        showNotification(`Segment ${lane.segment_id} 제보 저장 완료`);
        clearMapSelection();
      } else {
        showNotification('게시판 메시지 전송 완료');
      }
    } catch (e) {
      console.error('제보/메시지 전송 실패:', e);
      Alert.alert(
        '오류',
        e instanceof Error ? e.message : '제보 또는 메시지 전송에 실패했습니다.'
      );
    }
  };

  const uploadGuidelineFromMobile = async () => {
    try {
      const result = await DocumentPicker.getDocumentAsync({ type: 'application/json', copyToCacheDirectory: true });
      if (result.canceled) return;

      const file = result.assets[0];
      const formData = new FormData();
      formData.append('file', { uri: file.uri, name: file.name, type: file.mimeType || 'application/json' } as any);
      formData.append('description', '모바일 현장 업로드 지침'); 

      const res = await fetch(GUIDELINE_URL, {
        method: 'POST', body: formData, headers: { 'Content-Type': 'multipart/form-data' },
      });

      if (res.ok) showNotification('📁 모바일 도로 지침(JSON) 전송 완료');
    } catch (error) {
      Alert.alert('오류', '파일을 선택하고 업로드하는 데 실패했습니다.');
    }
  };

  return (
    <View style={styles.container}>
      <View style={styles.header}>
        <Text style={styles.headerTitle}>C-ITS V2X 클라이언트</Text>
        <Text style={styles.subText}>
          {Object.keys(vehicles).length}대 수신 중 | {selectedLane
            ? `Segment ${selectedLane.segment_id} / Road ${selectedLane.road_id} / Lane ${selectedLane.lane_id}`
            : '차선 미선택'}
        </Text>
      </View>

      {notification && (
        <View style={styles.notificationBanner}><Text style={styles.notificationText}>{notification}</Text></View>
      )}

      {/* ★ 지도 영역만 기존 Web Dashboard의 DeckGL 3D 지도로 교체 */}
      <WebView
        ref={webViewRef}
        style={styles.map}
        source={{ uri: MAP_URL }}
        javaScriptEnabled={true}
        domStorageEnabled={true}
        originWhitelist={['*']}
        mixedContentMode="always"
        androidLayerType="hardware"
        setSupportMultipleWindows={false}
        onMessage={handleMapMessage}
        onLoad={() => console.log('✅ WebView 지도 페이지 로드 완료')}
        onError={(e) => {
          console.error('WebView 로드 오류:', e.nativeEvent);
          showNotification(
            `지도 서버 연결 실패: ${SERVER_ORIGIN}`
          );
        }}
      />

<View style={styles.footer}>
        <View style={styles.buttonRow}>
          <TouchableOpacity style={[styles.actionBtn, {backgroundColor: '#333'}]} onPress={clearMapSelection}>
            <Text style={styles.btnText}>초기화</Text>
          </TouchableOpacity>
          <TouchableOpacity style={[styles.actionBtn, {backgroundColor: '#007bff', flex: 2}]} onPress={() => setIsChatOpen(true)}>
            <Text style={styles.btnText}>💬 도로 이슈 게시판 열기</Text>
          </TouchableOpacity>
        </View>
        <TouchableOpacity style={styles.uploadButton} onPress={uploadGuidelineFromMobile}>
          <Text style={styles.btnText}>📁 지침 파일(JSON) 전송</Text>
        </TouchableOpacity>
      </View>

      <Modal visible={isChatOpen} animationType="slide" transparent={true}>
        <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : "height"} style={styles.modalContainer}>
          <View style={styles.chatBox}>
            <View style={styles.chatHeader}>
              <Text style={styles.chatTitle}>V2X 지역 도로 게시판</Text>
              <TouchableOpacity onPress={() => setIsChatOpen(false)}><Text style={{color: 'white', fontSize: 20}}>✕</Text></TouchableOpacity>
            </View>

            <FlatList
              ref={flatListRef}
              data={chatMessages}
              keyExtractor={(item, index) => index.toString()}
              onContentSizeChange={() => flatListRef.current?.scrollToEnd({ animated: true })}
              renderItem={({ item }) => (
                <View style={styles.msgBubble}>
                  <Text style={styles.msgUser}>{item.user}</Text>
                  <Text style={styles.msgText}>{item.text}</Text>
                  {item.segment_id && (
                    <Text style={styles.msgTag}>🔗 맵 위치: Segment {item.segment_id}</Text>
                  )}
                </View>
              )}
              style={styles.chatList}
            />

            {selectedLane && (
              <>
                <View style={styles.selectedLaneBadge}>
                  <Text style={{color: '#fff', fontSize: 12}}>
                    ⚠️ 첨부됨: Segment {selectedLane.segment_id} / Road {selectedLane.road_id} / Lane {selectedLane.lane_id}
                  </Text>
                </View>

                <Text style={styles.reportTypeTitle}>제보 유형</Text>
                <View style={styles.reportTypeContainer}>
                  {REPORT_TYPES.map((item) => {
                    const selected = selectedReportType === item.value;
                    return (
                      <TouchableOpacity
                        key={item.value}
                        style={[
                          styles.reportTypeButton,
                          selected && styles.reportTypeButtonSelected,
                        ]}
                        onPress={() => setSelectedReportType(item.value)}
                      >
                        <Text
                          style={[
                            styles.reportTypeText,
                            selected && styles.reportTypeTextSelected,
                          ]}
                        >
                          {item.label}
                        </Text>
                      </TouchableOpacity>
                    );
                  })}
                </View>
              </>
            )}

            <View style={styles.inputRow}>
              <TextInput 
                style={styles.chatInput} placeholder="주변 도로 상황을 공유해주세요..." placeholderTextColor="#888"
                value={chatInput} onChangeText={setChatInput} onSubmitEditing={sendChatMessage}
              />
              <TouchableOpacity style={styles.sendBtn} onPress={sendChatMessage}>
                <Text style={styles.btnText}>전송</Text>
              </TouchableOpacity>
            </View>
          </View>
        </KeyboardAvoidingView>
      </Modal>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#050505' },
  header: { paddingTop: 50, paddingBottom: 15, backgroundColor: '#111', alignItems: 'center', zIndex: 10 },
  headerTitle: { color: '#00FF80', fontSize: 20, fontWeight: 'bold' },
  subText: { color: '#ccc', fontSize: 14, marginTop: 5 },
  notificationBanner: { position: 'absolute', top: 100, left: '5%', width: '90%', backgroundColor: '#ffaa00', padding: 15, borderRadius: 8, zIndex: 20 },
  notificationText: { color: '#000', fontWeight: 'bold', fontSize: 14, textAlign: 'center' },
  map: { flex: 1 },
  footer: { padding: 15, backgroundColor: '#111' },
  buttonRow: { flexDirection: 'row', gap: 10, marginBottom: 10 },
  actionBtn: { padding: 15, borderRadius: 8, alignItems: 'center', justifyContent: 'center' },
  uploadButton: { padding: 15, borderRadius: 8, alignItems: 'center', justifyContent: 'center', backgroundColor: '#8a2be2' },
  btnText: { color: 'white', fontWeight: 'bold', fontSize: 15 },
  
  modalContainer: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(0,0,0,0.5)' },
  chatBox: { backgroundColor: '#1a1a1a', height: '72%', borderTopLeftRadius: 20, borderTopRightRadius: 20, padding: 15 },
  chatHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', paddingBottom: 15, borderBottomWidth: 1, borderColor: '#333' },
  chatTitle: { color: '#00d2ff', fontSize: 18, fontWeight: 'bold' },
  chatList: { flex: 1, marginVertical: 10 },
  msgBubble: { backgroundColor: '#333', padding: 10, borderRadius: 8, marginBottom: 10 },
  msgUser: { color: '#00FF80', fontSize: 12, fontWeight: 'bold', marginBottom: 3 },
  msgText: { color: '#fff', fontSize: 15 },
  msgTag: { color: '#ffaa00', fontSize: 12, marginTop: 5, fontStyle: 'italic' },
  selectedLaneBadge: { backgroundColor: '#ff3333', padding: 8, borderRadius: 5, marginBottom: 10 },
  reportTypeTitle: { color: '#ddd', fontSize: 13, fontWeight: 'bold', marginBottom: 7 },
  reportTypeContainer: { flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginBottom: 10 },
  reportTypeButton: { backgroundColor: '#333', borderWidth: 1, borderColor: '#555', paddingVertical: 7, paddingHorizontal: 9, borderRadius: 6 },
  reportTypeButtonSelected: { backgroundColor: '#ffaa00', borderColor: '#ffaa00' },
  reportTypeText: { color: '#ddd', fontSize: 11 },
  reportTypeTextSelected: { color: '#111', fontWeight: 'bold' },
  inputRow: { flexDirection: 'row', gap: 10, alignItems: 'center' },
  chatInput: { flex: 1, backgroundColor: '#333', color: '#fff', padding: 12, borderRadius: 8 },
  sendBtn: { backgroundColor: '#00FF80', padding: 12, borderRadius: 8, justifyContent: 'center' }
});
