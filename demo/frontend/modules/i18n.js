/**
 * Lightweight Bilingual (EN / VI) Dictionary & DOM Translator
 */
const STORAGE_KEY = 'floodlab_lang';

const DICT = {
  en: {
    'lang.toggleTitle': 'Switch language (EN / VI)',
    'topbar.logoSub': 'URBAN FLOOD DIGITAL TWIN',
    'topbar.studyArea': 'STUDY AREA <b>BELLINGE, ODENSE (EPSG:25832)</b>',
    'topbar.tilesReady': 'OGC 3D TILES · READY',
    'topbar.tilesLock': ' (LOCK)',
    'topbar.modeInit': 'INITIALIZING',
    'topbar.modeDb': 'POSTGIS CONNECTED',
    'topbar.modeDemo': 'DEMO MODE',

    'sidebar.title': '3D Flood Simulation',
    'sidebar.intro': 'Pick a storm severity (T = once every N years). The map jumps to peak flooding so you can compare depth and building damage.',
    'sidebar.scenariosHeading': 'Storm & Flood Scenarios',
    'sidebar.extrapBanner': '<strong>Illustrative Extrapolation:</strong> derived from <code>T=100y</code> terrain spreading (non-SWMM fallback); not for engineering design.',
    'sidebar.loadingScenarios': 'Loading scenarios...',
    'sidebar.timelineHeading': 'Timeline Playback',
    'sidebar.stepCount': 'Step {cur} / {total}',
    'sidebar.simTime': 'SIMULATION TIME',
    'sidebar.start': 'Start',
    'sidebar.peak': 'Peak',
    'sidebar.end': 'End',
    'sidebar.play': 'Play Simulation',
    'sidebar.pause': 'Pause',
    'sidebar.peakBtn': '⚡ Peak',
    'sidebar.peakTitle': 'Jump to scenario peak flood step',
    'sidebar.resetTitle': 'Reset to first timestep',
    'sidebar.speedTitle': 'Cycle playback speed (0.5×, 1×, 2×, 4×)',
    'sidebar.speedPrefix': 'Speed',

    'sidebar.layersHeading': '3D Layers',
    'sidebar.toggle': 'Toggle',
    'layer.water': 'Flood Water Surface (Depth Ramp)',
    'layer.buildings': '3D Buildings (Damage Styling)',
    'layer.lod': 'CityGML LOD',
    'layer.lodAuto': 'Auto',
    'layer.drains': 'Drainage Network (Pipes & Manholes)',
    'layer.terrain': '2.5D TIN Terrain (5m Contours)',
    'layer.verticalZ': 'Vertical Z',
    'layer.slope': 'Terrain Slope Gradient',
    'sidebar.sourceNotice': 'Coupled 1D–2D PySWMM hydrodynamic simulation results from PostGIS (EPSG:25832 / DVR90).',

    'scenario.extrapTag': 'EXTRAPOLATED',
    'scenario.freeOutfall': 'Free drainage',
    'scenario.rpBadge': 'T={rp}y',
    'scenario.duration': '{mins} min ({steps} steps)',
    'scenario.stepsOnly': '{steps} steps',
    'scenario.extrapHint': 'Illustrative terrain spreading fallback (non-SWMM).',
    'scenario.BELLINGE_HIST_2013_W.title': '2-Year Rain · Light (2013)',
    'scenario.BELLINGE_HIST_2013_W.desc': 'Real storm on 12/08/2013 (west side). Minor puddles, almost no building damage.',
    'scenario.BELLINGE_HIST_2021_E.title': '5-Year Rain · Moderate (2021)',
    'scenario.BELLINGE_HIST_2021_E.desc': 'Real storm on 09/08/2021 (east side). Localized street ponding up to ~0.35 m.',
    'scenario.BELLINGE_HIST_2012.title': '10-Year Rain · Heavy (2012)',
    'scenario.BELLINGE_HIST_2012.desc': 'Real cloudburst on 29/06/2012 across Bellinge (baseline event).',
    'scenario.BELLINGE_STORM_25YR.title': '25-Year Design Storm',
    'scenario.BELLINGE_STORM_25YR.desc': '2012 storm scaled 1.75×. Low-lying streets flood up to ~0.5 m; a few buildings affected.',
    'scenario.BELLINGE_STORM_100YR.title': '100-Year Extreme Storm',
    'scenario.BELLINGE_STORM_100YR.desc': '2012 storm scaled 2.6×. Widespread flooding across drainage basins; dozens of buildings hit.',
    'scenario.BELLINGE_STORM_250YR.title': '250-Year Severe Storm',
    'scenario.BELLINGE_STORM_250YR.desc': '2012 storm scaled 3.4×. Deep flooding (~0.8 m) with heavy sewer surcharge.',
    'scenario.BELLINGE_STORM_500YR.title': '500-Year Superstorm',
    'scenario.BELLINGE_STORM_500YR.desc': '2012 storm scaled 4.2×. Major inundation (~1.0 m) impacting ~80+ buildings.',
    'scenario.BELLINGE_STORM_1000YR.title': '1000-Year Catastrophic Storm',
    'scenario.BELLINGE_STORM_1000YR.desc': '2012 storm scaled 5.2×. Worst-case flood (~1.15 m) hitting 110+ buildings.',

    'map.loadingTitle': 'INITIALIZING CESIUM 3D GLOBE',
    'map.loadingDetail': 'Loading 2.5D TIN terrain and OGC 3D Tiles',
    'map.connectingTitle': 'CONNECTING TO POSTGIS & CESIUM GLOBE',
    'map.connectingDetail': 'Loading 2.5D TIN terrain, 3D buildings, and drainage network...',
    'map.buildingTitle': 'BUILDING 3D TERRAIN & INFRASTRUCTURE',
    'map.buildingDetail': 'Streaming OGC 3D Tiles and peak flood state...',
    'map.errorTitle': 'UNABLE TO INITIALIZE 3D MAP',
    'map.errorFallback': 'Please check backend service or network connection.',
    'map.errorNotice': '3D map initialization failed. Please check the backend terminal.',
    'map.titleHtml': 'Urban Inundation <span>Explorer</span>',
    'map.subtitleLoading': 'Study Area · Loading...',
    'map.subtitle': 'Study Area {w} × {h} m · {mode}',
    'map.modeDb': 'PostGIS Database',
    'map.modeDemo': 'Synthetic Demo',
    'map.viewTag': 'PERSPECTIVE <b>3D</b>',
    'map.zoomIn': 'Zoom in',
    'map.zoomOut': 'Zoom out',
    'map.resetCam': 'Reset camera view',
    'map.hintHtml': '<span class="hint-icon">⌘</span> Drag to rotate <span class="hint-sep">·</span> Scroll to zoom <span class="hint-sep">·</span> Click Building / Water / Pipe for details',
    'map.elevReadout': 'Ground Elev: -- m (DVR90) · Z×{scale}',
    'map.elevReadoutVal': 'Ground Elev: {elev} m (DVR90) · Z×{scale}',

    'legend.slopeTitle': 'TERRAIN SLOPE',
    'slope.summary': 'Avg {mean}° · Peak {max}°',
    'legend.flat': '0.0° (Flat)',
    'legend.title': '3D COLOR LEGEND',
    'legend.collapse': 'Collapse',
    'legend.expand': 'Expand',
    'legend.waterTitle': 'Flood Water Depth (0.05 m → ≥ 4.5 m)',
    'legend.waterNote': 'Cyan: shallow · Blue: deep · Violet → Crimson: severe. Click water surface to inspect exact depth.',
    'legend.elevTitle': 'Ground Elevation (DVR90)',
    'legend.contours': '5 m Contours',
    'legend.valleyRidge': 'Valley → Ridge',
    'legend.bldgTitle': '3D Building Damage Tiers',
    'legend.bldgSafe': 'Cream / Slate: Safe (Unflooded)',
    'legend.bldgYellow': '<b>Yellow</b>: Slight (1–20% damage)',
    'legend.bldgOrange': '<b>Orange</b>: Moderate (20–50% damage)',
    'legend.bldgRed': '<b>Red</b>: Severe (&gt; 50% damage)',
    'legend.drainTitle': 'Subsurface Drainage Network',
    'legend.pipeOk': 'Green Pipe: Normal (&lt; 75% load)',
    'legend.pipeWarn': 'Amber Pipe: Near Full (75–94% fill / 75–99% load)',
    'legend.pipeBackwater': 'Crimson Pipe: Full Backwater (≥ 95% fill)',
    'legend.pipeFull': 'Red Pipe (Thick): Flow Surcharged (≥ 100% load)',
    'legend.nodeOk': 'Pink Shaft: Normal Manhole',
    'legend.nodeSpill': 'Red Enlarged Shaft: Surcharging / Spilling',

    'metrics.title': 'Flood Metrics',
    'metrics.sub': 'Current timestep',
    'metrics.waterDepth': 'WATER DEPTH',
    'metrics.max': 'Max:',
    'metrics.avg': 'Avg:',
    'metrics.floodedArea': 'FLOODED AREA',
    'metrics.depthThreshold': 'Depth threshold ≥ 0.10 m',
    'metrics.affectedBldgs': 'AFFECTED BUILDINGS',
    'metrics.critical': 'Critical at risk:',
    'metrics.surchargedPipes': 'SURCHARGED PIPES',
    'metrics.peakQRatio': 'Peak Q/Qfull:',
    'metrics.peakQTitle': 'Pressurized flow Q vs gravity-full capacity Qfull (>1× = surcharged)',
    'metrics.pipeBreakdown': ' · Q:{flow} / Full:{backwater}',
    'usage.RESIDENTIAL': 'Residential',
    'usage.COMMERCIAL': 'Commercial / Retail',
    'usage.INDUSTRIAL': 'Industrial / Warehouse',
    'usage.HOSPITAL': 'Hospital / Healthcare',
    'usage.PUBLIC': 'Public Facility',
    'usage.OTHER': 'Other',
    'metrics.surchargedNodes': 'SURCHARGED MANHOLES',
    'metrics.maxSpill': 'Max spill:',
    'metrics.dataSource': 'DATA SOURCE',
    'metrics.checking': 'Checking...',
    'metrics.noData': 'No data',
    'metrics.sourceDb': 'PostGIS · Database',
    'metrics.sourceDemo': 'Synthetic Demo',
    'metrics.statePostgis': 'PostGIS · SWMM Coupled',
    'metrics.stateExtrap': 'Illustrative Extrapolation',
    'metrics.stateSynth': 'Synthetic 24-step',

    'popup.close': 'Close',
    'popup.bldgTitle': 'STRUCTURE DETAILS',
    'popup.usage': 'Usage',
    'popup.height': 'Height',
    'popup.roofForm': 'Roof Form',
    'popup.baseElev': 'Base Elevation',
    'popup.gridCell': 'Grid Cell',
    'popup.unassigned': 'Unassigned',
    'popup.cellWaterDepth': 'Cell Water Depth',
    'popup.wse': 'Water Surface Elev (DVR90)',
    'popup.groundDry': 'Ground Dry',
    'popup.structuralDamage': 'STRUCTURAL DAMAGE',
    'popup.submerged': 'Submerged',
    'popup.riskSafe': 'SAFE',
    'popup.riskSlight': 'SLIGHT (YELLOW)',
    'popup.riskModerate': 'MODERATE (ORANGE)',
    'popup.riskSevere': 'SEVERE (RED)',

    'popup.waterTitle': 'FLOOD DEPTH PROBE',
    'popup.gridCellPrefix': 'Grid Cell',
    'popup.groundElev': 'Ground Elevation',
    'popup.wseShort': 'Water Surface Elev',
    'popup.pointFloodDepth': 'Point Flood Depth',
    'popup.inundationSeverity': 'INUNDATION SEVERITY',
    'popup.sevShallow': 'Shallow',
    'popup.sevModerate': 'Moderate',
    'popup.sevDeep': 'Deep',
    'popup.sevVeryDeep': 'Very Deep (First-Floor)',
    'popup.sevCatastrophic': 'Catastrophic',

    'popup.pipeTitle': 'DRAINAGE CONDUIT (PIPE)',
    'popup.nodeTitle': 'MANHOLE / DRAINAGE INLET',
    'popup.crossSection': 'Cross-Section',
    'popup.length': 'Length',
    'popup.manningN': 'Manning n',
    'popup.flowVelocity': 'Flow Velocity',
    'popup.dischargeFlow': 'Discharge Flow',
    'popup.pipeWaterDepth': 'Pipe Water Depth',
    'popup.ofDiameter': 'of diameter',
    'popup.flowLoad': 'FLOW LOAD (Q/Qfull)',
    'popup.crossSectionFill': 'CROSS-SECTION FILL',
    'popup.status': 'Status',
    'popup.pipeNormal': 'NORMAL',
    'popup.pipeNearFull': 'NEAR FULL (AMBER)',
    'popup.pipeBackwater': 'FULL BACKWATER (CRIMSON)',
    'popup.pipeSurcharged': 'FLOW SURCHARGED (RED)',
    'popup.modeFree': 'FREE FLOW',
    'popup.modeHigh': 'HIGH LOAD',
    'popup.modeRisk': 'SURCHARGE RISK',
    'popup.modeOver': 'OVER CAPACITY',
    'popup.nodeType': 'Node Type',
    'popup.groundRim': 'Ground Rim (DVR90)',
    'popup.invertBase': 'Invert Base',
    'popup.shaftDrop': 'Shaft Drop',
    'popup.underground': 'm underground',
    'popup.piezoHead': 'Piezometric Head',
    'popup.surfaceSpill': 'Surface Spill',
    'popup.contained': 'Contained',
    'popup.inflowCapture': 'Inflow Capture',
    'popup.surchargePressure': 'SURCHARGE PRESSURE',
    'popup.overflowing': 'OVERFLOWING (RED)',
    'popup.rimStatus': 'Rim Status',
    'popup.rimExceeding': 'WATER EXCEEDING RIM',
    'popup.rimSubsurface': 'SUBSURFACE HEAD',
  },
  vi: {
    'lang.toggleTitle': 'Chuyển ngôn ngữ (EN / VI)',
    'topbar.logoSub': 'BẢN SAO SỐ NGẬP LỤT ĐÔ THỊ',
    'topbar.studyArea': 'KHU VỰC NGHIÊN CỨU <b>BELLINGE, ODENSE (EPSG:25832)</b>',
    'topbar.tilesReady': 'OGC 3D TILES · SẴN SÀNG',
    'topbar.tilesLock': ' (KHÓA)',
    'topbar.modeInit': 'ĐANG KHỞI TẠO',
    'topbar.modeDb': 'ĐÃ KẾT NỐI POSTGIS',
    'topbar.modeDemo': 'CHẾ ĐỘ DEMO',

    'sidebar.title': 'Mô phỏng Ngập lụt 3D',
    'sidebar.intro': 'Chọn mức độ trận mưa (chu kỳ lặp N năm/lần). Bản đồ tự nhảy tới lúc ngập sâu nhất để so sánh độ sâu và thiệt hại.',
    'sidebar.scenariosHeading': 'Kịch bản Mưa & Ngập',
    'sidebar.extrapBanner': '<strong>Ngoại suy minh họa:</strong> suy diễn lan truyền địa hình từ <code>T=100y</code> (không chạy SWMM); không dùng cho thiết kế kỹ thuật.',
    'sidebar.loadingScenarios': 'Đang tải kịch bản...',
    'sidebar.timelineHeading': 'Điều khiển Thời gian',
    'sidebar.stepCount': 'Bước {cur} / {total}',
    'sidebar.simTime': 'THỜI GIAN MÔ PHỎNG',
    'sidebar.start': 'Đầu',
    'sidebar.peak': 'Đỉnh',
    'sidebar.end': 'Cuối',
    'sidebar.play': 'Chạy mô phỏng',
    'sidebar.pause': 'Tạm dừng',
    'sidebar.peakBtn': '⚡ Đỉnh ngập',
    'sidebar.peakTitle': 'Nhảy tới bước đỉnh ngập của kịch bản',
    'sidebar.resetTitle': 'Quay về bước thời gian đầu tiên',
    'sidebar.speedTitle': 'Đổi tốc độ phát (0.5×, 1×, 2×, 4×)',
    'sidebar.speedPrefix': 'Tốc độ',

    'sidebar.layersHeading': 'Các lớp 3D',
    'sidebar.toggle': 'Bật/tắt',
    'layer.water': 'Mặt nước ngập (Thang độ sâu)',
    'layer.buildings': 'Công trình 3D (Màu thiệt hại)',
    'layer.lod': 'CityGML LOD',
    'layer.lodAuto': 'Tự động',
    'layer.drains': 'Mạng thoát nước (Cống & Hố ga)',
    'layer.terrain': 'Địa hình 2.5D TIN (Đồng mức 5m)',
    'layer.verticalZ': 'Phóng đại Z',
    'layer.slope': 'Độ dốc địa hình',
    'sidebar.sourceNotice': 'Kết quả mô phỏng thủy lực 1D–2D PySWMM từ PostGIS (EPSG:25832 / DVR90).',

    'scenario.extrapTag': 'NGOẠI SUY',
    'scenario.freeOutfall': 'Thoát tự do',
    'scenario.rpBadge': '{rp} năm',
    'scenario.duration': '{mins} phút ({steps} bước)',
    'scenario.stepsOnly': '{steps} bước',
    'scenario.extrapHint': 'Ngoại suy lan truyền địa hình minh họa (không qua SWMM).',
    'scenario.BELLINGE_HIST_2013_W.title': 'Mưa nhẹ · 2 năm/lần (2013)',
    'scenario.BELLINGE_HIST_2013_W.desc': 'Mưa thực tế 12/08/2013 (phía Tây). Chỉ đọng nước nhẹ, chưa ảnh hưởng nhà dân.',
    'scenario.BELLINGE_HIST_2021_E.title': 'Mưa vừa · 5 năm/lần (2021)',
    'scenario.BELLINGE_HIST_2021_E.desc': 'Mưa thực tế 09/08/2021 (phía Đông). Ngập cục bộ vài điểm tới ~0.35 m.',
    'scenario.BELLINGE_HIST_2012.title': 'Mưa lớn · 10 năm/lần (2012)',
    'scenario.BELLINGE_HIST_2012.desc': 'Trận mưa thực tế 29/06/2012 toàn khu Bellinge (mốc chuẩn mô phỏng).',
    'scenario.BELLINGE_STORM_25YR.title': 'Mưa thiết kế · 25 năm/lần',
    'scenario.BELLINGE_STORM_25YR.desc': 'Mưa 2012 tăng 1.75×. Ngập nhiều điểm trũng tới ~0.5 m, bắt đầu ảnh hưởng nhà.',
    'scenario.BELLINGE_STORM_100YR.title': 'Mưa cực đoan · 100 năm/lần',
    'scenario.BELLINGE_STORM_100YR.desc': 'Mưa 2012 tăng 2.6×. Ngập rộng nhiều lưu vực, hàng chục công trình bị ngập.',
    'scenario.BELLINGE_STORM_250YR.title': 'Mưa rất lớn · 250 năm/lần',
    'scenario.BELLINGE_STORM_250YR.desc': 'Mưa 2012 tăng 3.4×. Ngập sâu tới ~0.8 m, hệ thống cống quá tải nặng.',
    'scenario.BELLINGE_STORM_500YR.title': 'Siêu bão · 500 năm/lần',
    'scenario.BELLINGE_STORM_500YR.desc': 'Mưa 2012 tăng 4.2×. Ngập lớn tới ~1.0 m, hơn 80 công trình bị ảnh hưởng.',
    'scenario.BELLINGE_STORM_1000YR.title': 'Thảm họa · 1000 năm/lần',
    'scenario.BELLINGE_STORM_1000YR.desc': 'Mưa 2012 tăng 5.2×. Kịch bản xấu nhất (~1.15 m), hơn 110 công trình ngập.',

    'map.loadingTitle': 'ĐANG KHỞI TẠO BẢN ĐỒ 3D CESIUM',
    'map.loadingDetail': 'Đang tải địa hình 2.5D TIN và OGC 3D Tiles',
    'map.connectingTitle': 'ĐANG KẾT NỐI POSTGIS & CESIUM',
    'map.connectingDetail': 'Đang tải địa hình 2.5D TIN, công trình 3D và mạng thoát nước...',
    'map.buildingTitle': 'ĐANG DỰNG ĐỊA HÌNH 3D & HẠ TẦNG',
    'map.buildingDetail': 'Đang truyền OGC 3D Tiles và trạng thái đỉnh ngập...',
    'map.errorTitle': 'KHÔNG THỂ KHỞI TẠO BẢN ĐỒ 3D',
    'map.errorFallback': 'Vui lòng kiểm tra backend hoặc kết nối mạng.',
    'map.errorNotice': 'Khởi tạo bản đồ 3D thất bại. Vui lòng kiểm tra terminal backend.',
    'map.titleHtml': 'Khám phá Ngập lụt <span>Đô thị</span>',
    'map.subtitleLoading': 'Khu vực nghiên cứu · Đang tải...',
    'map.subtitle': 'Khu vực {w} × {h} m · {mode}',
    'map.modeDb': 'CSDL PostGIS',
    'map.modeDemo': 'Dữ liệu Demo',
    'map.viewTag': 'PHỐI CẢNH <b>3D</b>',
    'map.zoomIn': 'Phóng to',
    'map.zoomOut': 'Thu nhỏ',
    'map.resetCam': 'Đặt lại góc nhìn',
    'map.hintHtml': '<span class="hint-icon">⌘</span> Kéo để xoay <span class="hint-sep">·</span> Cuộn để thu phóng <span class="hint-sep">·</span> Nhấp Công trình / Nước / Cống để xem chi tiết',
    'map.elevReadout': 'Cao độ nền: -- m (DVR90) · Z×{scale}',
    'map.elevReadoutVal': 'Cao độ nền: {elev} m (DVR90) · Z×{scale}',

    'legend.slopeTitle': 'ĐỘ DỐC ĐỊA HÌNH',
    'slope.summary': 'TB {mean}° · Đỉnh {max}°',
    'legend.flat': '0.0° (Bằng phẳng)',
    'legend.title': 'CHÚ GIẢI MÀU 3D',
    'legend.collapse': 'Thu gọn',
    'legend.expand': 'Mở rộng',
    'legend.waterTitle': 'Độ sâu ngập (0.05 m → ≥ 4.5 m)',
    'legend.waterNote': 'Xanh ngọc: nông · Xanh dương: sâu · Tím → Đỏ thẫm: nghiêm trọng. Nhấp mặt nước để xem độ sâu chính xác.',
    'legend.elevTitle': 'Cao độ địa hình (DVR90)',
    'legend.contours': 'Đồng mức 5 m',
    'legend.valleyRidge': 'Thung lũng → Đỉnh đồi',
    'legend.bldgTitle': 'Mức thiệt hại Công trình 3D',
    'legend.bldgSafe': 'Kem / Xám: An toàn (Không ngập)',
    'legend.bldgYellow': '<b>Vàng</b>: Nhẹ (1–20% thiệt hại)',
    'legend.bldgOrange': '<b>Cam</b>: Trung bình (20–50% thiệt hại)',
    'legend.bldgRed': '<b>Đỏ</b>: Nặng (&gt; 50% thiệt hại)',
    'legend.drainTitle': 'Mạng lưới Thoát nước ngầm',
    'legend.pipeOk': 'Cống xanh lá: Bình thường (&lt; 75% tải)',
    'legend.pipeWarn': 'Cống vàng hổ phách: Gần đầy (75–94% đầy / 75–99% tải)',
    'legend.pipeBackwater': 'Cống đỏ thẫm: Đầy dềnh ngược (≥ 95% đầy)',
    'legend.pipeFull': 'Cống đỏ (Dày): Quá tải dòng chảy (≥ 100% tải)',
    'legend.nodeOk': 'Giếng hồng: Hố ga bình thường',
    'legend.nodeSpill': 'Giếng đỏ lớn: Quá tải / Tràn mặt',

    'metrics.title': 'Chỉ số Ngập lụt',
    'metrics.sub': 'Bước thời gian hiện tại',
    'metrics.waterDepth': 'ĐỘ SÂU NƯỚC',
    'metrics.max': 'Tối đa:',
    'metrics.avg': 'TB:',
    'metrics.floodedArea': 'DIỆN TÍCH NGẬP',
    'metrics.depthThreshold': 'Ngưỡng độ sâu ≥ 0.10 m',
    'metrics.affectedBldgs': 'CÔNG TRÌNH ẢNH HƯỞNG',
    'metrics.critical': 'Nguy cơ cao:',
    'metrics.surchargedPipes': 'CỐNG QUÁ TẢI',
    'metrics.peakQRatio': 'Đỉnh Q/Qđầy:',
    'metrics.peakQTitle': 'Lưu lượng có áp Q so với lưu lượng tự chảy đầy Qđầy (>1× = quá tải)',
    'metrics.pipeBreakdown': ' · Quá áp:{flow} / Đầy:{backwater}',
    'usage.RESIDENTIAL': 'Nhà ở',
    'usage.COMMERCIAL': 'Thương mại / Dịch vụ',
    'usage.INDUSTRIAL': 'Công nghiệp / Kho bãi',
    'usage.HOSPITAL': 'Bệnh viện / Y tế',
    'usage.PUBLIC': 'Công trình công cộng',
    'usage.OTHER': 'Khác',
    'metrics.surchargedNodes': 'HỐ GA TRÀN',
    'metrics.maxSpill': 'Tràn tối đa:',
    'metrics.dataSource': 'NGUỒN DỮ LIỆU',
    'metrics.checking': 'Đang kiểm tra...',
    'metrics.noData': 'Chưa có dữ liệu',
    'metrics.sourceDb': 'PostGIS · CSDL thật',
    'metrics.sourceDemo': 'Demo giả lập',
    'metrics.statePostgis': 'PostGIS · Kết hợp SWMM',
    'metrics.stateExtrap': 'Ngoại suy minh họa',
    'metrics.stateSynth': 'Giả lập 24 bước',

    'popup.close': 'Đóng',
    'popup.bldgTitle': 'CHI TIẾT CÔNG TRÌNH',
    'popup.usage': 'Công năng',
    'popup.height': 'Chiều cao',
    'popup.roofForm': 'Kiểu mái',
    'popup.baseElev': 'Cao độ nền',
    'popup.gridCell': 'Ô lưới',
    'popup.unassigned': 'Chưa gán',
    'popup.cellWaterDepth': 'Độ sâu nước tại ô',
    'popup.wse': 'Mực nước (DVR90)',
    'popup.groundDry': 'Nền khô',
    'popup.structuralDamage': 'THIỆT HẠI KẾT CẤU',
    'popup.submerged': 'Ngập',
    'popup.riskSafe': 'AN TOÀN',
    'popup.riskSlight': 'NHẸ (VÀNG)',
    'popup.riskModerate': 'TRUNG BÌNH (CAM)',
    'popup.riskSevere': 'NẶNG (ĐỎ)',

    'popup.waterTitle': 'ĐO ĐỘ SÂU NGẬP',
    'popup.gridCellPrefix': 'Ô lưới',
    'popup.groundElev': 'Cao độ nền',
    'popup.wseShort': 'Mực nước',
    'popup.pointFloodDepth': 'Độ sâu ngập tại điểm',
    'popup.inundationSeverity': 'MỨC ĐỘ NGẬP',
    'popup.sevShallow': 'Nông',
    'popup.sevModerate': 'Trung bình',
    'popup.sevDeep': 'Sâu',
    'popup.sevVeryDeep': 'Rất sâu (Ngập tầng 1)',
    'popup.sevCatastrophic': 'Thảm họa',

    'popup.pipeTitle': 'ĐƯỜNG CỐNG THOÁT NƯỚC',
    'popup.nodeTitle': 'HỐ GA / CỬA THU NƯỚC',
    'popup.crossSection': 'Mặt cắt',
    'popup.length': 'Chiều dài',
    'popup.manningN': 'Hệ số nhám Manning n',
    'popup.flowVelocity': 'Vận tốc dòng chảy',
    'popup.dischargeFlow': 'Lưu lượng xả',
    'popup.pipeWaterDepth': 'Độ sâu nước trong cống',
    'popup.ofDiameter': 'đường kính',
    'popup.flowLoad': 'TẢI DÒNG CHẢY (Q/Qfull)',
    'popup.crossSectionFill': 'ĐỘ ĐẦY MẶT CẮT',
    'popup.status': 'Trạng thái',
    'popup.pipeNormal': 'BÌNH THƯỜNG',
    'popup.pipeNearFull': 'GẦN ĐẦY (HỔ PHÁCH)',
    'popup.pipeBackwater': 'ĐẦY DỀNH NGƯỢC (ĐỎ THẪM)',
    'popup.pipeSurcharged': 'QUÁ TẢI DÒNG CHẢY (ĐỎ)',
    'popup.modeFree': 'CHẢY TỰ DO',
    'popup.modeHigh': 'TẢI CAO',
    'popup.modeRisk': 'NGUY CƠ TRÀN',
    'popup.modeOver': 'VƯỢT CÔNG SUẤT',
    'popup.nodeType': 'Loại hố ga',
    'popup.groundRim': 'Cao độ miệng (DVR90)',
    'popup.invertBase': 'Cao độ đáy',
    'popup.shaftDrop': 'Chiều sâu giếng',
    'popup.underground': 'm dưới đất',
    'popup.piezoHead': 'Cột nước áp lực',
    'popup.surfaceSpill': 'Tràn mặt đất',
    'popup.contained': 'Nằm trong cống',
    'popup.inflowCapture': 'Lưu lượng thu vào',
    'popup.surchargePressure': 'ÁP LỰC QUÁ TẢI',
    'popup.overflowing': 'ĐANG TRÀN (ĐỎ)',
    'popup.rimStatus': 'Trạng thái miệng ga',
    'popup.rimExceeding': 'NƯỚC VƯỢT MIỆNG GA',
    'popup.rimSubsurface': 'MỰC NƯỚC NGẦM',
  },
};

