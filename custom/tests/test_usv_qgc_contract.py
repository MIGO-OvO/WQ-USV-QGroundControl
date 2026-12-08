import json
import re
import shutil
import subprocess
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE_ROOT = REPO_ROOT.parent
OLD_STATUS_THREE_TEXT = "载荷故障，" + "请检查采样模块"

PAYLOAD_NAMED_VALUE_FIELDS = {
    "USV_VOLT": ("voltage", "voltage"),
    "USV_ABS": ("absorbance", "absorbance"),
    "PUMP_X": ("pump_x", "pumpX"),
    "PUMP_Y": ("pump_y", "pumpY"),
    "PUMP_Z": ("pump_z", "pumpZ"),
    "PUMP_A": ("pump_a", "pumpA"),
    "USV_STAT": ("status", "status"),
    "USV_PKT": ("pkt_count", "packetCount"),
    "USV_STEP": ("automation_step", "stepCurrent"),
    "USV_STOT": ("automation_total", "stepTotal"),
    "USV_LOOP": ("loop_current", "loopCurrent"),
    "USV_LTOT": ("loop_total", "loopTotal"),
    "USV_ADS": ("ads_state", "adsState"),
    "USV_PROTO": ("protocol_version", "protocolVersion"),
    "USV_SCNT": ("sample_count", "sampleCount"),
    "USV_PERR": ("pid_error", "pidError"),
    "USV_PMOD": ("pid_mode", "pidMode"),
    "USV_BSET": ("baseline_set", "baselineSet"),
    "USV_REF": ("reference_voltage", "referenceVoltage"),
    "USV_BASE": ("baseline_voltage", "baselineVoltage"),
    "USV_VLD": ("spectrometer_valid", "spectrometerValid"),
    "USV_JTMP": ("jetson_temp", "jetsonTemp"),
    "USV_ETMP": ("detector_temp", "detectorTemp"),
    "USV_JCPU": ("jetson_cpu", "jetsonCpu"),
    "USV_JMEM": ("jetson_memory", "jetsonMemory"),
    "USV_EHEAP": ("detector_heap", "detectorHeap"),
}


