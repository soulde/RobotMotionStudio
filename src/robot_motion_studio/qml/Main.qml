import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Layouts

ApplicationWindow {
    id: window
    title: "Robot Motion Studio"
    width: 1440
    height: 900
    minimumWidth: 1040
    minimumHeight: 680
    visible: true
    flags: Qt.Window | Qt.FramelessWindowHint
    color: "#101318"
    Material.theme: Material.Dark
    Material.accent: "#73c7ae"
    palette.window: "#171b22"
    palette.windowText: "#e8edf4"
    palette.button: "#232a33"
    palette.buttonText: "#e8edf4"
    palette.base: "#13171d"
    palette.alternateBase: "#171b22"
    palette.text: "#e8edf4"
    palette.placeholderText: "#929cab"
    palette.highlight: "#73c7ae"

    readonly property color panelColor: "#171b22"
    readonly property color borderColor: "#292f39"
    readonly property color textColor: "#e8edf4"
    readonly property color mutedColor: "#929cab"
    readonly property color accentColor: "#73c7ae"
    readonly property int compactControlHeight: 38
    readonly property int inputControlHeight: 34
    property bool allowClose: false

    function pad(value, width) {
        var text = String(value)
        while (text.length < width)
            text = "0" + text
        return text
    }

    function formatTime(seconds) {
        var milliseconds = Math.max(0, Math.round(seconds * 1000))
        var minutes = Math.floor(milliseconds / 60000)
        var wholeSeconds = Math.floor(milliseconds / 1000) % 60
        var fraction = milliseconds % 1000
        return pad(minutes, 2) + ":" + pad(wholeSeconds, 2) + "." + pad(fraction, 3)
    }

    function hasTextFocus() {
        return activeFocusItem instanceof TextInput
    }

    onClosing: function(close) {
        if (!window.allowClose && appController.projectDirty) {
            close.accepted = false
            projectTitleBar.requestClose()
        }
    }

    Shortcut {
        sequence: "Space"
        enabled: !window.hasTextFocus()
        onActivated: appController.toggle_playback()
    }
    Shortcut { sequence: "Left"; enabled: !window.hasTextFocus(); onActivated: appController.previous_frame() }
    Shortcut { sequence: "Right"; enabled: !window.hasTextFocus(); onActivated: appController.next_frame() }
    Shortcut { sequence: "Shift+Left"; enabled: !window.hasTextFocus(); onActivated: appController.jump_seconds(-5) }
    Shortcut { sequence: "Shift+Right"; enabled: !window.hasTextFocus(); onActivated: appController.jump_seconds(5) }
    Shortcut { sequence: "J"; enabled: !window.hasTextFocus(); onActivated: appController.reverse_playback() }
    Shortcut { sequence: "K"; enabled: !window.hasTextFocus(); onActivated: appController.pause() }
    Shortcut { sequence: "L"; enabled: !window.hasTextFocus(); onActivated: appController.forward_playback() }
    Shortcut { sequence: "Home"; enabled: !window.hasTextFocus(); onActivated: appController.home() }
    Shortcut { sequence: "End"; enabled: !window.hasTextFocus(); onActivated: appController.end() }
    Shortcut { objectName: "trimLeftShortcut"; sequence: "Alt+Q"; enabled: !window.hasTextFocus(); onActivated: appController.trim_left() }
    Shortcut { objectName: "trimRightShortcut"; sequence: "Alt+W"; enabled: !window.hasTextFocus(); onActivated: appController.trim_right() }
    Shortcut { objectName: "trimToSelectionShortcut"; sequence: "Alt+E"; enabled: !window.hasTextFocus(); onActivated: appController.trim_to_selection() }
    Shortcut { objectName: "deleteRangeShortcut"; sequence: "Delete"; enabled: !window.hasTextFocus(); onActivated: appController.delete_range() }
    Shortcut { objectName: "undoEditShortcut"; sequence: "Ctrl+Z"; enabled: !window.hasTextFocus() && appController.canUndo; onActivated: appController.undo_edit() }
    Shortcut { objectName: "redoEditShortcut"; sequence: "Ctrl+Shift+Z"; enabled: !window.hasTextFocus() && appController.canRedo; onActivated: appController.redo_edit() }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        ProjectTitleBar {
            id: projectTitleBar
            Layout.fillWidth: true
            Layout.preferredHeight: 48
            controller: appController
            hostWindow: window
            onCloseConfirmed: {
                window.allowClose = true
                window.close()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            Rectangle {
                Layout.preferredWidth: 310
                Layout.fillHeight: true
                color: window.panelColor
                border.color: window.borderColor

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 18
                    spacing: 14

                    RowLayout {
                        Layout.fillWidth: true
                        Label {
                            text: "Dataset"
                            color: window.textColor
                            font.pixelSize: 14
                            font.weight: Font.DemiBold
                        }
                        Item { Layout.fillWidth: true }
                        ToolButton {
                            text: "↻"
                            ToolTip.text: "Reload dataset"
                            ToolTip.visible: hovered
                            onClicked: appController.refresh_dataset()
                        }
                    }

                    Button {
                        objectName: "chooseDatasetButton"
                        implicitHeight: window.compactControlHeight
                        Layout.fillWidth: true
                        text: "Choose Dataset Folder…"
                        highlighted: true
                        enabled: appController.projectName === "No Project"
                        onClicked: appController.choose_dataset_root()
                    }

                    TextField {
                        objectName: "searchEntry"
                        implicitHeight: window.inputControlHeight
                        Layout.fillWidth: true
                        placeholderText: "Search motions"
                        onTextEdited: appController.set_search_query(text)
                    }

                    Label {
                        Layout.fillWidth: true
                        text: appController.datasetRoot
                        color: window.mutedColor
                        font.pixelSize: 10
                        elide: Text.ElideMiddle
                    }

                    Label {
                        objectName: "datasetStats"
                        Layout.fillWidth: true
                        text: "Total: " + Number(appController.datasetDurationHours).toFixed(2)
                              + " h · " + Number(appController.datasetFrameCount).toLocaleString()
                              + " frames"
                        color: window.mutedColor
                        font.pixelSize: 11
                        visible: appController.datasetRoot.length > 0
                    }

                    Label {
                        Layout.fillWidth: true
                        Layout.topMargin: 8
                        text: "MOTIONS"
                        color: window.mutedColor
                        font.pixelSize: 10
                        font.weight: Font.DemiBold
                    }

                    ScrollView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        contentWidth: availableWidth
                        background: Rectangle {
                            radius: 6
                            color: "#13171d"
                            border.color: window.borderColor
                        }

                        Column {
                            width: parent.width
                            spacing: 4

                            Repeater {
                                model: appController.groupedMotions
                                delegate: Column {
                                    required property var modelData
                                    width: parent.width
                                    spacing: 2

                                    Label {
                                        leftPadding: 10
                                        topPadding: 10
                                        text: modelData.directory
                                        color: window.mutedColor
                                        font.pixelSize: 10
                                        font.weight: Font.DemiBold
                                    }

                                    Repeater {
                                        model: modelData.motions
                                        delegate: ItemDelegate {
                                            required property var modelData
                                            width: parent.width
                                            height: 36
                                            text: modelData.name
                                            highlighted: appController.activeMotion.path === modelData.path
                                            onClicked: appController.load_motion(modelData.index)

                                            ToolTip.text: modelData.relativePath
                                            ToolTip.visible: hovered
                                        }
                                    }
                                }
                            }

                            Label {
                                visible: appController.totalMotions === 0
                                width: parent.width
                                padding: 18
                                text: appController.datasetRoot.length === 0
                                      ? "Choose a folder containing SOMA BVH files to browse your dataset."
                                      : "No matching motions found."
                                color: window.mutedColor
                                wrapMode: Text.WordWrap
                                horizontalAlignment: Text.AlignHCenter
                            }
                        }
                    }

                    Label {
                        Layout.fillWidth: true
                        text: appController.statusMessage
                        color: window.mutedColor
                        font.pixelSize: 10
                        elide: Text.ElideRight
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        Button {
                            implicitHeight: window.compactControlHeight
                            text: "Previous"
                            enabled: appController.selectedIndex > 0
                            onClicked: appController.previous_motion()
                        }
                        Item { Layout.fillWidth: true }
                        Label {
                            text: (appController.selectedIndex >= 0 ? appController.selectedIndex + 1 : 0)
                                  + " / " + appController.totalMotions
                            color: window.mutedColor
                        }
                        Item { Layout.fillWidth: true }
                        Button {
                            implicitHeight: window.compactControlHeight
                            text: "Next"
                            enabled: appController.selectedIndex >= 0
                                     && appController.selectedIndex + 1 < appController.totalMotions
                            onClicked: appController.next_motion()
                        }
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                color: "#101318"

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 20
                    spacing: 14

                    TabBar {
                        id: workspaceTabs
                        objectName: "centerWorkspaceTabs"
                        Layout.fillWidth: true
                        TabButton { objectName: "viewportWorkspaceTab"; text: "Viewport" }
                        TabButton { objectName: "retargetWorkspaceTab"; text: "Retarget" }
                        onCurrentIndexChanged: {
                            var retargetActive = currentIndex === 1
                            appController.set_retarget_workspace_active(retargetActive)
                            if (retargetActive)
                                appController.retargetService.refresh_targets()
                        }
                        Component.onCompleted: appController.set_retarget_workspace_active(currentIndex === 1)
                    }

                    StackLayout {
                        id: workspacePages
                        objectName: "centerWorkspacePages"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        currentIndex: workspaceTabs.currentIndex

                        ColumnLayout {
                            spacing: 8
                            RowLayout {
                                Layout.fillWidth: true
                                Label {
                                    text: "Viewport"
                                    color: window.textColor
                                    font.pixelSize: 14
                                    font.weight: Font.DemiBold
                                }
                                Item { Layout.fillWidth: true }
                                ToolButton {
                                    text: "Reset View"
                                    onClicked: appController.viewport.reset_camera()
                                }
                                CheckBox {
                                    text: "Follow Root"
                                    checked: appController.viewport.followRoot
                                    onToggled: appController.viewport.set_follow_root(checked)
                                }
                            }
                            SkeletonViewport {
                                objectName: "skeletonViewport"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                viewportModel: appController.viewport
                            }
                        }

                        RowLayout {
                            spacing: 10
                            SkeletonViewport {
                                objectName: "retargetSkeletonViewport"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                Layout.minimumWidth: 300
                                viewportModel: appController.retargetViewport
                                onRetargetPointSelected: function(humanJoint) {
                                    appController.retargetViewport.select_correspondence(humanJoint)
                                }
                                onRetargetTransformEdited: function(humanJoint, transform) {
                                    appController.set_retarget_config_value(
                                        "scaler.human_joint_offsets." + humanJoint, transform)
                                }
                            }
                            RetargetInspector {
                                Layout.preferredWidth: Math.min(430, workspacePages.width * 0.46)
                                Layout.minimumWidth: 330
                                Layout.fillHeight: true
                                controller: appController
                            }
                        }
                    }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 226
            color: window.panelColor
            border.color: window.borderColor

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 18
                spacing: 12

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    Button {
                        implicitHeight: window.compactControlHeight
                        text: "−5s"
                        onClicked: appController.jump_seconds(-5)
                    }
                    Button {
                        implicitHeight: window.compactControlHeight
                        text: "|◀"
                        ToolTip.text: "Previous frame"
                        ToolTip.visible: hovered
                        onClicked: appController.previous_frame()
                    }
                    Button {
                        implicitHeight: window.compactControlHeight
                        text: "◀"
                        enabled: !appController.retargetWorkspaceActive
                        ToolTip.text: "Reverse playback"
                        ToolTip.visible: hovered
                        onClicked: appController.reverse_playback()
                    }
                    Button {
                        objectName: "playButton"
                        implicitHeight: window.compactControlHeight
                        text: appController.playing ? "Ⅱ" : "▶"
                        highlighted: true
                        enabled: !appController.retargetWorkspaceActive
                        onClicked: appController.toggle_playback()
                    }
                    Button {
                        objectName: "nextFrameButton"
                        implicitHeight: window.compactControlHeight
                        text: "▶|"
                        ToolTip.text: "Next frame"
                        ToolTip.visible: hovered
                        onClicked: appController.next_frame()
                    }
                    ToolButton {
                        objectName: "previousTagButton"
                        text: "|◀"
                        ToolTip.text: "Previous Tag"
                        enabled: appController.canGoToPreviousTag
                        onClicked: appController.previous_tag()
                    }
                    ToolButton {
                        objectName: "addTagButton"
                        text: "+ Tag"
                        ToolTip.text: "Add Tag at playhead"
                        enabled: appController.projectName !== "No Project"
                        onClicked: appController.add_tag()
                    }
                    ToolButton {
                        objectName: "nextTagButton"
                        text: "Tag ▶|"
                        ToolTip.text: "Next Tag"
                        enabled: appController.canGoToNextTag
                        onClicked: appController.next_tag()
                    }
                    Button {
                        implicitHeight: window.compactControlHeight
                        text: "+5s"
                        onClicked: appController.jump_seconds(5)
                    }
                    TextField {
                        id: timeEntry
                        objectName: "timeEntry"
                        implicitHeight: window.inputControlHeight
                        Layout.preferredWidth: 100
                        horizontalAlignment: Text.AlignHCenter
                        text: window.formatTime(appController.currentTime)
                        selectByMouse: true
                        onAccepted: {
                            appController.seek_time_text(text)
                            text = window.formatTime(appController.currentTime)
                        }
                        Connections {
                            target: appController
                            function onPlaybackStateChanged() {
                                if (!timeEntry.activeFocus)
                                    timeEntry.text = window.formatTime(appController.currentTime)
                            }
                        }
                    }
                    Label { text: "/ " + window.formatTime(appController.duration); color: window.mutedColor }
                    Label { text: "Frame"; color: window.mutedColor; Layout.leftMargin: 4 }
                    TextField {
                        id: frameEntry
                        objectName: "frameEntry"
                        implicitHeight: window.inputControlHeight
                        Layout.preferredWidth: 64
                        horizontalAlignment: Text.AlignHCenter
                        text: String(appController.currentFrame)
                        selectByMouse: true
                        onAccepted: {
                            appController.seek_frame_text(text)
                            text = String(appController.currentFrame)
                        }
                        Connections {
                            target: appController
                            function onPlaybackStateChanged() {
                                if (!frameEntry.activeFocus)
                                    frameEntry.text = String(appController.currentFrame)
                            }
                        }
                    }
                    Label { text: "/ " + appController.totalFrames; color: window.mutedColor }
                    Item { Layout.fillWidth: true }
                    ComboBox {
                        objectName: "speedComboBox"
                        implicitHeight: window.inputControlHeight
                        model: ["0.1x", "0.25x", "0.5x", "1x", "1.5x", "2x", "4x"]
                        currentIndex: Math.max(0, [0.1, 0.25, 0.5, 1, 1.5, 2, 4].indexOf(appController.speed))
                        onActivated: appController.set_speed(Number(currentText.slice(0, -1)))
                    }
                }

                Timeline {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    playbackController: appController
                    rangeModel: appController.timelineView
                    projectActions: projectTitleBar
                }
            }
        }
    }

    MouseArea {
        objectName: "leftResizeHandle"
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: 5
        z: 20
        cursorShape: Qt.SizeHorCursor
        acceptedButtons: Qt.LeftButton
        onPressed: window.startSystemResize(Qt.LeftEdge)
    }
    MouseArea {
        objectName: "rightResizeHandle"
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: 5
        z: 20
        cursorShape: Qt.SizeHorCursor
        acceptedButtons: Qt.LeftButton
        onPressed: window.startSystemResize(Qt.RightEdge)
    }
    MouseArea {
        objectName: "topResizeHandle"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: 5
        z: 20
        cursorShape: Qt.SizeVerCursor
        acceptedButtons: Qt.LeftButton
        onPressed: window.startSystemResize(Qt.TopEdge)
    }
    MouseArea {
        objectName: "bottomResizeHandle"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 5
        z: 20
        cursorShape: Qt.SizeVerCursor
        acceptedButtons: Qt.LeftButton
        onPressed: window.startSystemResize(Qt.BottomEdge)
    }
    MouseArea {
        objectName: "topLeftResizeHandle"
        anchors.left: parent.left
        anchors.top: parent.top
        width: 8
        height: 8
        z: 21
        cursorShape: Qt.SizeFDiagCursor
        acceptedButtons: Qt.LeftButton
        onPressed: window.startSystemResize(Qt.TopEdge | Qt.LeftEdge)
    }
    MouseArea {
        objectName: "topRightResizeHandle"
        anchors.right: parent.right
        anchors.top: parent.top
        width: 8
        height: 8
        z: 21
        cursorShape: Qt.SizeBDiagCursor
        acceptedButtons: Qt.LeftButton
        onPressed: window.startSystemResize(Qt.TopEdge | Qt.RightEdge)
    }
    MouseArea {
        objectName: "bottomLeftResizeHandle"
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        width: 8
        height: 8
        z: 21
        cursorShape: Qt.SizeBDiagCursor
        acceptedButtons: Qt.LeftButton
        onPressed: window.startSystemResize(Qt.BottomEdge | Qt.LeftEdge)
    }
    MouseArea {
        objectName: "bottomRightResizeHandle"
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        width: 8
        height: 8
        z: 21
        cursorShape: Qt.SizeFDiagCursor
        acceptedButtons: Qt.LeftButton
        onPressed: window.startSystemResize(Qt.BottomEdge | Qt.RightEdge)
    }
}