function readSavedLang() {
  try {
    if (typeof localStorage !== 'undefined') {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved === 'vi' || saved === 'en') return saved;
    }
  } catch {
    // Ignore storage access errors in restricted environments
  }
  return 'en';
}

let currentLang = readSavedLang();

export function getLang() {
  return currentLang;
}

export function t(key, vars = null) {
  const table = DICT[currentLang] || DICT.en;
  let text = table[key] ?? DICT.en[key] ?? key;
  if (vars) {
    for (const [k, v] of Object.entries(vars)) {
      text = text.replaceAll(`{${k}}`, String(v));
    }
  }
  return text;
}

export function applyTranslations(root = typeof document !== 'undefined' ? document : null) {
  if (!root) return;
  if (typeof document !== 'undefined' && document.documentElement) {
    document.documentElement.lang = currentLang;
  }
  root.querySelectorAll('[data-i18n]').forEach((el) => {
    el.textContent = t(el.dataset.i18n);
  });
  root.querySelectorAll('[data-i18n-html]').forEach((el) => {
    el.innerHTML = t(el.dataset.i18nHtml);
  });
  root.querySelectorAll('[data-i18n-title]').forEach((el) => {
    el.setAttribute('title', t(el.dataset.i18nTitle));
  });
  root.querySelectorAll('[data-i18n-aria]').forEach((el) => {
    el.setAttribute('aria-label', t(el.dataset.i18nAria));
  });
  root.querySelectorAll('[data-lang-opt]').forEach((el) => {
    el.classList.toggle('active', el.dataset.langOpt === currentLang);
  });
}

