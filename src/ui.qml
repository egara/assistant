import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: window
    visible: true
    width: 650
    height: 800
    title: "Assistant AI"
    color: "#0f141c"

    onClosing: function(close) {
        close.accepted = false;
        window.hide();
    }

    onVisibleChanged: {
        if (visible) {
            inputBox.forceActiveFocus();
        }
    }

    property int activeAiIndex: -1
    property int activeUserIndex: -1
    property bool userScrolledUp: false
    property bool isVoiceActive: false
    property bool isTtsActive: false
    property bool isVisionSupported: true
    property bool isSurveillanceActive: false
    property string activeReasoningEffort: "medium"
    property bool isReasoningSupported: false
    readonly property string monoFont: "JetBrainsMono Nerd Font Mono"
    readonly property int systemFontSize: window.font.pixelSize > 0 ? window.font.pixelSize : (window.font.pointSize > 0 ? Math.round(window.font.pointSize * 1.33) : 14)

    function wrapCodeBlocks(text) {
        if (!text) return "";
        var maxChars = 58;
        return text.replace(/(```[^\n]*\n)([\s\S]*?)((?:```|$))/g, function(match, header, body, footer) {
            var lines = body.split("\n");
            var wrappedLines = [];
            for (var i = 0; i < lines.length; i++) {
                var line = lines[i];
                if (line.length <= maxChars) {
                    wrappedLines.push(line);
                } else {
                    while (line.length > maxChars) {
                        var chunk = line.substring(0, maxChars);
                        var spaceIdx = chunk.lastIndexOf(" ");
                        if (spaceIdx > 35) {
                            wrappedLines.push(line.substring(0, spaceIdx));
                            line = line.substring(spaceIdx + 1);
                        } else {
                            wrappedLines.push(chunk);
                            line = line.substring(maxChars);
                        }
                    }
                    if (line.length > 0) {
                        wrappedLines.push(line);
                    }
                }
            }
            return header + wrappedLines.join("\n") + footer;
        });
    }

    function getReasoningLabel(effort) {
        if (!isReasoningSupported) {
            return "󰟷 N/A";
        }
        switch (effort) {
            case "none":
                return "󰟷 Off";
            case "low":
                return "󰟷 Bajo";
            case "medium":
                return "󰟷 Medio";
            case "high":
                return "󰟷 Alto";
            default:
                return "󰟷 " + effort;
        }
    }

    ListModel {
        id: modelsModel
    }

    ListModel {
        id: attachmentsModel
    }

    Component.onCompleted: {
        inputBox.forceActiveFocus();
    }

    Connections {
        target: backend
        function onActiveModelChanged(modelName) {
            modelLabel.text = modelName;
        }
        function onActiveReasoningChanged(effort) {
            activeReasoningEffort = effort;
        }
        function onReasoningSupportedChanged(supported) {
            isReasoningSupported = supported;
        }
        function onAvailableModelsChanged(modelsList) {
            modelsModel.clear();
            for (var i = 0; i < modelsList.length; i++) {
                modelsModel.append(modelsList[i]);
            }
        }
        function onVoiceStateChanged(active) {
            isVoiceActive = active;
        }
        function onTtsStateChanged(active) {
            isTtsActive = active;
        }
        function onSurveillanceActiveChanged(active) {
            isSurveillanceActive = active;
        }
        function onStatusChanged(text, colorHex) {
            statusLabel.text = text;
            statusLabel.color = colorHex;
        }
        function onMessageAdded(role, msgText) {
            userScrolledUp = false;
            chatModel.append({
                "role": role,
                "msgText": msgText
            });

            if (role === "ai") {
                activeAiIndex = chatModel.count - 1;
                activeUserIndex = -1;
            } else if (role === "user") {
                activeUserIndex = -1;
            }

            chatListView.positionViewAtEnd();
        }
        function onUserTranscriptUpdated(msgText) {
            userScrolledUp = false;
            if (activeUserIndex >= 0 && activeUserIndex < chatModel.count && chatModel.get(activeUserIndex).role === "user") {
                chatModel.setProperty(activeUserIndex, "msgText", msgText);
            } else {
                chatModel.append({
                    "role": "user",
                    "msgText": msgText
                });
                activeUserIndex = chatModel.count - 1;
            }
            chatListView.positionViewAtEnd();
        }
        function onUserTranscriptCancelled() {
            if (activeUserIndex >= 0 && activeUserIndex < chatModel.count && chatModel.get(activeUserIndex).role === "user") {
                chatModel.remove(activeUserIndex);
            }
            activeUserIndex = -1;
        }
        function onMessageAppended(newText) {
            if (activeAiIndex >= 0 && activeAiIndex < chatModel.count) {
                var item = chatModel.get(activeAiIndex);
                chatModel.setProperty(activeAiIndex, "msgText", item.msgText + newText);
                if (!userScrolledUp) {
                    chatListView.positionViewAtEnd();
                }
            }
        }
        function onInputStateChanged(enabled) {
            inputBox.enabled = enabled;
            if (enabled) {
                userScrolledUp = false;
            }
        }
        function onStopButtonStateChanged(visible) {
            stopButton.visible = visible;
        }

        function onRequireApproval(command) {
            userScrolledUp = false;
            chatModel.append({
                "role": "approval",
                "msgText": command
            });
            chatListView.positionViewAtEnd();
        }
        function onClearApproval() {
            if (chatModel.count > 0 && chatModel.get(chatModel.count - 1).role === "approval") {
                chatModel.remove(chatModel.count - 1);
            }
        }
        function onChatCleared() {
            chatModel.clear();
            activeAiIndex = -1;
            activeUserIndex = -1;
            userScrolledUp = false;
        }
        function onVisionSupportedChanged(supported) {
            isVisionSupported = supported;
        }
        function onPendingAttachmentsChanged(filesList) {
            attachmentsModel.clear();
            for (var i = 0; i < filesList.length; i++) {
                var fPath = filesList[i];
                var fName = fPath.split("/").pop();
                attachmentsModel.append({
                    "filePath": fPath,
                    "fileName": fName
                });
            }
        }
    }

    ListModel {
        id: chatModel
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 20
        spacing: 14

        // Top Status Pill
        Rectangle {
            Layout.alignment: Qt.AlignHCenter
            height: 28
            radius: 14
            color: window.isSurveillanceActive ? "#2a151b" : "#181d28"
            border.color: window.isSurveillanceActive ? "#ff5555" : "#283040"
            border.width: 1
            implicitWidth: statusLayout.implicitWidth + 24

            RowLayout {
                id: statusLayout
                anchors.centerIn: parent
                spacing: 8

                Rectangle {
                    width: 7
                    height: 7
                    radius: 4
                    color: statusLabel.color
                    Layout.alignment: Qt.AlignVCenter
                }

                Label {
                    id: statusLabel
                    text: "Idle"
                    color: "#828c99"
                    font.family: window.monoFont
                    font.pixelSize: 12
                    font.bold: true
                    Layout.alignment: Qt.AlignVCenter
                }

                // Surveillance blinking indicator dot
                Rectangle {
                    id: surveillanceDot
                    visible: window.isSurveillanceActive
                    width: 8
                    height: 8
                    radius: 4
                    color: "#ff5555"
                    Layout.alignment: Qt.AlignVCenter

                    SequentialAnimation on opacity {
                        running: window.isSurveillanceActive
                        loops: Animation.Infinite
                        PropertyAnimation { to: 0.2; duration: 600 }
                        PropertyAnimation { to: 1.0; duration: 600 }
                    }
                }

                Label {
                    visible: window.isSurveillanceActive
                    text: "REC"
                    color: "#ff5555"
                    font.family: window.monoFont
                    font.pixelSize: 10
                    font.bold: true
                    Layout.alignment: Qt.AlignVCenter
                }
            }
        }

        // Chat View
        ListView {
            id: chatListView
            Layout.fillWidth: true
            Layout.fillHeight: true
            model: chatModel
            spacing: 12
            clip: true
            footer: Item {
                width: chatListView.width
                height: 12
            }

            onMovementStarted: {
                userScrolledUp = true;
            }

            onMovementEnded: {
                if (atYEnd) {
                    userScrolledUp = false;
                }
            }

            onContentHeightChanged: {
                if (!userScrolledUp) {
                    chatListView.positionViewAtEnd();
                }
            }

            ScrollBar.vertical: ScrollBar {
                policy: ScrollBar.AsNeeded
                contentItem: Rectangle {
                    color: "#2d3648"
                    radius: 4
                }
            }

            delegate: Item {
                id: delegateRoot
                width: chatListView.width
                height: bubble.height + 6

                Text {
                    id: textMetric
                    text: role === "approval" ? "󰀦 **Action Required**\n\nThe AI wants to execute an unverified command:\n\n`" + msgText + "`" : window.wrapCodeBlocks(msgText)
                    textFormat: Text.MarkdownText
                    font.family: window.monoFont
                    font.pixelSize: window.systemFontSize
                    wrapMode: Text.Wrap
                    width: contentCol.maxWidth
                    visible: false
                }

                Rectangle {
                    id: bubble
                    y: 3

                    anchors.right: role === "user" ? parent.right : undefined
                    anchors.rightMargin: role === "user" ? 6 : 0
                    anchors.left: (role === "ai" || role === "approval") ? parent.left : undefined
                    anchors.leftMargin: (role === "ai" || role === "approval") ? 6 : 0
                    anchors.horizontalCenter: role === "sys" ? parent.horizontalCenter : undefined

                    width: contentCol.width + 30
                    height: contentCol.height + 22

                    color: {
                        if (role === "user")
                            return "#223147";
                        if (role === "ai" || role === "approval")
                            return "#161b24";
                        if (role === "sys")
                            return msgText.indexOf("Error") !== -1 || msgText.indexOf("⚠️") !== -1 || msgText.indexOf("󰅚") !== -1 ? "#341a22" : "#141c24";
                        return "#161b24";
                    }
                    radius: role === "sys" ? 12 : 16

                    border.color: {
                        if (role === "user")
                            return "#59c2ff";
                        if (role === "approval")
                            return "#e5b454";
                        if (role === "sys")
                            return msgText.indexOf("Error") !== -1 || msgText.indexOf("⚠️") !== -1 || msgText.indexOf("󰅚") !== -1 ? "#f07178" : "#283446";
                        return "#232a38";
                    }
                    border.width: 1

                    Column {
                        id: contentCol
                        anchors.centerIn: parent
                        spacing: 10

                        property real maxWidth: delegateRoot.width * 0.85 - 30

                        TextEdit {
                            id: msgTextItem
                            width: Math.min(textMetric.implicitWidth, contentCol.maxWidth)

                            text: textMetric.text
                            color: {
                                if (role === "user")
                                    return "#e6e1cf";
                                if (role === "ai" || role === "approval")
                                    return "#e6e1cf";
                                if (msgText.indexOf("Error") !== -1 || msgText.indexOf("⚠️") !== -1 || msgText.indexOf("󰅚") !== -1)
                                    return "#f07178";
                                return "#7fd962";
                            }
                            wrapMode: TextEdit.Wrap
                            textFormat: TextEdit.MarkdownText
                            readOnly: true
                            selectByMouse: true
                            font.family: window.monoFont
                            font.pixelSize: textMetric.font.pixelSize
                            selectedTextColor: "#ffffff"
                            selectionColor: "#3e4b59"
                            onLinkActivated: link => Qt.openUrlExternally(link)
                        }

                        Row {
                            visible: role === "approval"
                            anchors.horizontalCenter: parent.horizontalCenter
                            spacing: 12

                            Button {
                                id: approveBtn
                                text: "󰄬 Approve"
                                onClicked: backend.resolveCommandApproval(true)
                                background: Rectangle {
                                    color: approveBtn.down ? "#6bc052" : (approveBtn.hovered ? "#91e675" : "#7fd962")
                                    radius: 10
                                    implicitWidth: 100
                                    implicitHeight: 34
                                }
                                contentItem: Text {
                                    text: parent.text
                                    color: "#0f141c"
                                    font.family: window.monoFont
                                    font.bold: true
                                    font.pixelSize: 13
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }
                            }

                            Button {
                                id: denyBtn
                                text: "󰅖 Deny"
                                onClicked: backend.resolveCommandApproval(false)
                                background: Rectangle {
                                    color: denyBtn.down ? "#d25a62" : (denyBtn.hovered ? "#ff858d" : "#f07178")
                                    radius: 10
                                    implicitWidth: 100
                                    implicitHeight: 34
                                }
                                contentItem: Text {
                                    text: parent.text
                                    color: "#0f141c"
                                    font.family: window.monoFont
                                    font.bold: true
                                    font.pixelSize: 13
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }
                            }
                        }
                    }
                }
            }
        }

        // Attachments Preview Bar (Chips)
        RowLayout {
            id: attachmentsBar
            visible: attachmentsModel.count > 0
            Layout.fillWidth: true
            spacing: 8

            ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: 36
                clip: true
                ScrollBar.horizontal.policy: ScrollBar.AsNeeded
                ScrollBar.vertical.policy: ScrollBar.AlwaysOff

                Row {
                    spacing: 8
                    Repeater {
                        model: attachmentsModel
                        delegate: Rectangle {
                            height: 28
                            radius: 14
                            color: "#181d28"
                            border.color: "#283040"
                            border.width: 1
                            implicitWidth: chipRow.implicitWidth + 18

                            Row {
                                id: chipRow
                                anchors.centerIn: parent
                                spacing: 6

                                Text {
                                    text: {
                                        var ext = model.fileName.split('.').pop().toLowerCase();
                                        if (ext === "pdf") return "󰈦";
                                        if (ext === "txt" || ext === "md" || ext === "markdown") return "󰈙";
                                        if (["png", "jpg", "jpeg", "webp", "gif", "bmp"].indexOf(ext) !== -1) return "󰋩";
                                        return "󰏫";
                                    }
                                    color: "#59c2ff"
                                    font.family: window.monoFont
                                    font.pixelSize: 12
                                    anchors.verticalCenter: parent.verticalCenter
                                }

                                Text {
                                    text: model.fileName
                                    color: "#e6e1cf"
                                    font.family: window.monoFont
                                    font.pixelSize: 11
                                    elide: Text.ElideMiddle
                                    maximumLineCount: 1
                                    anchors.verticalCenter: parent.verticalCenter
                                }

                                Text {
                                    text: "✕"
                                    color: chipCloseMouse.containsMouse ? "#f07178" : "#828c99"
                                    font.family: window.monoFont
                                    font.pixelSize: 11
                                    font.bold: true
                                    anchors.verticalCenter: parent.verticalCenter

                                    MouseArea {
                                        id: chipCloseMouse
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: backend.removeAttachment(model.filePath)
                                    }
                                }
                            }
                        }
                    }
                }
            }

            Button {
                text: "Limpiar"
                Layout.preferredHeight: 28
                visible: attachmentsModel.count > 1
                background: Rectangle {
                    color: parent.hovered ? "#341a22" : "transparent"
                    radius: 8
                    border.color: parent.hovered ? "#f07178" : "#283446"
                    border.width: 1
                }
                contentItem: Text {
                    text: parent.text
                    color: parent.hovered ? "#f07178" : "#828c99"
                    font.family: window.monoFont
                    font.pixelSize: 10
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
                onClicked: backend.clearPendingAttachments()
            }
        }

        // Bottom Controls Bar
        RowLayout {
            Layout.fillWidth: true
            spacing: 10

            // Help Button
            Button {
                id: helpButton
                text: "󰞋"
                Layout.preferredWidth: 54
                Layout.preferredHeight: 54
                ToolTip.visible: hovered
                ToolTip.text: "Ayuda y comandos (/new, /clear, /help)"
                background: Rectangle {
                    color: parent.down ? "#283446" : (parent.hovered ? "#222a38" : "#181d28")
                    radius: 14
                    border.color: parent.hovered ? "#59c2ff" : "#283040"
                    border.width: 1
                }
                contentItem: Text {
                    text: parent.text
                    color: parent.hovered ? "#59c2ff" : "#828c99"
                    font.family: window.monoFont
                    font.pixelSize: 22
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
                onClicked: backend.show_help()
            }

            // TTS Voice Toggle Button
            Button {
                id: ttsButton
                text: isTtsActive ? "󰕾" : "󰝟"
                Layout.preferredWidth: 54
                Layout.preferredHeight: 54
                ToolTip.visible: hovered
                ToolTip.text: isTtsActive ? "Voz de respuesta activada (clic para silenciar o usa /voice)" : "Voz de respuesta silenciada (clic para activar o usa /voice)"
                background: Rectangle {
                    color: isTtsActive ? "#1e3347" : (parent.down ? "#283446" : (parent.hovered ? "#222a38" : "#181d28"))
                    radius: 14
                    border.color: isTtsActive ? "#59c2ff" : (parent.hovered ? "#59c2ff" : "#283040")
                    border.width: 1
                }
                contentItem: Text {
                    text: parent.text
                    color: isTtsActive ? "#59c2ff" : (parent.hovered ? "#59c2ff" : "#606b7a")
                    font.family: window.monoFont
                    font.pixelSize: 22
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
                onClicked: backend.toggleTTS()
            }

            // Text Input Box Container with integrated '+' Attach Button
            Rectangle {
                id: inputContainer
                Layout.fillWidth: true
                Layout.preferredHeight: 54
                color: "#181d28"
                radius: 14
                border.color: inputBox.activeFocus ? "#59c2ff" : "#283040"
                border.width: 1

                RowLayout {
                    anchors.fill: parent
                    spacing: 0

                    // Integrated Attach File Button (+)
                    Button {
                        id: attachButton
                        text: "󰐕"
                        Layout.preferredWidth: 42
                        Layout.fillHeight: true
                        ToolTip.visible: hovered
                        ToolTip.text: isVisionSupported ? "Adjuntar archivo o imagen..." : "Adjuntar archivo (Aviso: el modelo activo no soporta visión multimodal)"
                        background: Rectangle {
                            color: "transparent"
                        }
                        contentItem: Text {
                            text: parent.text
                            color: attachmentsModel.count > 0 ? "#59c2ff" : (parent.hovered ? "#59c2ff" : "#606b7a")
                            font.family: window.monoFont
                            font.pixelSize: 20
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                        onClicked: backend.selectFilesDialog()
                    }

                    // Text Input ScrollView
                    ScrollView {
                        id: inputScrollView
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        ScrollBar.vertical.policy: ScrollBar.AsNeeded
                        background: null

                        TextArea {
                            id: inputBox
                            width: inputScrollView.availableWidth
                            placeholderText: "Escribe un mensaje o pulsa el micro..."
                            placeholderTextColor: "#4f5a6b"
                            color: "#e6e1cf"
                            background: null
                            font.family: window.monoFont
                            font.pixelSize: window.systemFontSize
                            wrapMode: TextArea.Wrap
                            verticalAlignment: lineCount <= 1 ? TextEdit.AlignVCenter : TextEdit.AlignTop
                            leftPadding: 4
                            rightPadding: 12
                            topPadding: lineCount <= 1 ? 6 : 8
                            bottomPadding: lineCount <= 1 ? 6 : 8

                            onCursorRectangleChanged: {
                                var flick = inputScrollView.contentItem;
                                if (!flick) return;
                                if (cursorRectangle.y < flick.contentY) {
                                    flick.contentY = Math.max(0, cursorRectangle.y - topPadding);
                                } else if (cursorRectangle.y + cursorRectangle.height > flick.contentY + flick.height) {
                                    flick.contentY = Math.min(flick.contentHeight - flick.height, cursorRectangle.y + cursorRectangle.height + bottomPadding - flick.height);
                                }
                            }

                            Keys.onPressed: event => {
                                if (event.key === Qt.Key_Return && !event.modifiers) {
                                    var txt = text.trim();
                                    if (txt !== "") {
                                        if (txt.toLowerCase() === "v")
                                            backend.toggleVoiceRecording();
                                        else
                                            backend.processInput(txt);
                                        text = "";
                                    }
                                    event.accepted = true;
                                } else if ((event.key === Qt.Key_V) && (event.modifiers & Qt.ControlModifier)) {
                                    // If clipboard has an image, attach it and consume event
                                    if (backend.pasteFromClipboard()) {
                                        event.accepted = true;
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // Mic Button
            Button {
                id: micButton
                text: isVoiceActive ? "󰍬" : "󰍭"
                Layout.preferredWidth: 54
                Layout.preferredHeight: 54
                ToolTip.visible: hovered
                ToolTip.text: isVoiceActive ? "Detener grabación de voz" : "Activar modo de voz (o pulsa 'v')"
                background: Rectangle {
                    color: isVoiceActive ? "#2b3d2b" : (parent.down ? "#283446" : (parent.hovered ? "#222a38" : "#181d28"))
                    radius: 14
                    border.color: isVoiceActive ? "#7fd962" : (parent.hovered ? "#59c2ff" : "#283040")
                    border.width: 1
                }
                contentItem: Text {
                    text: parent.text
                    color: isVoiceActive ? "#7fd962" : (parent.hovered ? "#59c2ff" : "#828c99")
                    font.family: window.monoFont
                    font.pixelSize: 22
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
                onClicked: backend.toggleVoiceRecording()
            }

            // Stop AI Operation Button
            Button {
                id: stopButton
                text: "󰓛"
                visible: false
                Layout.preferredWidth: 54
                Layout.preferredHeight: 54
                ToolTip.visible: hovered
                ToolTip.text: "Detener generación"
                background: Rectangle {
                    color: parent.down ? "#5c2328" : (parent.hovered ? "#471c21" : "#341a22")
                    radius: 14
                    border.color: parent.hovered ? "#f07178" : "#54252d"
                    border.width: 1
                }
                contentItem: Text {
                    text: parent.text
                    color: "#f07178"
                    font.family: window.monoFont
                    font.pixelSize: 22
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
                onClicked: backend.stopAIOperation()
            }
        }

        // Model and Reasoning Selection Badges Row
        Row {
            Layout.alignment: Qt.AlignHCenter
            spacing: 8
            visible: modelLabel.text !== ""

            // Active Model Pill Badge (Clickable Dropdown)
            Rectangle {
                id: modelBadge
                height: 24
                radius: 12
                color: badgeMouseArea.containsMouse ? "#1c2230" : "#141822"
                border.color: badgeMouseArea.containsMouse ? "#59c2ff" : "#232a38"
                border.width: 1
                implicitWidth: badgeRow.implicitWidth + 24

            Row {
                id: badgeRow
                anchors.centerIn: parent
                spacing: 6

                Label {
                    id: modelLabel
                    text: ""
                    color: badgeMouseArea.containsMouse ? "#a6b3c2" : "#606b7a"
                    font.family: window.monoFont
                    font.pixelSize: 11
                    font.bold: false
                    anchors.verticalCenter: parent.verticalCenter
                }

                Label {
                    text: "▾"
                    color: badgeMouseArea.containsMouse ? "#59c2ff" : "#606b7a"
                    font.family: window.monoFont
                    font.pixelSize: 10
                    anchors.verticalCenter: parent.verticalCenter
                }
            }

            MouseArea {
                id: badgeMouseArea
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: {
                    if (modelPopup.visible) {
                        modelPopup.close();
                    } else {
                        modelPopup.open();
                    }
                }
            }

            Popup {
                id: modelPopup
                y: -height - 6
                x: (parent.width - width) / 2
                width: 280
                padding: 6
                closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent

                background: Rectangle {
                    color: "#141822"
                    radius: 12
                    border.color: "#283446"
                    border.width: 1
                }

                contentItem: Column {
                    spacing: 4

                    Text {
                        text: "󰚩 Seleccionar Modelo"
                        color: "#59c2ff"
                        font.family: window.monoFont
                        font.pixelSize: 12
                        font.bold: true
                        leftPadding: 8
                        topPadding: 4
                        bottomPadding: 4
                    }

                    Rectangle {
                        width: parent.width
                        height: 1
                        color: "#232a38"
                    }

                    ScrollView {
                        width: parent.width
                        implicitHeight: Math.min(modelColumn.implicitHeight, 360)
                        clip: true

                        ScrollBar.vertical: ScrollBar {
                            policy: ScrollBar.AsNeeded
                            contentItem: Rectangle {
                                color: "#2d3648"
                                radius: 4
                            }
                        }

                        Column {
                            id: modelColumn
                            width: parent.width
                            spacing: 3

                            Repeater {
                                model: modelsModel

                                delegate: Item {
                                    width: modelColumn.width
                                    height: model.is_header ? 24 : 32

                                    // Category Header Delegate
                                    Rectangle {
                                        visible: model.is_header
                                        anchors.fill: parent
                                        color: "transparent"

                                        Row {
                                            anchors.fill: parent
                                            anchors.leftMargin: 8
                                            anchors.rightMargin: 8
                                            spacing: 6

                                            Text {
                                                text: model.header_title
                                                color: "#59c2ff"
                                                font.family: window.monoFont
                                                font.pixelSize: 10
                                                font.bold: true
                                                elide: Text.ElideRight
                                                anchors.verticalCenter: parent.verticalCenter
                                            }
                                        }
                                    }

                                    // Model Item Delegate
                                    Rectangle {
                                        visible: !model.is_header
                                        anchors.fill: parent
                                        radius: 8
                                        color: itemMouse.containsMouse ? "#1e2638" : (model.active ? "#192230" : "transparent")

                                        Row {
                                            anchors.fill: parent
                                            anchors.leftMargin: 10
                                            anchors.rightMargin: 10
                                            spacing: 8

                                            Text {
                                                text: model.active ? "●" : "○"
                                                color: model.active ? "#7fd962" : "#606b7a"
                                                font.family: window.monoFont
                                                font.pixelSize: 11
                                                anchors.verticalCenter: parent.verticalCenter
                                            }

                                            Column {
                                                anchors.verticalCenter: parent.verticalCenter
                                                Text {
                                                    text: model.key
                                                    color: model.active ? "#ffffff" : "#a6b3c2"
                                                    font.family: window.monoFont
                                                    font.pixelSize: 12
                                                    font.bold: model.active
                                                    elide: Text.ElideRight
                                                }
                                            }
                                        }

                                        MouseArea {
                                            id: itemMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: {
                                                backend.switch_model(model.key);
                                                modelPopup.close();
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    Rectangle {
                        width: parent.width
                        height: 1
                        color: "#232a38"
                    }

                    // About / Version Item
                    Rectangle {
                        width: parent.width
                        height: 30
                        radius: 8
                        color: aboutMouse.containsMouse ? "#1e2638" : "transparent"

                        Row {
                            anchors.fill: parent
                            anchors.leftMargin: 10
                            anchors.rightMargin: 10
                            spacing: 8

                            Text {
                                text: "󰘳"
                                color: "#59c2ff"
                                font.family: window.monoFont
                                font.pixelSize: 13
                                anchors.verticalCenter: parent.verticalCenter
                            }

                            Text {
                                text: "About (v1.5.0)"
                                color: "#828c99"
                                font.family: window.monoFont
                                font.pixelSize: 11
                                anchors.verticalCenter: parent.verticalCenter
                            }
                        }

                        MouseArea {
                            id: aboutMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                backend.show_about();
                                modelPopup.close();
                            }
                        }
                    }
                }
            }
        }

        // Active Reasoning Pill Badge (Clickable Dropdown)
        Rectangle {
            id: reasoningBadge
            height: 24
            radius: 12
            color: !isReasoningSupported ? "#12151c" : (reasoningMouseArea.containsMouse ? "#1c2230" : "#141822")
            border.color: !isReasoningSupported ? "#1e2430" : (reasoningMouseArea.containsMouse ? "#59c2ff" : (activeReasoningEffort !== "none" ? "#2f4868" : "#232a38"))
            border.width: 1
            implicitWidth: reasoningRow.implicitWidth + 24
            opacity: isReasoningSupported ? 1.0 : 0.65

            Row {
                id: reasoningRow
                anchors.centerIn: parent
                spacing: 6

                Label {
                    id: reasoningLabel
                    text: getReasoningLabel(activeReasoningEffort)
                    color: !isReasoningSupported ? "#4a5568" : (reasoningMouseArea.containsMouse ? "#a6b3c2" : (activeReasoningEffort !== "none" ? "#59c2ff" : "#606b7a"))
                    font.family: window.monoFont
                    font.pixelSize: 11
                    font.bold: isReasoningSupported && activeReasoningEffort !== "none"
                    anchors.verticalCenter: parent.verticalCenter
                }

                Label {
                    visible: isReasoningSupported
                    text: "▾"
                    color: reasoningMouseArea.containsMouse ? "#59c2ff" : "#606b7a"
                    font.family: window.monoFont
                    font.pixelSize: 10
                    anchors.verticalCenter: parent.verticalCenter
                }
            }

            ToolTip.visible: reasoningMouseArea.containsMouse
            ToolTip.text: !isReasoningSupported ? "El modelo activo no soporta modo de razonamiento / thinking" : "Nivel de razonamiento (thinking): " + activeReasoningEffort

            MouseArea {
                id: reasoningMouseArea
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: isReasoningSupported ? Qt.PointingHandCursor : Qt.ArrowCursor
                onClicked: {
                    if (!isReasoningSupported) return;
                    if (reasoningPopup.visible) {
                        reasoningPopup.close();
                    } else {
                        reasoningPopup.open();
                    }
                }
            }

            Popup {
                id: reasoningPopup
                y: -height - 6
                x: (parent.width - width) / 2
                width: 240
                padding: 6
                closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent

                background: Rectangle {
                    color: "#141822"
                    radius: 12
                    border.color: "#283446"
                    border.width: 1
                }

                contentItem: Column {
                    spacing: 4

                    Text {
                        text: "󰟷 Modo de Razonamiento"
                        color: "#59c2ff"
                        font.family: window.monoFont
                        font.pixelSize: 12
                        font.bold: true
                        leftPadding: 8
                        topPadding: 4
                        bottomPadding: 4
                    }

                    Rectangle {
                        width: parent.width
                        height: 1
                        color: "#232a38"
                    }

                    Column {
                        width: parent.width
                        spacing: 3

                        // Option 1: Desactivado (none)
                        Rectangle {
                            width: parent.width
                            height: 32
                            radius: 8
                            color: optNoneMouse.containsMouse ? "#1e2638" : (activeReasoningEffort === "none" ? "#192230" : "transparent")

                            Row {
                                anchors.fill: parent
                                anchors.leftMargin: 10
                                anchors.rightMargin: 10
                                spacing: 8

                                Text {
                                    text: activeReasoningEffort === "none" ? "●" : "○"
                                    color: activeReasoningEffort === "none" ? "#7fd962" : "#606b7a"
                                    font.family: window.monoFont
                                    font.pixelSize: 11
                                    anchors.verticalCenter: parent.verticalCenter
                                }

                                Column {
                                    anchors.verticalCenter: parent.verticalCenter
                                    Text {
                                        text: "Desactivado (none)"
                                        color: activeReasoningEffort === "none" ? "#ffffff" : "#a6b3c2"
                                        font.family: window.monoFont
                                        font.pixelSize: 12
                                        font.bold: activeReasoningEffort === "none"
                                    }
                                }
                            }

                            MouseArea {
                                id: optNoneMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    backend.switch_reasoning("none");
                                    reasoningPopup.close();
                                }
                            }
                        }

                        // Option 2: Bajo (low)
                        Rectangle {
                            width: parent.width
                            height: 32
                            radius: 8
                            color: optLowMouse.containsMouse ? "#1e2638" : (activeReasoningEffort === "low" ? "#192230" : "transparent")

                            Row {
                                anchors.fill: parent
                                anchors.leftMargin: 10
                                anchors.rightMargin: 10
                                spacing: 8

                                Text {
                                    text: activeReasoningEffort === "low" ? "●" : "○"
                                    color: activeReasoningEffort === "low" ? "#7fd962" : "#606b7a"
                                    font.family: window.monoFont
                                    font.pixelSize: 11
                                    anchors.verticalCenter: parent.verticalCenter
                                }

                                Column {
                                    anchors.verticalCenter: parent.verticalCenter
                                    Text {
                                        text: "Bajo (low)"
                                        color: activeReasoningEffort === "low" ? "#ffffff" : "#a6b3c2"
                                        font.family: window.monoFont
                                        font.pixelSize: 12
                                        font.bold: activeReasoningEffort === "low"
                                    }
                                }
                            }

                            MouseArea {
                                id: optLowMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    backend.switch_reasoning("low");
                                    reasoningPopup.close();
                                }
                            }
                        }

                        // Option 3: Medio (medium)
                        Rectangle {
                            width: parent.width
                            height: 32
                            radius: 8
                            color: optMedMouse.containsMouse ? "#1e2638" : (activeReasoningEffort === "medium" ? "#192230" : "transparent")

                            Row {
                                anchors.fill: parent
                                anchors.leftMargin: 10
                                anchors.rightMargin: 10
                                spacing: 8

                                Text {
                                    text: activeReasoningEffort === "medium" ? "●" : "○"
                                    color: activeReasoningEffort === "medium" ? "#7fd962" : "#606b7a"
                                    font.family: window.monoFont
                                    font.pixelSize: 11
                                    anchors.verticalCenter: parent.verticalCenter
                                }

                                Column {
                                    anchors.verticalCenter: parent.verticalCenter
                                    Text {
                                        text: "Medio (medium)"
                                        color: activeReasoningEffort === "medium" ? "#ffffff" : "#a6b3c2"
                                        font.family: window.monoFont
                                        font.pixelSize: 12
                                        font.bold: activeReasoningEffort === "medium"
                                    }
                                }
                            }

                            MouseArea {
                                id: optMedMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    backend.switch_reasoning("medium");
                                    reasoningPopup.close();
                                }
                            }
                        }

                        // Option 4: Alto (high)
                        Rectangle {
                            width: parent.width
                            height: 32
                            radius: 8
                            color: optHighMouse.containsMouse ? "#1e2638" : (activeReasoningEffort === "high" ? "#192230" : "transparent")

                            Row {
                                anchors.fill: parent
                                anchors.leftMargin: 10
                                anchors.rightMargin: 10
                                spacing: 8

                                Text {
                                    text: activeReasoningEffort === "high" ? "●" : "○"
                                    color: activeReasoningEffort === "high" ? "#7fd962" : "#606b7a"
                                    font.family: window.monoFont
                                    font.pixelSize: 11
                                    anchors.verticalCenter: parent.verticalCenter
                                }

                                Column {
                                    anchors.verticalCenter: parent.verticalCenter
                                    Text {
                                        text: "Alto (high)"
                                        color: activeReasoningEffort === "high" ? "#ffffff" : "#a6b3c2"
                                        font.family: window.monoFont
                                        font.pixelSize: 12
                                        font.bold: activeReasoningEffort === "high"
                                    }
                                }
                            }

                            MouseArea {
                                id: optHighMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    backend.switch_reasoning("high");
                                    reasoningPopup.close();
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
}
