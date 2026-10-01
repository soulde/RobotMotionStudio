import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    property var playbackController
    property var rangeModel
    property var projectActions

    function frameAtX(x) {
        var frames = playbackController.totalFrames
        if (frames <= 0 || playbackController.fps <= 0)
            return 0
        return Math.max(0, Math.min(frames, Math.round(
            rangeModel.time_at_fraction(x / Math.max(1, track.width)) * playbackController.fps
        )))
    }

    function frameToX(frame) {
        if (!rangeModel || playbackController.fps <= 0 || rangeModel.visibleDuration <= 0)
            return 0
        return (frame / playbackController.fps - rangeModel.visibleStart)
                / rangeModel.visibleDuration * track.width
    }

    function segmentIndex() {
        var segments = playbackController.editSegments
        for (var index = 0; index < segments.length; ++index) {
            if (segments[index].id === playbackController.activeSegmentId)
                return index
        }
        return -1
    }

    function segmentTotalFrames() {
        var segments = playbackController.editSegments
        var total = 0
        for (var index = 0; index < segments.length; ++index)
            total += segments[index].frameCount
        return total
    }

    function segmentStartFrame(segmentIndex) {
        var segments = playbackController.editSegments
        var total = 0
        for (var index = 0; index < segmentIndex; ++index)
            total += segments[index].frameCount
        return total
    }

    function pad(value, width) {
        var text = String(value)
        while (text.length < width)
            text = "0" + text
        return text
    }

    function formatTime(seconds) {
        var milliseconds = Math.max(0, Math.round(seconds * 1000))
        return pad(Math.floor(milliseconds / 60000), 2) + ":"
                + pad(Math.floor(milliseconds / 1000) % 60, 2) + "."
                + pad(milliseconds % 1000, 3)
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 8

        RowLayout {
            Layout.fillWidth: true
            Label {
                text: "Timeline"
                color: "#e8edf4"
                font.pixelSize: 12
                font.weight: Font.DemiBold
            }
            Label {
                text: root.rangeModel
                      ? root.formatTime(root.rangeModel.visibleStart)
                        + " — " + root.formatTime(root.rangeModel.visibleEnd)
                      : ""
                color: "#929cab"
                font.pixelSize: 10
            }
            Item { Layout.fillWidth: true }
            ToolButton {
                text: "−"
                enabled: root.rangeModel && root.rangeModel.visibleDuration < root.rangeModel.clipDuration
                onClicked: root.rangeModel.zoom(0.5, 0.5)
            }
            ToolButton { text: "+"; enabled: root.rangeModel && root.rangeModel.clipDuration > 0; onClicked: root.rangeModel.zoom(2.0, 0.5) }
            ToolButton {
                objectName: "fitSegmentButton"
                text: "Fit Segment"
                ToolTip.text: "Show the active segment from frame 0"
                ToolTip.visible: hovered
                enabled: root.rangeModel && root.rangeModel.clipDuration > 0
                onClicked: root.rangeModel.fit_clip()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 5
            ComboBox {
                objectName: "segmentSelector"
                Layout.preferredWidth: 148
                implicitHeight: 30
                model: root.playbackController.editSegments
                textRole: "name"
                currentIndex: root.segmentIndex()
                enabled: model.length > 0
                onActivated: root.playbackController.select_segment(model[index].id)
            }
            ToolButton { objectName: "trimLeftButton"; text: "Trim Left"; enabled: root.playbackController.editSelectionValid; onClicked: root.playbackController.trim_left() }
            ToolButton { objectName: "trimRightButton"; text: "Trim Right"; enabled: root.playbackController.editSelectionValid; onClicked: root.playbackController.trim_right() }
            ToolButton { objectName: "trimSelectionButton"; text: "Trim to Selection"; enabled: root.playbackController.editSelectionValid; onClicked: root.playbackController.trim_to_selection() }
            ToolButton { objectName: "deleteRangeButton"; text: "Delete Range"; enabled: root.playbackController.editSelectionValid; onClicked: root.playbackController.delete_selection() }
            ToolButton { objectName: "deleteSegmentButton"; text: "Delete Clip"; enabled: root.playbackController.editSegments.length > 1; onClicked: root.playbackController.delete_active_segment() }
            ToolButton { objectName: "splitButton"; text: "Split"; enabled: root.playbackController.currentFrame > 0 && root.playbackController.currentFrame < root.playbackController.totalFrames; onClicked: root.playbackController.split_at_playhead() }
            ToolButton { objectName: "undoButton"; text: "Undo"; enabled: root.playbackController.canUndo; onClicked: root.playbackController.undo_edit() }
            ToolButton { objectName: "redoButton"; text: "Redo"; enabled: root.playbackController.canRedo; onClicked: root.playbackController.redo_edit() }
            ToolButton {
                objectName: "exportClipButton"
                text: "Export Clip"
                enabled: root.playbackController.projectName !== "No Project"
                         && root.playbackController.activeMotion.path !== undefined
                onClicked: root.projectActions.openExportDialog()
            }
        }

        Item {
            id: segmentLane
            objectName: "segmentLane"
            Layout.fillWidth: true
            Layout.preferredHeight: visible ? 28 : 0
            visible: root.playbackController.editSegments.length > 0
            property int segmentCount: root.playbackController.editSegments.length

            Rectangle {
                anchors.fill: parent
                radius: 6
                color: "#11151b"
                border.color: "#303844"
            }

            Repeater {
                model: root.playbackController.editSegments
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    readonly property real segmentTotal: root.segmentTotalFrames()
                    objectName: "segmentBlock" + (index + 1)
                    x: segmentTotal > 0
                       ? root.segmentStartFrame(index) / segmentTotal * segmentLane.width + 2 : 0
                    y: 2
                    width: segmentTotal > 0
                           ? Math.max(3, modelData.frameCount / segmentTotal * segmentLane.width - 4) : 0
                    height: segmentLane.height - 4
                    radius: 5
                    color: modelData.selected ? "#3973c7ae" : "#28333c"
                    border.color: modelData.selected ? "#73c7ae" : "#46515d"
                    border.width: modelData.selected ? 2 : 1
                    z: modelData.selected ? 2 : 1

                    Label {
                        anchors.fill: parent
                        anchors.leftMargin: 8
                        anchors.rightMargin: 8
                        verticalAlignment: Text.AlignVCenter
                        horizontalAlignment: Text.AlignHCenter
                        text: modelData.name
                        color: "#e8edf4"
                        font.pixelSize: 10
                        elide: Text.ElideRight
                    }

                    MouseArea {
                        anchors.fill: parent
                        acceptedButtons: Qt.LeftButton
                        onClicked: root.playbackController.select_segment(modelData.id)
                    }
                }
            }
        }

        Item {
            id: track
            objectName: "timelineTrack"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true

            Rectangle {
                objectName: "selectionOverlay"
                visible: root.playbackController.editSelectionValid
                         && root.playbackController.totalFrames > 0
                x: visible ? root.frameToX(root.playbackController.inFrame) : 0
                width: visible ? Math.max(0, root.frameToX(root.playbackController.outFrame)
                            - root.frameToX(root.playbackController.inFrame)) : 0
                y: 19
                height: Math.max(0, track.height - y)
                color: "#3873c7ae"
                border.color: "#73c7ae"
                border.width: 1
            }

            Canvas {
                id: ruler
                anchors.fill: parent
                onPaint: {
                    var ctx = getContext("2d")
                    ctx.reset()
                    ctx.clearRect(0, 0, width, height)
                    ctx.fillStyle = "#11151b"
                    ctx.fillRect(0, 0, width, height)
                    if (!root.rangeModel || root.rangeModel.visibleDuration <= 0)
                        return
                    var span = root.rangeModel.visibleDuration
                    var desired = span / Math.max(1, width / 90)
                    var magnitude = Math.pow(10, Math.floor(Math.log10(desired)))
                    var normalized = desired / magnitude
                    var tickStep = (normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 5 ? 5 : 10) * magnitude
                    if (root.playbackController.fps > 0)
                        tickStep = Math.max(tickStep, 1 / root.playbackController.fps)
                    var firstTick = Math.ceil(root.rangeModel.visibleStart / tickStep) * tickStep
                    ctx.font = "10px sans-serif"
                    ctx.textAlign = "center"
                    for (var time = firstTick; time <= root.rangeModel.visibleEnd; time += tickStep) {
                        var x = (time - root.rangeModel.visibleStart) / span * width
                        ctx.strokeStyle = "#303844"
                        ctx.beginPath()
                        ctx.moveTo(x, 18)
                        ctx.lineTo(x, height)
                        ctx.stroke()
                        ctx.fillStyle = "#929cab"
                        ctx.fillText(root.formatTime(time), x, 12)
                    }
                    ctx.strokeStyle = "#252c35"
                    ctx.beginPath()
                    ctx.moveTo(0, 18)
                    ctx.lineTo(width, 18)
                    ctx.stroke()
                }
            }

            Rectangle {
                visible: root.playbackController && root.rangeModel
                         && root.playbackController.duration > 0
                         && root.playbackController.currentTime >= root.rangeModel.visibleStart
                         && root.playbackController.currentTime <= root.rangeModel.visibleEnd
                x: visible ? (root.playbackController.currentTime - root.rangeModel.visibleStart)
                           / Math.max(root.rangeModel.visibleDuration, 0.000001) * track.width - width / 2 : 0
                y: 0
                width: 2
                height: track.height
                color: "#f3b56f"
            }

            Connections {
                target: root.rangeModel
                function onRangeChanged() { ruler.requestPaint() }
            }
            Connections {
                target: root.playbackController
                function onPlaybackStateChanged() { ruler.requestPaint() }
            }

            MouseArea {
                objectName: "timelineSeekArea"
                anchors.fill: parent
                acceptedButtons: Qt.LeftButton | Qt.MiddleButton
                property real lastX: 0
                property bool panning: false
                onPressed: function(mouse) {
                    lastX = mouse.x
                    panning = (mouse.buttons & Qt.MiddleButton) || (mouse.modifiers & Qt.ShiftModifier)
                    if (!panning)
                        root.playbackController.seek_time(root.rangeModel.time_at_fraction(mouse.x / width))
                }
                onPositionChanged: function(mouse) {
                    if (!(mouse.buttons & (Qt.LeftButton | Qt.MiddleButton)))
                        return
                    var dx = mouse.x - lastX
                    lastX = mouse.x
                    if (panning)
                        root.rangeModel.pan(-dx / Math.max(1, width))
                    else
                        root.playbackController.seek_time(root.rangeModel.time_at_fraction(mouse.x / width))
                }
                onWheel: function(wheel) {
                    var factor = wheel.angleDelta.y > 0 ? 1.25 : 0.8
                    root.rangeModel.zoom(factor, wheel.x / Math.max(1, width))
                }
            }

            Component {
                id: rangeHandleComponent
                Rectangle {
                    property bool isIn: false
                    readonly property int markerFrame: isIn ? root.playbackController.inFrame : root.playbackController.outFrame
                    objectName: isIn ? "inPointHandle" : "outPointHandle"
                    readonly property real markerTime: root.playbackController.fps > 0
                                                       ? markerFrame / root.playbackController.fps : 0
                    visible: markerFrame >= 0 && root.playbackController.totalFrames > 0
                             && root.rangeModel
                             && markerTime >= root.rangeModel.visibleStart
                             && markerTime <= root.rangeModel.visibleEnd
                    x: visible ? root.frameToX(markerFrame) - width / 2 : 0
                    y: 16
                    width: 10
                    height: Math.max(16, track.height - y)
                    radius: 3
                    color: isIn ? "#73c7ae" : "#f3b56f"
                    z: 5

                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.SizeHorCursor
                        acceptedButtons: Qt.LeftButton
                        preventStealing: true
                        onPositionChanged: function(mouse) {
                            if (!(pressedButtons & Qt.LeftButton))
                                return
                            var frame = root.frameAtX(parent.x + mouse.x)
                            var inFrame = parent.isIn ? frame
                                                      : Math.max(0, root.playbackController.inFrame < 0 ? 0 : root.playbackController.inFrame)
                            var outFrame = parent.isIn ? (root.playbackController.outFrame < 0
                                                            ? root.playbackController.totalFrames
                                                            : root.playbackController.outFrame)
                                                       : frame
                            if (inFrame >= outFrame) {
                                if (parent.isIn)
                                    inFrame = Math.max(0, outFrame - 1)
                                else
                                    outFrame = Math.min(root.playbackController.totalFrames, inFrame + 1)
                            }
                            root.playbackController.set_edit_selection(inFrame, outFrame)
                        }
                    }
                }
            }
            Loader {
                sourceComponent: rangeHandleComponent
                onLoaded: item.isIn = true
            }
            Loader {
                sourceComponent: rangeHandleComponent
                onLoaded: item.isIn = false
            }
        }
    }
}