export function setLang(lang) {
  currentLang = lang === 'vi' ? 'vi' : 'en';
  try {
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem(STORAGE_KEY, currentLang);
    }
  } catch {
    // Ignore storage access errors
  }
  applyTranslations();
  return currentLang;
}

export function toggleLang() {
  return setLang(currentLang === 'en' ? 'vi' : 'en');
}

export function getScenarioCopy(sc) {
  const titleKey = `scenario.${sc.id}.title`;
  const descKey = `scenario.${sc.id}.desc`;
  const table = DICT[currentLang] || DICT.en;

  const title = table[titleKey] || sc.name;
  const desc = table[descKey] || sc.subtitle || sc.description || '';
  const rpBadge = sc.return_period
    ? t('scenario.rpBadge', { rp: sc.return_period })
    : (sc.intensity ? `${sc.intensity}×` : '');

  const rawTide = String(sc.tide_regime || '').trim();
  const outfall = (!rawTide || rawTide === 'Free Outfall' || rawTide === 'FREE_OUTFALL')
    ? t('scenario.freeOutfall')
    : rawTide;

  const steps = Number(sc.total_steps || 24);
  const dt = Number(sc.dt_seconds || 0);
  const duration = dt > 0
    ? t('scenario.duration', { mins: Math.max(1, Math.round((steps * dt) / 60)), steps })
    : t('scenario.stepsOnly', { steps });

  return { title, desc, rpBadge, outfall, duration };
}