class USVQGCContractTests(unittest.TestCase):
    def test_single_mission_entry_and_background_setting(self):
        toolbar = (REPO_ROOT / "custom/res/USVFlyViewToolBar.qml").read_text(encoding="utf-8")
        navigation = (REPO_ROOT / "custom/res/USVCockpitNavigationControls.qml").read_text(encoding="utf-8")
        self.assertEqual(toolbar.count("onClicked: control.cockpitController.startMission()"), 1)
        self.assertNotIn("startMission()", navigation)
        for title in ("航行", "规划", "数据", "设置", "QGroundControl | 无人船作业"):
            self.assertNotIn(f'qsTr("{title}")', toolbar)
        settings = json.loads((REPO_ROOT / "src/Settings/App.SettingsGroup.json").read_text(encoding="utf-8"))
        fact = next(item for item in settings["QGC.MetaData.Facts"] if item["name"] == "usvBackgroundTransparency")
        self.assertEqual((fact["min"], fact["max"], fact["default"]), (0, 100, 50))

    def test_cockpit_toolbar_is_connected_and_native_instruments_are_kept(self):
        mappings = {entry.attrib.get("alias") for entry in ET.parse(REPO_ROOT / "custom/custom.qrc").iter("file")}
        self.assertIn("FlyViewToolBar.qml", mappings)
        self.assertNotIn("FlyViewBottomRightRowLayout.qml", mappings)
        options = (REPO_ROOT / "custom/src/USVOptions.h").read_text(encoding="utf-8")
        self.assertIn("bool showInstrumentPanel() const override { return true; }", options)
        toolbar = (REPO_ROOT / "custom/res/USVFlyViewToolBar.qml").read_text(encoding="utf-8")
        self.assertIn("GuidedActionConfirm", toolbar)
        self.assertIn("MainStatusIndicator", toolbar)
        self.assertIn("USVSystemStatusBar", toolbar)

    def test_workflow_dock_geometry_respects_native_controls(self):
        self._run_qml_functions("USVFlyViewLayout.js", ["workflowDock"], '''
            const assert = require('node:assert/strict');
            const native = {leftEdgeTopInset: 63, leftEdgeCenterInset: 63,
                rightEdgeBottomInset: 195, bottomEdgeRightInset: 230,
                bottomEdgeCenterInset: 230};
            const beside = workflowDock(1280, 658, 9, native);
            assert.equal(beside.lifted, false);
            assert.equal(beside.bottom, 13.5);
            assert.ok(beside.x + beside.width < 1280 - 195);
            const cramped = workflowDock(720, 540, 9, native);
            assert.equal(cramped.lifted, true);
            assert.ok(cramped.bottom > 230);
            const pip = {...native, leftEdgeBottomInset: 270, bottomEdgeLeftInset: 170};
            const alongsidePip = workflowDock(1280, 658, 9, pip);
            assert.ok(alongsidePip.x > 270);
            for (const font of [8, 9, 12.6, 16]) {
                for (const width of [640, 900, 1280, 1920]) {
                    for (const obstacles of [native, pip, null,
                        {...native, leftEdgeBottomInset: 420, rightEdgeBottomInset: 420}]) {
                        const dock = workflowDock(width, 720, font, obstacles);
                        assert.ok(dock.x >= 0 && dock.width >= 0 && dock.maxHeight >= 0);
                        assert.ok(dock.x + dock.width <= width);
                        assert.ok(dock.bottom + dock.maxHeight <= 720);
                    }
                }
            }
            ''')

    def test_ownership_initializer_contains_every_fact_exactly_once(self):
        source = (REPO_ROOT / 'custom/src/USVPayloadFactGroup.cc').read_text(encoding='utf-8')
        header = (REPO_ROOT / 'custom/src/USVPayloadFactGroup.h').read_text(encoding='utf-8')
        function = source.split('void USVPayloadFactGroup::_markFactsCppOwned()', 1)[1].split(
            'void USVPayloadFactGroup::handleMessage', 1)[0]
        size, initializer = re.search(r'std::array<Fact\*,\s*(\d+)> facts = \{(.*?)\};', function, re.S).groups()
        owned = re.findall(r'&(_\w+Fact)', initializer)
        declared = re.findall(r'\bFact\s+(_\w+Fact)\s*;', header)
        self.assertEqual(len(owned), int(size))
        self.assertEqual(len(owned), len(set(owned)))
        self.assertEqual(set(owned), set(declared))
        self.assertIn('_loopCurrentFact', owned)
        self.assertIn('_loopTotalFact', owned)

    def _run_qml_functions(self, file_name, functions, script):
        node = shutil.which('node')
        if not node:
            self.skipTest('Node.js required to execute QML JavaScript contracts')
        source = (REPO_ROOT / 'custom/res' / file_name).read_text(encoding='utf-8')
        bodies = []
        for name in functions:
            match = re.search(r'^([ \t]*)function ' + re.escape(name) + r'\([^\n]*\) \{.*?^\1\}', source, re.S | re.M)
            self.assertIsNotNone(match, name)
            bodies.append(match.group(0))
        subprocess.run([node, '-e', '\n'.join(bodies) + '\n' + script], check=True,
                       capture_output=True, text=True, timeout=10)

    def test_loop_display_state_matrix_executes_real_qml_function(self):
        layout = (REPO_ROOT / 'custom/res/USVFlyViewLayout.js').read_text(encoding='utf-8')
        constants = dict((name, int(value)) for name, value in re.findall(r'var (Status\w+) = (\d+)', layout))
        self._run_qml_functions('USVSamplingDataView.qml', ['_valueOrDefault', '_loopProgressText'],
            'var USVLayout = ' + json.dumps(constants) + ';\n' + '''
            const assert = require('node:assert/strict');
            var SDTokens = {PidIdle: 0, PidRunning: 1};
            var _linkOk = true, payloadStatus = 0, _pidModeFact = {value: 0};
            var _loopCurrentFact = {value: 1}, _loopTotalFact = {value: 1};
            assert.equal(_loopProgressText(), '--');
            _pidModeFact.value = 1; payloadStatus = USVLayout.StatusSampling;
            _loopCurrentFact.value = 2; _loopTotalFact.value = 5;
            assert.equal(_loopProgressText(), '2/5');
            payloadStatus = USVLayout.StatusPaused;
            assert.equal(_loopProgressText(), '2/5');
            payloadStatus = USVLayout.StatusSampling;
            _loopCurrentFact.value = 12; _loopTotalFact.value = 0;
            assert.equal(_loopProgressText(), '12/∞');
            for (const state of [0, 3, 9, 12, 13]) {
                payloadStatus = state;
                assert.equal(_loopProgressText(), '--');
            }
            payloadStatus = USVLayout.StatusSampling; _linkOk = false;
            assert.equal(_loopProgressText(), '--');
            _linkOk = true; _pidModeFact.value = 2;
            assert.equal(_loopProgressText(), '--');
            ''')

    def test_uncalibrated_angles_execute_every_display_formatter(self):
        for filename, function, calibrated in (
                ('USVSamplingDataView.qml', '_formatPump', '12.3'),
                ('USVPayloadPanel.qml', '_pumpString', '12.3°')):
            with self.subTest(filename=filename):
                self._run_qml_functions(filename, [function], '''
                    const assert = require('node:assert/strict');
                    var _linkOk = true;
                    function qsTr(text) { return text; }
                    const format = ''' + function + ''';
                    assert.equal(format({value: -1}), '未校准');
                    assert.equal(format(null), '--');
                    assert.equal(format({value: 12.3}), ''' + json.dumps(calibrated) + ''');
                    ''')
        self._run_qml_functions('USVOperationsState.qml', ['payloadMetric'], '''
            const assert = require('node:assert/strict');
            var payload = {};
            function qsTr(text) { return text; }
            function fresh(name) { return true; }
            function factNumber(fact, fallback) { return fact ? fact.value : fallback; }
            function metric(fact, digits, suffix) { return fact.value.toFixed(digits) + suffix; }
            for (const name of ['pumpX', 'pumpY', 'pumpZ', 'pumpA']) {
                payload[name] = {value: -1};
                assert.equal(payloadMetric(name, 1, '°'), '未校准');
                payload[name].value = 12.3;
                assert.equal(payloadMetric(name, 1, '°'), '12.3°');
            }
            ''')
        detail = (REPO_ROOT / 'custom/res/USVPayloadDetailPanel.qml').read_text(encoding='utf-8')
        expression = re.search(r'^\s*text: (.*Number\(modelData.fact.value\).*)$', detail, re.M).group(1)
        self._run_qml_functions('USVPayloadDetailPanel.qml', [], '''
            const assert = require('node:assert/strict');
            var modelData = {fact: {value: -1}};
            function qsTr(text) { return text; }
            assert.equal(eval(''' + json.dumps(expression) + '''), '未校准');
            modelData.fact.value = 12.3;
            assert.equal(eval(''' + json.dumps(expression) + '''), '12.3°');
            ''')

    def test_android_forwards_explicit_speech_setting_to_each_abi(self):
        source = (REPO_ROOT / 'cmake/platform/Android.cmake').read_text(encoding='utf-8')
        forwarded = re.search(r'list\(APPEND QT_ANDROID_MULTI_ABI_FORWARD_VARS ([^)]+)\)', source).group(1).split()
        self.assertIn('DISABLE_SPEECH', forwarded)

    def test_spectro_timeout_is_per_command_and_late_ack_does_not_clear_another(self):
        source = (REPO_ROOT / 'custom/res/USVPayloadPanel.qml').read_text(encoding='utf-8')
        self.assertIn('interval: _commandTimeoutFor(_pendingCommand)', source)
        self.assertIn('root._commandTimeoutFor(root._pendingCommand)', source)
        self._run_qml_functions('USVPayloadPanel.qml', ['_commandTimeoutFor', '_clearPendingCommand'], '''
            const assert = require('node:assert/strict');
            var _cmdSpectroStart = 31018, _cmdStop = 31011, _cmdStopSurvey = 31016,
                _cmdSpectroStop = 31019, _commandTimeoutMs = 5000;
            assert.equal(_commandTimeoutFor(31010), 5000);
            for (const stop of [31011, 31016, 31019])
                assert.equal(_commandTimeoutFor(stop), 15000);
            assert.equal(_commandTimeoutFor(31018), 40000);
            var _pendingCommand = 31019;
            var commandTimeoutTimer = {stop() {throw Error('new timer stopped by old ACK');}};
            _clearPendingCommand(31018);
            assert.equal(_pendingCommand, 31019);
            ''')

    def test_fact_group_declares_and_parses_baseline_and_detector_valid_facts(self):
        header = (REPO_ROOT / "custom" / "src" / "USVPayloadFactGroup.h").read_text(encoding="utf-8")
        source = (REPO_ROOT / "custom" / "src" / "USVPayloadFactGroup.cc").read_text(encoding="utf-8")
        metadata = (REPO_ROOT / "custom" / "res" / "USVPayloadFactGroup.json").read_text(encoding="utf-8")

        for fact_name in (
            "baselineSet",
            "referenceVoltage",
            "baselineVoltage",
            "spectrometerValid",
            "jetsonTemp",
            "detectorTemp",
            "jetsonCpu",
            "jetsonMemory",
            "detectorHeap",
            "loopCurrent",
            "loopTotal",
        ):
            self.assertIn(fact_name, header)
            self.assertIn(fact_name, metadata)
        for mav_name in ("USV_BSET", "USV_REF", "USV_BASE", "USV_VLD", "USV_JTMP", "USV_ETMP", "USV_JCPU", "USV_JMEM", "USV_EHEAP"):
            self.assertIn(mav_name, source)

    def test_ui_exposes_detector_baseline_sampling_and_survey_workflow(self):
        payload_panel = (REPO_ROOT / "custom" / "res" / "USVPayloadPanel.qml").read_text(encoding="utf-8")
        action_bar = (REPO_ROOT / "custom" / "res" / "USVActionBar.qml").read_text(encoding="utf-8")
        operations_panel = (REPO_ROOT / "custom" / "res" / "USVOperationsPanel.qml").read_text(encoding="utf-8")
        actions = json.loads((REPO_ROOT / "custom" / "res" / "actions" / "usv_actions.json").read_text(encoding="utf-8"))
        action_cmds = {entry["mavCmd"] for entry in actions["actions"]}

        for cmd in (31010, 31015, 31016, 31017, 31018, 31019):
            self.assertIn(f"_cmd", payload_panel)
            self.assertIn(str(cmd), payload_panel)
            self.assertIn(str(cmd), operations_panel)
            self.assertIn(cmd, action_cmds)
        command_controller = (REPO_ROOT / "custom" / "res" / "USVPayloadCommandController.qml").read_text(encoding="utf-8")
        self.assertIn("param1", command_controller)
        self.assertIn("baselineSet", payload_panel)
        self.assertIn("spectrometerValid", payload_panel)
        self.assertIn("启动信号采集", payload_panel)
        self.assertIn("设基线", payload_panel)
        self.assertIn("开始点采样", payload_panel)
        self.assertIn("任务前准备", payload_panel)
        self.assertIn("飞控连接", payload_panel)
        self.assertIn("载荷链路", payload_panel)
        self.assertIn("有效信号", payload_panel)
        self.assertIn("_readyForPointSample", payload_panel)
        self.assertIn("!!vehicle && _linkOk && spectrometerValid && baselineSet && _canStartPointSample", payload_panel)
        self.assertNotIn('_canStartPointSample ? qsTr("可执行")', payload_panel)
        self.assertNotIn("任务已上传", payload_panel)
        self.assertNotIn("vehicle.sendCommand(_payloadCompId, cmdId, true", payload_panel)
        self.assertNotIn(OLD_STATUS_THREE_TEXT, payload_panel)
        self.assertNotIn(OLD_STATUS_THREE_TEXT, action_bar)

    def test_status_three_is_task_failure_not_hardware_fault(self):
        layout = (REPO_ROOT / "custom" / "res" / "USVFlyViewLayout.js").read_text(encoding="utf-8")
        payload_panel = (REPO_ROOT / "custom" / "res" / "USVPayloadPanel.qml").read_text(encoding="utf-8")
        fly_layer = (REPO_ROOT / "custom" / "res" / "USVFlyViewCustomLayer.qml").read_text(encoding="utf-8")
        summary_strip = (REPO_ROOT / "custom" / "res" / "USVPayloadSummaryStrip.qml").read_text(encoding="utf-8")
        data_tokens = (REPO_ROOT / "custom" / "res" / "USVSamplingDataTokens.js").read_text(encoding="utf-8")
        data_view = (REPO_ROOT / "custom" / "res" / "USVSamplingDataView.qml").read_text(encoding="utf-8")
        metadata = json.loads((REPO_ROOT / "custom" / "res" / "USVPayloadFactGroup.json").read_text(encoding="utf-8"))
        status_fact = next(entry for entry in metadata["QGC.MetaData.Facts"] if entry["name"] == "status")

        self.assertIn('case StatusFault: return "任务失败"', layout)
        self.assertIn("USVLayout.statusText(payloadStatus)", payload_panel)
        operations_state = (REPO_ROOT / "custom" / "res" / "USVOperationsState.qml").read_text(encoding="utf-8")
        self.assertIn("采样任务异常，请检查载荷；任务未确认完成", operations_state)
        self.assertIn("USVLayout.statusText(payloadStatus)", summary_strip)
        self.assertIn("USVLayout.statusText(payloadStatus)", data_view)
        self.assertNotIn("function statusText(st)", payload_panel)
        self.assertNotIn("function statusText(st)", summary_strip)
        self.assertNotIn("function statusText(status)", data_tokens)
        self.assertNotIn("SDTokens.statusText", data_view)
        self.assertIn("任务失败", status_fact["enumStrings"].split(",")[3])
        self.assertNotIn(OLD_STATUS_THREE_TEXT, fly_layer)
        self.assertNotIn("故障", status_fact["enumStrings"].split(",")[3])
        self.assertNotIn('return qsTr("故障")', payload_panel)
        self.assertNotIn('return qsTr("故障")', summary_strip)

    def test_layout_declares_surveying_status_and_absorbance_gate(self):
        layout = (REPO_ROOT / "custom" / "res" / "USVFlyViewLayout.js").read_text(encoding="utf-8")
        tokens = (REPO_ROOT / "custom" / "res" / "USVSamplingDataTokens.js").read_text(encoding="utf-8")
        data_view = (REPO_ROOT / "custom" / "res" / "USVSamplingDataView.qml").read_text(encoding="utf-8")

        self.assertIn("StatusSurveying = 14", layout)
        self.assertIn("shouldSampleAbsorbance", layout)
        self.assertIn("baselineSet", data_view)
        self.assertIn("shouldSampleAbsorbance", data_view)
        self.assertNotIn("SDTokens.Status", data_view)

    def test_payload_named_value_fields_match_across_ros_firmware_and_qgc(self):
        required = [WORKSPACE_ROOT / "src/usv_ros/scripts/usv_mavlink_router_bridge.py",
                    WORKSPACE_ROOT / "ardupilot-usv/Rover/GCS_MAVLink_Rover.cpp",
                    WORKSPACE_ROOT / "ardupilot-usv/Rover/sensors.cpp",
                    WORKSPACE_ROOT / "ardupilot-usv/Rover/Rover.h"]
        if not all(path.exists() for path in required):
            self.skipTest("Cross-repository verification requires the complete usv_ws checkout")
        bridge = (WORKSPACE_ROOT / "src" / "usv_ros" / "scripts" / "usv_mavlink_router_bridge.py").read_text(encoding="utf-8")
        firmware_cache = (WORKSPACE_ROOT / "ardupilot-usv" / "Rover" / "GCS_MAVLink_Rover.cpp").read_text(encoding="utf-8")
        firmware_forward = (WORKSPACE_ROOT / "ardupilot-usv" / "Rover" / "sensors.cpp").read_text(encoding="utf-8")
        rover_header = (WORKSPACE_ROOT / "ardupilot-usv" / "Rover" / "Rover.h").read_text(encoding="utf-8")
        qgc_source = (REPO_ROOT / "custom" / "src" / "USVPayloadFactGroup.cc").read_text(encoding="utf-8")
        metadata = json.loads((REPO_ROOT / "custom" / "res" / "USVPayloadFactGroup.json").read_text(encoding="utf-8"))
        fact_names = {entry["name"] for entry in metadata["QGC.MetaData.Facts"]}

        for mav_name, (firmware_member, qgc_fact) in PAYLOAD_NAMED_VALUE_FIELDS.items():
            with self.subTest(mav_name=mav_name):
                self.assertIn(mav_name, bridge)
                cache_header = (WORKSPACE_ROOT / 'ardupilot-usv/Rover/USVPayload.h').read_text(encoding='utf-8')
                self.assertIn(mav_name, cache_header)
                self.assertIn('usv_payload.update(', firmware_cache)
                self.assertIn('USVPayload::name(', firmware_cache)
                self.assertIn('link->send_usv_payload()', firmware_forward)
                self.assertIn('USVPayload usv_payload', rover_header)
                self.assertIn(mav_name, qgc_source)
                self.assertIn(qgc_fact, fact_names)

    def test_custom_readme_scopes_px4_support_to_ui_layer(self):
        readme = (REPO_ROOT / "custom" / "README.md").read_text(encoding="utf-8")

        self.assertIn("PX4 | 1.14+ | ⚠️ UI 兼容", readme)
        self.assertIn("完整 USV 采样 mission 闭环当前以 ArduRover 定制固件为准", readme)
        self.assertNotIn("| PX4 | 1.14+ | ✅ 完全支持 |", readme)

    def test_sampling_data_view_avoids_qtcharts_heap_sensitive_series_mutation(self):
        data_view = (REPO_ROOT / "custom" / "res" / "USVSamplingDataView.qml").read_text(encoding="utf-8")

        self.assertNotIn("import QtCharts", data_view)
        self.assertNotIn("ChartView", data_view)
        self.assertNotIn("LineSeries", data_view)
        self.assertNotIn(".remove(0)", data_view)
        self.assertIn("Canvas", data_view)
        self.assertIn("_voltagePoints", data_view)
        self.assertIn("_absorbancePoints", data_view)
        self.assertIn("requestPaint", data_view)

    def test_sampling_data_view_has_quiet_teardown_path(self):
        data_view = (REPO_ROOT / "custom" / "res" / "USVSamplingDataView.qml").read_text(encoding="utf-8")
        custom_qml = "\n".join(
            path.read_text(encoding="utf-8")
            for path in (REPO_ROOT / "custom" / "res").glob("*.qml")
        )

        self.assertNotIn("Component.onDestruction", data_view)
        self.assertNotIn("onWidthChanged: requestPaint()", data_view)
        self.assertNotIn("onHeightChanged: requestPaint()", data_view)
        self.assertIn("property bool _pageActive: true", data_view)
        self.assertIn("function prepareForUnload()", data_view)
        self.assertIn("sampleTimer.stop()", data_view)
        self.assertIn("durationTimer.stop()", data_view)
        self.assertIn("running: root._pageActive && root._hasPayloadGroup", data_view)
        self.assertIn("function _requestChartPaint()", data_view)
        self.assertIn("if (!root._pageActive)", data_view)
        self.assertEqual(data_view.count("chartCanvas.requestPaint()"), 1)
        self.assertNotIn("import QtCharts", custom_qml)
        self.assertNotIn("ChartView", custom_qml)
        self.assertNotIn("LineSeries", custom_qml)

    def test_main_window_prepares_tool_page_before_loader_unload(self):
        main_window = (REPO_ROOT / "src" / "UI" / "MainWindow.qml").read_text(encoding="utf-8")

        self.assertIn("function _prepareToolDrawerItemForUnload()", main_window)
        self.assertIn("prepareForUnload", main_window)
        self.assertIn("_prepareToolDrawerItemForUnload()", main_window)
        self.assertLess(
            main_window.index("_prepareToolDrawerItemForUnload()"),
            main_window.index('toolDrawerLoader.source = ""'),
        )

    def test_usv_payload_member_facts_are_cpp_owned(self):
        header = (REPO_ROOT / "custom" / "src" / "USVPayloadFactGroup.h").read_text(encoding="utf-8")
        source = (REPO_ROOT / "custom" / "src" / "USVPayloadFactGroup.cc").read_text(encoding="utf-8")

        self.assertIn("void _markFactsCppOwned();", header)
        self.assertIn("#include <QtQml/QQmlEngine>", source)
        self.assertIn("USVPayloadFactGroup::_markFactsCppOwned()", source)
        self.assertIn("_markFactsCppOwned();", source)
        self.assertIn("const std::array<Fact*, 27> facts", source)
        self.assertIn("QQmlEngine::setObjectOwnership", source)
        self.assertIn("QQmlEngine::CppOwnership", source)

        for fact_member in (
            "_voltageFact",
            "_absorbanceFact",
            "_pumpXFact",
            "_pumpYFact",
            "_pumpZFact",
            "_pumpAFact",
            "_statusFact",
            "_linkActiveFact",
            "_packetCountFact",
            "_stepCurrentFact",
            "_stepTotalFact",
            "_loopCurrentFact",
            "_loopTotalFact",
            "_sampleCountFact",
            "_pidErrorFact",
            "_pidModeFact",
            "_baselineSetFact",
            "_referenceVoltageFact",
            "_baselineVoltageFact",
            "_spectrometerValidFact",
            "_jetsonTempFact",
            "_detectorTempFact",
            "_jetsonCpuFact",
            "_jetsonMemoryFact",
            "_detectorHeapFact",
        ):
            self.assertIn(f"&{fact_member}", source)

    def test_windows_crt_assert_hook_prints_stack_trace(self):
        platform_source = (REPO_ROOT / "src" / "Utilities" / "Platform.cc").read_text(encoding="utf-8")
        cmake = (REPO_ROOT / "src" / "CMakeLists.txt").read_text(encoding="utf-8")

        self.assertIn("DumpWindowsStackTrace", platform_source)
        self.assertIn("CaptureStackBackTrace", platform_source)
        self.assertIn("SymFromAddr", platform_source)
        self.assertIn("SymGetLineFromAddr64", platform_source)
        self.assertIn("QGC: CRT assert stack", platform_source)
        self.assertIn("qgc-crt-assert-stack.log", platform_source)
        self.assertIn("CreateFileA", platform_source)
        self.assertLess(
            platform_source.index("_CrtSetReportHook2"),
            platform_source.index("if (quietWindowsAsserts)"),
        )
        self.assertIn("Dbghelp", cmake)

    def test_qgc_declares_diagnostics_manual_tool_page_and_web_api_client(self):
        dropdown = (REPO_ROOT / "custom" / "res" / "USVSelectViewDropdown.qml").read_text(encoding="utf-8")
        page = REPO_ROOT / "custom" / "res" / "USVDiagnosticsManualView.qml"
        cmake = (REPO_ROOT / "custom" / "CMakeLists.txt").read_text(encoding="utf-8")
        page_text = page.read_text(encoding="utf-8") if page.exists() else ""

        self.assertIn("USVDiagnosticsManualView.qml", dropdown)
        self.assertIn("USVDiagnosticsManualView.qml", cmake)
        self.assertIn("http://10.42.0.1:5000", page_text)
        self.assertIn("/api/diagnostics/link", page_text)
        self.assertIn("/api/manual/pump-step", page_text)
        self.assertIn("/api/manual/mode", page_text)
        self.assertIn("LocalStorage", page_text)
        self.assertIn("XMLHttpRequest", page_text)

    def test_payload_panel_has_pending_command_feedback_and_timeout(self):
        payload_panel = (REPO_ROOT / "custom" / "res" / "USVPayloadPanel.qml").read_text(encoding="utf-8")

        self.assertIn("_pendingCommand", payload_panel)
        self.assertIn("_commandTimeoutMs", payload_panel)
        self.assertIn("commandTimeoutTimer", payload_panel)
        self.assertIn("发送中", payload_panel)
        self.assertIn("_clearPendingCommand", payload_panel)
        self.assertIn("enabled: modelData.en && !_hasPendingCommand", payload_panel)
        self.assertIn("_clearPendingCommand(command)", payload_panel)

    def test_payload_panel_allows_sampling_restart_after_completion_or_hold(self):
        payload_panel = (REPO_ROOT / "custom" / "res" / "USVPayloadPanel.qml").read_text(encoding="utf-8")

        self.assertIn("property bool _canStartPointSample", payload_panel)
        self.assertIn("payloadStatus === _stSamplingDone", payload_panel)
        self.assertIn("payloadStatus === _stHoldNoMission", payload_panel)
        self.assertIn("en: vehicle && _linkOk && spectrometerValid && baselineSet && _canStartPointSample", payload_panel)
        self.assertNotIn("spectrometerValid && baselineSet && payloadStatus === _stIdle", payload_panel)

    def test_sampling_data_view_renders_loop_progress(self):
        data_view = (REPO_ROOT / "custom" / "res" / "USVSamplingDataView.qml").read_text(encoding="utf-8")

        self.assertIn('getFact("usvPayload.loopCurrent")', data_view)
        self.assertIn('getFact("usvPayload.loopTotal")', data_view)
        self.assertIn("function _loopProgressText()", data_view)
        # Infinite loops show x/∞; idle shows -- instead of a fake 0/0.
        self.assertIn('"∞"', data_view)
        self.assertIn('qsTr("循环")', data_view)

    def test_rover_mission_speed_section_supports_groundspeed_and_default_1mps(self):
        speed_section = (REPO_ROOT / "src" / "MissionManager" / "SpeedSection.cc").read_text(encoding="utf-8")
        plugin = (REPO_ROOT / "custom" / "src" / "USVPlugin.cc").read_text(encoding="utf-8")
        metadata = json.loads((REPO_ROOT / "src" / "MissionManager" / "SpeedSection.FactMetaData.json").read_text(encoding="utf-8"))
        flight_speed = next(entry for entry in metadata["QGC.MetaData.Facts"] if entry["name"] == "FlightSpeed")

        # Rover/Boat missions allow the speed section like multiRotor/fixedWing.
        self.assertIn("_masterController->controllerVehicle()->rover()", speed_section)
        # Rover emits DO_CHANGE_SPEED with param1=1 (groundspeed).
        self.assertIn("groundSpeed ? 1 : 0", speed_section)
        self.assertIn("rover()", speed_section.split("groundSpeed")[1].split(";\n")[0])
        # Scan accepts the same groundspeed marker on Rover.
        self.assertIn("rover() && missionItem.param1() != 1", speed_section)
        # Plan default cruise speed matches the field-verified 1 m/s, not 5 m/s.
        self.assertIn("metaData.setRawDefaultValue(1.0);", plugin)
        self.assertNotIn("metaData.setRawDefaultValue(5.0);", plugin)
        # The metadata explains the WP_SPEED relationship; no auto PARAM_SET.
        self.assertIn("WP_SPEED", flight_speed["longDesc"])
        self.assertIn("DO_CHANGE_SPEED", flight_speed["longDesc"])

    def test_rover_plan_metadata_keeps_manual_actions_out(self):
        metadata = json.loads((REPO_ROOT / "src" / "MissionManager" / "MavCmdInfoRover.json").read_text(encoding="utf-8"))
        actions = json.loads((REPO_ROOT / "custom" / "res" / "actions" / "usv_actions.json").read_text(encoding="utf-8"))
        payload_panel = (REPO_ROOT / "custom" / "res" / "USVPayloadPanel.qml").read_text(encoding="utf-8")
        commands = {entry["id"]: entry for entry in metadata["mavCmdInfo"]}
        action_cmds = {entry["mavCmd"] for entry in actions["actions"]}

        self.assertIn(42702, commands)
        for manual_cmd in range(31010, 31020):
            self.assertNotIn(manual_cmd, commands)
            self.assertIn(manual_cmd, action_cmds)
        self.assertNotIn(42702, action_cmds)
        self.assertNotIn("42702", payload_panel)
        sample = commands[42702]
        self.assertEqual(sample["rawName"], "MAV_CMD_NAV_SCRIPT_TIME")
        self.assertEqual(sample["friendlyName"], "定点采样任务项")
        self.assertEqual(sample["category"], "USV")
        self.assertFalse(sample["specifiesCoordinate"])
        self.assertTrue(sample["friendlyEdit"])
        self.assertEqual(sample["param1"]["default"], 1)
        self.assertEqual(sample["param1"]["min"], 1)
        self.assertEqual(sample["param1"]["max"], 1)
        self.assertEqual(sample["param2"]["default"], 255)
        self.assertEqual(sample["param2"]["max"], 255)
        self.assertEqual(sample["param3"]["default"], 1800)
        self.assertEqual(sample["param3"]["max"], 2048)
        self.assertIn("旧固件", sample["param3"]["label"])
        self.assertIn("AUTO 内驻留", sample["description"])

    def test_rover_pause_uses_loiter_and_mission_start_checks_sampling_payload(self):
        plugin = (REPO_ROOT / "custom/src/FirmwarePlugin/USVFirmwarePlugin.cc").read_text(encoding="utf-8")
        cockpit = (REPO_ROOT / "custom/res/USVCockpitController.qml").read_text(encoding="utf-8")
        self.assertIn("return _loiterFlightMode;", plugin)
        self.assertIn("MAV_CMD_NAV_SCRIPT_TIME && item->param1() == 1.0", plugin)
        for field in ("adsState", "spectrometerValid", "baselineSet", "status"):
            self.assertIn(f'fresh.contains(QStringLiteral("{field}"))', plugin)
        pause = cockpit.split("function pauseNavigation()", 1)[1].split("function startMission()", 1)[0]
        self.assertIn("!operations.gpsReady", pause)
        self.assertIn("vehicle.pauseVehicle()", pause)
        self.assertIn("targetVehicle.emergencyStop()", cockpit)

    def test_operations_sampling_gates_and_stop_availability(self):
        action_bar = (REPO_ROOT / "custom" / "res" / "USVActionBar.qml").read_text(encoding="utf-8")
        self.assertIn("vehicle.emergencyStop()", action_bar)
        self.assertIn("vehicle.sendCommand(_payloadCompId, 31011, true)", action_bar)
        self.assertNotIn("31010", action_bar)
        self._run_qml_functions("USVPayloadCommandController.qml", ["physicalCommand", "stopCommand", "movesOutputs", "taskUnfinished", "unresolvedMotion", "transportPending", "allowed"], '''
            const assert = require('node:assert/strict');
            var USVLayout = {StatusSampling: 1, StatusPaused: 11, StatusSurveying: 14};
            var operations = {connected: true, hasPayload: true, payloadOnline: true,
                              payloadFault: false, payloadWorking: false, validSignal: true,
                              payloadStatus: 0};
            var pendingCommand = 0, ready = true, canStartPointSample = true;
            var safetyLocked = false;
            var protocolReady = true, stopsPending = false, request = null, activeTask = null, _payloadCompId = 191;
            operations.vehicle = {usvSafetyLocked: false, pendingMavCommands: [], isMavCommandPending: () => false};
            assert.equal(allowed(31010), true);
            safetyLocked = true;
            assert.equal(allowed(31010), false);
            for (const stop of [31011, 31016, 31019]) assert.equal(allowed(stop), true);
            safetyLocked = false;
            ready = false;
            assert.equal(allowed(31010), false);
            assert.equal(allowed(31015), false);
            ready = true; canStartPointSample = false;
            assert.equal(allowed(31010), false);
            canStartPointSample = true; pendingCommand = 31018;
            assert.equal(allowed(31010), false);
            for (const stop of [31011, 31016, 31019]) assert.equal(allowed(stop), true);
            pendingCommand = 0; operations.payloadOnline = false;
            assert.equal(allowed(31010), false);
            assert.equal(allowed(31011), true);
            operations.connected = false;
            for (const command of [31010,31011,31014,31015,31016,31018,31019])
                assert.equal(allowed(command), false);
            ''')

    def test_all_local_payload_fields_and_resources(self):
        source = (REPO_ROOT / "custom/src/USVPayloadFactGroup.cc").read_text(encoding="utf-8")
        metadata = json.loads((REPO_ROOT / "custom/res/USVPayloadFactGroup.json").read_text(encoding="utf-8"))
        names = [fact["name"] for fact in metadata["QGC.MetaData.Facts"]]
        self.assertEqual(len(names), len(set(names)))
        for mav_name, (_, fact_name) in PAYLOAD_NAMED_VALUE_FIELDS.items():
            self.assertIn(mav_name, source)
            self.assertIn(fact_name, names)
        for entry in ET.parse(REPO_ROOT / "custom/custom.qrc").iter("file"):
            self.assertTrue((REPO_ROOT / "custom" / entry.text).is_file(), entry.text)
        for path in (REPO_ROOT / "custom").rglob("*.json"):
            json.loads(path.read_text(encoding="utf-8"))

    def test_companion_command_targets(self):
        actions = json.loads((REPO_ROOT / "custom/res/actions/usv_actions.json").read_text(encoding="utf-8"))
        for action in actions["actions"]:
            self.assertEqual(action["compId"], 191)
        for name in ("USVPayloadPanel.qml", "USVActionBar.qml"):
            self.assertIn("_payloadCompId: 191", (REPO_ROOT / "custom/res" / name).read_text(encoding="utf-8"))
        cockpit = (REPO_ROOT / "custom/res/USVCockpitController.qml").read_text(encoding="utf-8")
        self.assertIn("targetVehicle.sendCommand(191, 31011, true)", cockpit)
        self.assertIn("targetComponent === 191", cockpit)

    def test_android_custom_build_contract(self):
        workflow = (REPO_ROOT / ".github/workflows/android.yml").read_text(encoding="utf-8")
        for required in ("'custom/**'", "unittest discover", "-DQT_ANDROID_SIGN_APK=ON",
                         "keytool -genkeypair", "apksigner", "actions/upload-artifact@", "if: always()"):
            self.assertIn(required, workflow)
        self.assertNotIn("uses: ./.github/actions/custom-build", workflow)
        cmake = (REPO_ROOT / "custom/CMakeLists.txt").read_text(encoding="utf-8")
        self.assertIn("target_link_libraries(USVModule PRIVATE Qt6::Core Qt6::Qml Qt6::Quick)", cmake)
        self.assertIn("USVModule", cmake)
        self.assertIn("res/USVPayloadPanel.qml", cmake)
        self.assertIn('DIRECTORY "${CMAKE_SOURCE_DIR}"', cmake)
        self.assertIn("qgcApplicationId=org.wqusv.qgroundcontrol", cmake)
        detail = (REPO_ROOT / "custom/res/USVPayloadDetailPanel.qml").read_text(encoding="utf-8")
        self.assertIn("USVPayloadPanel {", detail)
        manifest = ET.parse(REPO_ROOT / "android/AndroidManifest.xml")
        activity = manifest.find("application/activity")
        self.assertEqual(activity.attrib["{http://schemas.android.com/apk/res/android}screenOrientation"], "sensorLandscape")

    def test_tablet_layout_and_lifecycle_guards(self):
        sampling = (REPO_ROOT / "custom/res/USVSamplingDataView.qml").read_text(encoding="utf-8")
        for token in ("compactSamplingLayout", "pageTabs.showStatus", "contentHeight: statusColumn.implicitHeight",
                      "Qt.application.state === Qt.ApplicationActive", "root._foreground"):
            self.assertIn(token, sampling)
        self.assertNotIn("Layout.preferredHeight: parent.height *", sampling)
        action = (REPO_ROOT / "custom/res/USVActionBar.qml").read_text(encoding="utf-8")
        self.assertIn("Flow {", action)
        self.assertIn("availableWidth", action)
        theme = (REPO_ROOT / "custom" / "res" / "USVOperationsTheme.qml").read_text(encoding="utf-8")
        self.assertIn("ScreenTools.minTouchPixels", theme)
        diagnostics = (REPO_ROOT / "custom/res/USVDiagnosticsManualView.qml").read_text(encoding="utf-8")
        for token in ("function prepareForUnload()", "_abortRequests()", "requestTimeout", "_requests.length > 0"):
            self.assertIn(token, diagnostics)
        panel = (REPO_ROOT / "custom/res/USVPayloadPanel.qml").read_text(encoding="utf-8")
        self.assertIn("onVehicleChanged:", panel)
        self.assertIn("Date.now() - root._pendingSince", panel)

    def test_spectrometer_transport_ack_timeout(self):
        source = (REPO_ROOT / "src/Vehicle/Vehicle.cc").read_text(encoding="utf-8")
        self.assertIn("if (_isUsvPayloadCommand(targetCompId, command))", source)
        self.assertIn("command == 31018 ? 40000", source)
        self.assertIn("command == 31011 || command == 31016 || command == 31019", source)
        self.assertIn("? 15000 : 5000", source)
        self.assertIn("isHighLatency() ? _mavCommandAckTimeoutMSecsHighLatency : _mavCommandAckTimeoutMSecs", source)
        self.assertIn("_sendMavCommandShouldRetry(command) ? _mavCommandMaxRetryCount : 1", source)

    def test_retry_restarts_deadline_and_payload_wait_is_transport_owned(self):
        source = (REPO_ROOT / "src/Vehicle/Vehicle.cc").read_text(encoding="utf-8")
        sender = source.split("void Vehicle::_sendMavCommandFromList(int index)", 1)[1].split("void Vehicle::_sendMavCommandResponseTimeoutCheck", 1)[0]
        self.assertIn("_mavCommandList[index].elapsedTimer.restart();", sender)
        self.assertIn("entry.maxTries = (correlated || stopping) ? _mavCommandMaxRetryCount : 1;", source)
        self.assertIn("entry.ackTimeoutMSecs = correlated ? 1000", source)
        for name in ("USVPayloadCommandController.qml", "USVPayloadPanel.qml"):
            qml = (REPO_ROOT / "custom/res" / name).read_text(encoding="utf-8")
            self.assertTrue("transportPending(" in qml or "isMavCommandPending(" in qml)

    def test_controller_deadline_waits_for_native_transport_release(self):
        self._run_qml_functions(
            'USVPayloadCommandController.qml',
            ['transportPending', 'executingFeedback', 'physicalCommand', 'stopCommand', 'sameRequest', 'resultKnown', 'saveRequest', 'now', 'expire',
             'settleReceipt', 'acceptedFeedback', 'commandName'], '''
            const assert = require('node:assert/strict');
            var pendingCommand = 31019, commandWarning = false, commandFeedback = '', activeTask = null;
            var clock = 1000;
            var request = {command: 31019, deadline: 16000}, locked = false, lockUnknown = () => locked = true;
            var _payloadCompId = 191, waiting = true, restarted = 0;
            var operations = {payload: {monotonicMs: () => clock, fieldSequence: () => 0},
                              vehicle: {pendingMavCommands: ['191:31019'], isMavCommandPending: (comp, cmd) => {
                assert.equal(comp, 191); assert.equal(cmd, 31019); return waiting;
            }}};
            var timeout = {restart: () => restarted++, stop: () => {}};
            var commandName = () => 'stop', qsTr = text => text;
            // Before the deadline nothing changes.
            expire();
            assert.equal(pendingCommand, 31019); assert.equal(commandWarning, false);
            clock = 16001;
            expire();
            assert.equal(pendingCommand, 31019);
            operations.vehicle.pendingMavCommands = [];
            expire();
            // The send window ends, the vessel is untouched: an unanswered
            // receipt is not evidence of a fault.
            assert.equal(pendingCommand, 0); assert.equal(commandWarning, true);
            assert.equal(restarted, 0); assert.equal(locked, false);
            assert.equal(request.unacknowledged, true);
            assert.equal(request.unknown, undefined);
            ''')

    def test_accepted_stop_is_a_result_not_an_unknown_command(self):
        self._run_qml_functions(
            'USVPayloadCommandController.qml',
            ['transportPending', 'executingFeedback', 'physicalCommand', 'stopCommand', 'sameRequest', 'resultKnown', 'saveRequest', 'now', 'expire',
             'settleReceipt', 'acceptedFeedback', 'commandName'], '''
            const assert = require('node:assert/strict');
            var clock = 1000;
            var pendingCommand = 31019, commandWarning = true, commandFeedback = '', activeTask = null;
            var request = {command: 31019, accepted: true, deadline: 16000}, locked = false;
            var lockUnknown = () => locked = true;
            var _payloadCompId = 191;
            var operations = {payload: {monotonicMs: () => clock, fieldSequence: () => 0},
                              vehicle: {pendingMavCommands: [], isMavCommandPending: () => false}};
            var timeout = {restart: () => {}, stop: () => {}};
            var commandName = () => 'stop', qsTr = text => text;
            clock = 16001;
            expire();
            assert.equal(locked, false, 'a correlated stop result must not lock the vessel');
            assert.equal(request.unknown, undefined);
            assert.equal(commandWarning, false);
            assert.equal(commandFeedback, '已完成');
            ''')

    def test_stop_deadlines_and_completed_hold_state_execute_controller_functions(self):
        self._run_qml_functions('USVPayloadCommandController.qml', ['stopCommand', 'commandTimeoutFor', 'telemetryMatches'], '''
            const assert = require('node:assert/strict');
            var USVLayout = {StatusIdle: 0, StatusSamplingDone: 9, StatusAborted: 12, StatusHoldNoMission: 13};
            var operations = {payloadOnline: true, payloadStatus: 13};
            var request = {baseline: {status: 0}};
            operations.fresh = () => true;
            operations.payload = {fieldSequence: () => 1};
            assert.equal(commandTimeoutFor(31018), 40000);
            assert.equal(commandTimeoutFor(31010), 5000);
            for (const command of [31011, 31016, 31019])
                assert.equal(commandTimeoutFor(command), 15000);
            assert.equal(telemetryMatches(31011), true);
            operations.payloadStatus = 1;
            assert.equal(telemetryMatches(31011), false);
            ''')

    def test_realtime_strip_keeps_values_inline_without_freshness_tile(self):
        source = (REPO_ROOT / "custom/res/USVRealtimeDataStrip.qml").read_text(encoding="utf-8")
        self.assertEqual(source.count("USVCockpitMetric {"), 5)
        self.assertNotIn("telemetryText", source)
        self.assertNotIn(r"\n", source)
        for field in ("pumpX", "pumpY", "pumpZ", "pumpA", "jetsonTemp", "detectorTemp"):
            self.assertIn(f'root.operations.payloadMetric("{field}",', source)
        self.assertIn("contentWidth: Math.max(width, content.implicitWidth)", source)
        self.assertIn("Flickable.HorizontalFlick", source)

    def test_android_keeps_native_logcat_sink(self):
        source = (REPO_ROOT / "src/Utilities/Platform.cc").read_text(encoding="utf-8")
        self.assertIn('#if defined(Q_OS_UNIX) && !defined(Q_OS_ANDROID)\n', source)

    def test_survey_mission_complete_reasons_finish_and_converge_31015(self):
        self._run_qml_functions(
            'USVPayloadCommandController.qml',
            ['physicalCommand', 'taskUnfinished', 'convergenceEvidence'], '''
            const assert = require('node:assert/strict');
            const singleAttemptDone = {
                command: 31015,
                retired: false,
                physicalStopVerified: false,
                surveyStopped: false,
                stoppedByRequest: false,
                baseline: {status: 1},
                terminal: {outcome: 'succeeded', reason: 'completed', cleanup_failed: false}
            };
            assert.equal(taskUnfinished(singleAttemptDone), true);
            assert.equal(convergenceEvidence(singleAttemptDone, 2), false);

            for (const reason of ['mission_complete', 'survey_completed']) {
                const completedSurvey = {
                    command: 31015,
                    retired: false,
                    physicalStopVerified: false,
                    surveyStopped: false,
                    stoppedByRequest: false,
                    baseline: {status: 1},
                    terminal: {outcome: 'succeeded', reason, cleanup_failed: false}
                };
                assert.equal(taskUnfinished(completedSurvey), false);
                assert.equal(convergenceEvidence(completedSurvey, 2), true);

                const unconfirmedCleanupSurvey = Object.assign({}, completedSurvey, {
                    terminal: {outcome: 'succeeded', reason, cleanup_failed: true}
                });
                assert.equal(taskUnfinished(unconfirmedCleanupSurvey), true);
                assert.equal(convergenceEvidence(unconfirmedCleanupSurvey, 2), false);
            }
            ''')

    def test_observe_event_blocks_next_survey_attempt_after_completion_or_cleanup_failure(self):
        self._run_qml_functions(
            'USVPayloadCommandController.qml',
            ['physicalCommand', 'stopCommand', 'sameRequest', 'observeEvent'], '''
            const assert = require('node:assert/strict');
            const vehicle = {id: 1};
            var operations = {vehicle, payload: {fieldSequence: () => 5}};
            var request = null;
            var activeTask = null;
            var history = [];
            var pendingCommand = 0;
            var commandWarning = false;
            var commandFeedback = '';
            const timeout = {stop() {}};
            const qsTr = s => ({arg: () => s});
            const executingFeedback = () => 'exec';
            const terminalFeedback = () => 'term';
            const observeTelemetry = () => {};
            const lockUnknown = () => {};
            const applyTaskStop = () => {};
            const settleReceipt = () => {};
            const archive = () => {};

            function makeTask(terminal) {
                return {
                    vehicle, command: 31015, session: 10, request: 20,
                    sender_system: 1, sender_component: 191, seq: 3, attemptId: 'att-1',
                    retired: false, physicalStopVerified: false, stages: [terminal], terminal
                };
            }

            // 1. After mission_complete or survey_completed, late next-attempt events are ignored.
            for (const reason of ['mission_complete', 'survey_completed']) {
                const terminal = {
                    session: 10, request: 20, command: 31015, sender_system: 1, sender_component: 191,
                    seq: 3, phase: 'terminal', outcome: 'succeeded', reason, attempt_id: 'att-1', cleanup_failed: false
                };
                activeTask = makeTask(terminal);
                history = [activeTask];
                observeEvent({
                    session: 10, request: 20, command: 31015, sender_system: 1, sender_component: 191,
                    seq: 4, phase: 'progress', outcome: '', attempt_id: 'att-2'
                });
                assert.equal(activeTask.seq, 3);
                assert.equal(activeTask.attemptId, 'att-1');
                assert.equal(activeTask.terminal.reason, reason);
            }

            // 2. If cleanup_failed is true, a late next-attempt event must not clear terminal/cleanup_failed.
            const failedCleanupTerminal = {
                session: 10, request: 20, command: 31015, sender_system: 1, sender_component: 191,
                seq: 3, phase: 'terminal', outcome: 'succeeded', reason: 'completed', attempt_id: 'att-1', cleanup_failed: true
            };
            activeTask = makeTask(failedCleanupTerminal);
            history = [activeTask];
            observeEvent({
                session: 10, request: 20, command: 31015, sender_system: 1, sender_component: 191,
                seq: 4, phase: 'progress', outcome: '', attempt_id: 'att-2'
            });
            assert.equal(activeTask.seq, 3);
            assert.equal(activeTask.terminal.cleanup_failed, true);

            // 3. Normal single-attempt completion still advances to the next survey attempt.
            const normalAttemptTerminal = {
                session: 10, request: 20, command: 31015, sender_system: 1, sender_component: 191,
                seq: 3, phase: 'terminal', outcome: 'succeeded', reason: 'completed', attempt_id: 'att-1', cleanup_failed: false
            };
            activeTask = makeTask(normalAttemptTerminal);
            history = [activeTask];
            observeEvent({
                session: 10, request: 20, command: 31015, sender_system: 1, sender_component: 191,
                seq: 4, phase: 'progress', outcome: '', attempt_id: 'att-2'
            });
            assert.equal(activeTask.seq, 4);
            assert.equal(activeTask.attemptId, 'att-2');
            assert.equal(activeTask.terminal, null);
            ''')


if __name__ == "__main__":
    unittest.main()
