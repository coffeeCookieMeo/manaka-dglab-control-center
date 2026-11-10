import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: page
    objectName: "eventPage"
    required property var theme
    readonly property var t: theme
    property var draft: ({})
    property string savedSnapshot: ""
    property string feedback: ""
    readonly property var state: backend.eventState
    readonly property var waves: backend.assignableWaveforms
    readonly property bool ready: draft.can_stop !== undefined
    readonly property bool dirty: ready && JSON.stringify(draft) !== savedSnapshot
    readonly property bool punishing: state.punishing === true
    readonly property bool atHome: state.atHome === true
    readonly property real remain: state.remaining !== undefined ? state.remaining : 0
    readonly property real rate: state.rpRate !== null && state.rpRate !== undefined ? state.rpRate : -1
    readonly property real stall: state.rpStall !== undefined ? state.rpStall : 0
    readonly property real stallTarget: draft.rp_seconds !== undefined ? draft.rp_seconds : 0
    readonly property real toTrigger: Math.max(0, stallTarget - stall)
    // Only 不刷RP就会死 owns a countdown; 失败惩罚 has none, per the rule set.
    readonly property bool rpPunishing: punishing && state.reason === "can-stop"
    readonly property bool urgent: rpPunishing
                                    ? (remain > 0 && remain <= 10)
                                    : (!punishing && !atHome && stall > 0 && toTrigger <= 10)
    readonly property int failures: state.failures !== undefined ? state.failures : 0
    readonly property real outsideEarned: state.outsideEarned !== undefined ? state.outsideEarned : 0
    readonly property real lastTripEarned: state.lastTripEarned !== undefined ? state.lastTripEarned : 0
    readonly property real targetRp: state.targetRp !== undefined ? state.targetRp : (draft.target_rp !== undefined ? draft.target_rp : 100)
    // The home-return quota is configurable from 100 to 5000 RP.
    readonly property int targetSetting: Math.min(5000, Math.max(100,
        Math.round((draft.target_rp !== undefined ? draft.target_rp : 100) / 10) * 10))
    readonly property bool outside: state.outside === true
    readonly property int cols: content.width < 980 ? 1 : 2
    readonly property real colWidth: cols === 1 ? content.width : (content.width - 15) / 2

    function tr(zh, en) { return backend.language === "en" ? en : zh }
    function reload() {
        draft = JSON.parse(JSON.stringify(backend.eventSettings))
        savedSnapshot = JSON.stringify(draft)
    }
    function change(key, value) {
        let copy = JSON.parse(JSON.stringify(draft))
        copy[key] = value
        draft = copy
    }
    function waveIndex() {
        for (let i = 0; i < waves.length; i++) if (waves[i].key === draft.wave) return i
        return -1
    }
    function save() {
        if (!ready) return
        backend.saveEventSettings(draft)
        reload()
        feedback = tr("已保存", "Saved") + " · " + Qt.formatTime(new Date(), "HH:mm:ss")
        feedbackTimer.restart()
    }
    Timer { id: feedbackTimer; interval: 2500; onTriggered: page.feedback = "" }
    Component.onCompleted: reload()
    Connections { target: backend; function onEventSettingsChanged() { if (!page.dirty) page.reload() } }

    component Card: Rectangle {
        default property alias cardData: inner.data
        Layout.fillWidth: true
        Layout.preferredWidth: page.colWidth
        Layout.maximumWidth: page.colWidth
        Layout.minimumWidth: 0
        radius: 18
        color: page.t.panel
        border.color: page.t.border
        implicitHeight: inner.implicitHeight + 44
        ColumnLayout {
            id: inner
            anchors.fill: parent
            anchors.margins: 22
            spacing: 12
        }
    }

    component Label: Text {
        color: page.t.fg
        font.family: "Microsoft YaHei UI"
        font.pixelSize: 12
    }

    component Hint: Text {
        color: page.t.muted
        font.family: "Microsoft YaHei UI"
        font.pixelSize: 10
        wrapMode: Text.WordWrap
        Layout.fillWidth: true
    }

    ScrollView {
        id: eventScroll
        anchors.fill: parent
        clip: true
        contentWidth: availableWidth
        contentHeight: content.implicitHeight
        ScrollBar.vertical: ScrollBar {
            // Always on keeps availableWidth constant; otherwise the wrapped
            // text height feeds back into the scrollbar and loops the layout.
            policy: ScrollBar.AlwaysOn
            contentItem: Rectangle { implicitWidth: 5; radius: 3; color: page.t.muted }
            background: Rectangle { color: "transparent" }
        }

        ColumnLayout {
            id: content
            width: parent.width
            spacing: 14

            RowLayout {
                Layout.fillWidth: true
                Layout.preferredWidth: content.width
                Text {
                    text: page.tr("惩罚规则", "Punishment rules")
                    color: page.t.fg; font.family: "Microsoft YaHei UI"; font.pixelSize: 16; font.weight: Font.DemiBold
                }
                Item { Layout.fillWidth: true }
                Text {
                    text: page.tr("当前场景 ", "Stage ") + backend.stage
                    color: page.t.muted; font.family: "Microsoft YaHei UI"; font.pixelSize: 10
                    visible: backend.stage !== "—"
                }
                Rectangle {
                    radius: 12; implicitHeight: 28; implicitWidth: banner.implicitWidth + 22
                    color: page.punishing ? Qt.rgba(page.t.red.r, page.t.red.g, page.t.red.b, 0.18) : Qt.rgba(page.t.green.r, page.t.green.g, page.t.green.b, 0.14)
                    border.color: page.punishing ? Qt.rgba(page.t.red.r, page.t.red.g, page.t.red.b, 0.5) : Qt.rgba(page.t.green.r, page.t.green.g, page.t.green.b, 0.35)
                    Text {
                        id: banner; anchors.centerIn: parent
                        color: page.punishing ? page.t.red : page.t.green
                        font.family: "Microsoft YaHei UI"; font.pixelSize: 11; font.weight: Font.DemiBold
                        text: page.rpPunishing
                              ? page.tr("惩罚中 ", "Punishing ") + Math.ceil(page.remain) + "s"
                              : (page.punishing ? page.tr("惩罚中", "Punishing")
                                                : (page.atHome ? page.tr("在自宅 · 规则暂停", "At home · paused") : page.tr("待机中", "Idle")))
                    }
                }
            }

            GridLayout {
                Layout.fillWidth: true
                Layout.preferredWidth: content.width
                columns: page.cols
                columnSpacing: 15
                rowSpacing: 14

                // ---------------------------------------------------- 左：不刷RP就会死
                Card {
                    Label { text: page.tr("不刷 RP 就会死模式", "RP or Die mode"); font.pixelSize: 15; font.weight: Font.DemiBold; color: page.t.accent }
                    RowLayout {
                        Layout.fillWidth: true
                        Hint { Layout.fillWidth: true; text: page.tr("RP 获取速度长期低于阈值时触发惩罚。", "Fires when the RP gain rate stays below the threshold.") }
                        Switch { checked: page.draft.can_stop === true; onToggled: page.change("can_stop", checked) }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Label { text: page.tr("速度阈值", "Rate threshold") }
                        Item { Layout.fillWidth: true }
                        Text { text: Number(page.draft.rp_rate !== undefined ? page.draft.rp_rate : 0).toFixed(2) + " RP/s"; color: page.t.amber; font.family: "Segoe UI"; font.pixelSize: 13; font.weight: Font.DemiBold }
                    }
                    Slider {
                        Layout.fillWidth: true; from: 0; to: 10; stepSize: 0.1
                        value: page.draft.rp_rate !== undefined ? page.draft.rp_rate : 0
                        enabled: page.draft.can_stop === true
                        onMoved: page.change("rp_rate", Math.round(value * 10) / 10)
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Label { text: page.tr("累计低速时长", "Stall duration") }
                        Item { Layout.fillWidth: true }
                        Text { text: (page.draft.rp_seconds !== undefined ? page.draft.rp_seconds : 0) + " s"; color: page.t.amber; font.family: "Segoe UI"; font.pixelSize: 13; font.weight: Font.DemiBold }
                    }
                    Slider {
                        Layout.fillWidth: true; from: 1; to: 120; stepSize: 1
                        value: page.draft.rp_seconds !== undefined ? page.draft.rp_seconds : 1
                        enabled: page.draft.can_stop === true
                        onMoved: page.change("rp_seconds", Math.round(value))
                    }
                    Rectangle {
                        Layout.fillWidth: true; implicitHeight: statsA.implicitHeight + 20; radius: 12
                        color: page.t.panel2; border.color: page.t.border
                        GridLayout {
                            id: statsA
                            anchors.fill: parent; anchors.margins: 10
                            columns: width < 380 ? 2 : 3
                            columnSpacing: 12; rowSpacing: 8
                            Column {
                                Layout.fillWidth: true; spacing: 2
                                Text { text: page.tr("当前速率", "Current rate"); color: page.t.muted; font.family: "Microsoft YaHei UI"; font.pixelSize: 9 }
                                Text { text: (page.rate < 0 ? "--" : page.rate.toFixed(2)) + " RP/s"; color: page.t.amber; font.family: "Segoe UI"; font.pixelSize: 17; font.weight: Font.Bold }
                            }
                            Column {
                                Layout.fillWidth: true; spacing: 2
                                Text { text: page.tr("已停滞 / 目标", "Stalled / target"); color: page.t.muted; font.family: "Microsoft YaHei UI"; font.pixelSize: 9 }
                                Text {
                                    text: page.atHome ? page.tr("在自宅 · 不计时", "At home · paused")
                                                      : page.stall.toFixed(1) + " s / " + page.stallTarget + " s"
                                    color: page.atHome ? page.t.muted : page.t.fg
                                    font.family: page.atHome ? "Microsoft YaHei UI" : "Segoe UI"
                                    font.pixelSize: page.atHome ? 13 : 17
                                    font.weight: Font.DemiBold
                                }
                            }
                            Column {
                                Layout.fillWidth: true; spacing: 2
                                visible: !page.atHome
                                Text { text: page.rpPunishing ? page.tr("惩罚剩余", "Punishment left") : page.tr("距触发", "Until trigger"); color: page.urgent ? page.t.red : page.t.muted; font.family: "Microsoft YaHei UI"; font.pixelSize: 9; font.weight: page.urgent ? Font.DemiBold : Font.Normal }
                                Text {
                                    text: page.rpPunishing ? Math.ceil(page.remain) + " s" : page.toTrigger.toFixed(1) + " s"
                                    color: page.urgent ? page.t.red : page.t.accent
                                    font.family: "Segoe UI"; font.weight: Font.Bold
                                    font.pixelSize: page.urgent ? 22 : 17
                                    SequentialAnimation on opacity {
                                        running: page.urgent
                                        loops: Animation.Infinite
                                        NumberAnimation { from: 1.0; to: 0.35; duration: 260; easing.type: Easing.InOutQuad }
                                        NumberAnimation { from: 0.35; to: 1.0; duration: 260; easing.type: Easing.InOutQuad }
                                    }
                                }
                            }
                        }
                    }
                }

                // ---------------------------------------------------- 右：失败惩罚
                Card {
                    Label { text: page.tr("失败惩罚模式", "Failure punishment"); font.pixelSize: 15; font.weight: Font.DemiBold; color: page.t.violet }
                    RowLayout {
                        Layout.fillWidth: true
                        Hint { Layout.fillWidth: true; text: page.tr("游戏失败、NPC 警觉度满，或回家时 RP 没挣够，都记一次失败。", "Game over, a full NPC alert gauge, or a short home-return quota each count one failure.") }
                        Switch { checked: page.draft.failure === true; onToggled: page.change("failure", checked) }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Hint { Layout.fillWidth: true; text: page.tr("回自宅时检查这一趟外出累计的 RP", "Check the RP earned during the trip when walking back home") }
                        Switch {
                            checked: page.draft.home_rp_check === true
                            enabled: page.draft.failure === true
                            onToggled: page.change("home_rp_check", checked)
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Label { text: page.tr("回家目标 RP", "Home-return RP target") }
                        Item { Layout.fillWidth: true }
                        Text { text: page.targetSetting + " RP"; color: page.t.amber; font.family: "Segoe UI"; font.pixelSize: 13; font.weight: Font.DemiBold }
                    }
                    Slider {
                        Layout.fillWidth: true; from: 100; to: 5000; stepSize: 10
                        value: page.targetSetting
                        enabled: page.draft.failure === true && page.draft.home_rp_check === true
                        onMoved: page.change("target_rp", Math.round(value / 10) * 10)
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Label { text: page.tr("失败次数阈值", "Failure threshold") }
                        Item { Layout.fillWidth: true }
                        Text { text: (page.draft.failure_count !== undefined ? page.draft.failure_count : 0) + " 次"; color: page.t.violet; font.family: "Segoe UI"; font.pixelSize: 13; font.weight: Font.DemiBold }
                    }
                    Slider {
                        Layout.fillWidth: true; from: 1; to: 20; stepSize: 1
                        value: page.draft.failure_count !== undefined ? page.draft.failure_count : 1
                        enabled: page.draft.failure === true
                        onMoved: page.change("failure_count", Math.round(value))
                    }
                    Rectangle {
                        Layout.fillWidth: true; implicitHeight: statsB.implicitHeight + 20; radius: 12
                        color: page.t.panel2; border.color: page.t.border
                        GridLayout {
                            id: statsB
                            anchors.fill: parent; anchors.margins: 10
                            columns: width < 380 ? 2 : 3
                            columnSpacing: 12; rowSpacing: 8
                            Column {
                                Layout.fillWidth: true; spacing: 2
                                Text { text: page.tr("当前失败", "Failures now"); color: page.t.muted; font.family: "Microsoft YaHei UI"; font.pixelSize: 9 }
                                Text { text: page.failures + " / " + (page.draft.failure_count !== undefined ? page.draft.failure_count : 0); color: page.t.violet; font.family: "Segoe UI"; font.pixelSize: 17; font.weight: Font.Bold }
                            }
                            Column {
                                Layout.fillWidth: true; spacing: 2
                                Text { text: page.tr("本次外出已获", "Earned this trip"); color: page.t.muted; font.family: "Microsoft YaHei UI"; font.pixelSize: 9 }
                                Text {
                                    text: page.atHome
                                          ? (page.lastTripEarned > 0 ? page.lastTripEarned.toFixed(1) + " / " + Math.round(page.targetRp) + " RP" : page.tr("在自宅", "At home"))
                                          : page.outsideEarned.toFixed(1) + " / " + Math.round(page.targetRp) + " RP"
                                    color: page.atHome ? page.t.muted : page.t.accent
                                    font.family: "Segoe UI"; font.pixelSize: 15; font.weight: Font.DemiBold
                                }
                            }
                            Column {
                                Layout.fillWidth: true; spacing: 2
                                Text { text: page.tr("还差", "Remaining"); color: page.t.muted; font.family: "Microsoft YaHei UI"; font.pixelSize: 9 }
                                Text {
                                    text: Math.max(0, page.targetRp - (page.atHome ? page.lastTripEarned : page.outsideEarned)).toFixed(1) + " RP"
                                    color: page.t.amber; font.family: "Segoe UI"; font.pixelSize: 15; font.weight: Font.DemiBold
                                }
                            }
                        }
                    }
                }

                // ---------------------------------------------------- 惩罚内容（整行）
                Card {
                    Layout.preferredWidth: content.width
                    Layout.maximumWidth: eventScroll.availableWidth
                    Layout.columnSpan: page.cols
                    Label { text: page.tr("惩罚内容", "Punishment"); font.pixelSize: 15; font.weight: Font.DemiBold; color: page.t.cyan }
                    Hint { text: page.tr("触发后强制使用下列波形 / 档位，直到倒计时结束。在自宅不会输出惩罚。", "While the countdown runs the output is forced to this waveform / level; nothing is output at home.") }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: width < 520 ? 1 : 2
                        columnSpacing: 18
                        RowLayout {
                            Layout.fillWidth: true
                            Label { text: page.tr("郊狼波形", "Coyote waveform") }
                            Switch { checked: page.draft.coyote === true; onToggled: page.change("coyote", checked) }
                        }
                        ComboBox {
                            Layout.fillWidth: true
                            model: page.waves.map(w => w.name)
                            currentIndex: page.waveIndex()
                            onActivated: { if (currentIndex >= 0) page.change("wave", page.waves[currentIndex].key) }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Label { text: page.tr("负鼠档位", "Opossum level") }
                            Switch { checked: page.draft.ovc === true; onToggled: page.change("ovc", checked) }
                        }
                        ComboBox {
                            Layout.fillWidth: true
                            enabled: page.draft.ovc === true
                            model: [page.tr("低档", "Low"), page.tr("中档", "Medium"), page.tr("高档", "High")]
                            currentIndex: page.draft.ovc_level === "low" ? 0 : page.draft.ovc_level === "medium" ? 1 : 2
                            onActivated: page.change("ovc_level", ["low", "medium", "high"][currentIndex])
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Label { text: page.tr("惩罚强度", "Punishment strength") }
                        Item { Layout.fillWidth: true }
                        Text { text: (page.draft.strength !== undefined ? page.draft.strength : 0) + " / " + backend.hardCap; color: page.t.amber; font.family: "Segoe UI"; font.pixelSize: 13; font.weight: Font.DemiBold }
                    }
                    Slider {
                        Layout.fillWidth: true; from: 0; to: 200; stepSize: 1
                        value: Math.min(page.draft.strength !== undefined ? page.draft.strength : 0, backend.hardCap)
                        onMoved: page.change("strength", Math.round(value))
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Label { text: page.tr("惩罚时长", "Punishment length") }
                        Item { Layout.fillWidth: true }
                        Text { text: (page.draft.punish_seconds !== undefined ? page.draft.punish_seconds : 0) + " s"; color: page.t.cyan; font.family: "Segoe UI"; font.pixelSize: 13; font.weight: Font.DemiBold }
                    }
                    Slider {
                        Layout.fillWidth: true; from: 1; to: 120; stepSize: 1
                        value: page.draft.punish_seconds !== undefined ? page.draft.punish_seconds : 1
                        onMoved: page.change("punish_seconds", Math.round(value))
                    }
                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: page.t.border }
                    RowLayout {
                        Layout.fillWidth: true
                        Hint { Layout.fillWidth: true; text: page.tr("在游戏 HUD 显示事件状态", "Show event state in the in-game HUD") }
                        Switch { checked: page.draft.hud === true; onToggled: page.change("hud", checked) }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Hint { Layout.fillWidth: true; text: page.dirty ? page.tr("有未保存的修改", "Unsaved changes") : page.feedback }
                        AppButtonLike { text: page.tr("清零计数", "Reset counters"); onClicked: backend.resetEventCounters() }
                        AppButtonLike { text: page.tr("保存", "Save"); primary: true; onClicked: page.save() }
                    }
                }
            }
        }
    }

    component AppButtonLike: Rectangle {
        property string text: ""
        property bool primary: false
        signal clicked()
        implicitWidth: label.implicitWidth + 34
        implicitHeight: 34
        radius: 17
        color: primary ? page.t.accent : page.t.panel2
        border.color: primary ? "transparent" : page.t.border
        Text { id: label; anchors.centerIn: parent; text: parent.text; color: parent.primary ? "#10151A" : page.t.fg; font.family: "Microsoft YaHei UI"; font.pixelSize: 11; font.weight: Font.DemiBold }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: parent.clicked() }
    }
}
