import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    property var playbackController
    property var rangeModel
    property var projectActions

    function frameAtX(x) {
        if (!playbackController || playbackController.totalFrames <= 0
                || playbackController.fps <= 0)
            return 0
        var time = rangeModel.time_at_fraction(x / Math.max(1, timelineTrack.width))
        return Math.max(0, Math.min(playbackController.totalFrames - 1,
                                    Math.round(time * playbackController.fps)))
    }

    function frameToX(frame) {
        if (!rangeModel || playbackController.fps <= 0 || rangeModel.visibleDuration <= 0)
            return 0
        return (frame / playbackController.fps - rangeModel.visibleStart)
                / rangeModel.visibleDuration * timelineTrack.width
    }

    function tagMarkers() {
        var result = []
        var clips = playbackController.clips
        for (var i = 0; i < clips.length; ++i) {
            for (var j = 0; j < clips[i].tags.length; ++j)
                result.push({frame: clips[i].start + clips[i].tags[j]})
        }
        return result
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
        spacing: 5

        RowLayout {
            Layout.fillWidth: true
            Label { text: "Timeline"; color: "#e8edf4"; font.pixelSize: 12; font.weight: Font.DemiBold }
            Label {
                text: root.rangeModel ? root.formatTime(root.rangeModel.visibleStart)
                      + " — " + root.formatTime(root.rangeModel.visibleEnd) : ""
                color: "#929cab"
                font.pixelSize: 10
            }
            Item { Layout.fillWidth: true }
            ToolButton { text: "−"; enabled: root.rangeModel && root.rangeModel.visibleDuration < root.rangeModel.clipDuration; onClicked: root.rangeModel.zoom(0.5, 0.5) }
            ToolButton { text: "+"; enabled: root.rangeModel && root.rangeModel.clipDuration > 0; onClicked: root.rangeModel.zoom(2.0, 0.5) }
            ToolButton {
                objectName: "fitTimelineButton"
                text: "Fit Timeline"
                enabled: root.rangeModel && root.rangeModel.clipDuration > 0
                onClicked: root.rangeModel.fit_clip()
            }
            ToolButton {
                objectName: "fitClipButton"
                text: "Fit Clip"
                enabled: root.playbackController.selectedClipId !== ""
                onClicked: root.playbackController.fit_selected_clip()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 5
            ToolButton { objectName: "splitButton"; text: "Split"; enabled: root.playbackController.canSplitAtPlayhead; onClicked: root.playbackController.split_at_playhead() }
            ToolButton { objectName: "deleteClipButton"; text: "Delete Clip"; enabled: root.playbackController.clips.length > 1; onClicked: root.playbackController.delete_clip() }
            ToolButton {
                objectName: "exportClipButton"
                text: "Export Clip"
                enabled: root.playbackController.projectName !== "No Project"
                         && root.playbackController.activeMotion.path !== undefined
                onClicked: root.projectActions.openExportDialog()
            }
            ToolButton { objectName: "undoButton"; text: "Undo"; enabled: root.playbackController.canUndo; onClicked: root.playbackController.undo_edit() }
            ToolButton { objectName: "redoButton"; text: "Redo"; enabled: root.playbackController.canRedo; onClicked: root.playbackController.redo_edit() }
            Item { Layout.fillWidth: true }
            Label { text: "Selected: " + root.playbackController.selectedClipId; color: "#929cab"; font.pixelSize: 10 }
        }

        Item {
            id: clipLane
            objectName: "clipLane"
            Layout.fillWidth: true
            Layout.preferredHeight: 28
            clip: true

            Rectangle { anchors.fill: parent; radius: 6; color: "#11151b"; border.color: "#303844" }

            Repeater {
                model: root.playbackController.clips
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    objectName: "clipBlock" + (index + 1)
                    x: root.frameToX(modelData.start) + 1
                    y: 2
                    width: Math.max(2, root.frameToX(modelData.start + modelData.frameCount) - root.frameToX(modelData.start) - 2)
                    height: clipLane.height - 4
                    radius: 5
                    color: modelData.selected ? "#3973c7ae" : "#28333c"
                    border.color: modelData.selected ? "#73c7ae" : "#46515d"
                    border.width: modelData.selected ? 2 : 1
                    visible: x + width >= 0 && x <= clipLane.width
                    z: modelData.selected ? 2 : 1
                    Label {
                        anchors.fill: parent
                        anchors.margins: 4
                        text: modelData.name
                        color: "#e8edf4"
                        font.pixelSize: 10
                        elide: Text.ElideRight
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    MouseArea {
                        anchors.fill: parent
                        acceptedButtons: Qt.LeftButton
                        onPressed: function(mouse) {
                            root.playbackController.select_clip(modelData.id)
                            root.playbackController.seek_frame(root.frameAtX(parent.x + mouse.x))
                        }
                        onPositionChanged: function(mouse) {
                            if (pressedButtons & Qt.LeftButton)
                                root.playbackController.seek_frame(root.frameAtX(parent.x + mouse.x))
                        }
                    }
                }
            }
        }

        Item {
            id: timelineTrack
            objectName: "timelineTrack"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            Rectangle { anchors.fill: parent; color: "#11151b" }

            Rectangle {
                objectName: "activeTagRange"
                x: root.frameToX(root.playbackController.activeRangeStart)
                width: Math.max(0, root.frameToX(root.playbackController.activeRangeEnd) - x)
                y: 19
                height: Math.max(0, timelineTrack.height - y)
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
                        ctx.beginPath(); ctx.moveTo(x, 18); ctx.lineTo(x, height); ctx.stroke()
                        ctx.fillStyle = "#929cab"
                        ctx.fillText(root.formatTime(time), x, 12)
                    }
                }
            }

            Repeater {
                model: root.tagMarkers()
                delegate: Rectangle {
                    required property var modelData
                    x: root.frameToX(modelData.frame) - 1
                    y: 18
                    width: 2
                    height: timelineTrack.height - 18
                    color: "#73c7ae"
                    visible: x >= 0 && x <= timelineTrack.width
                    enabled: false
                }
            }

            Rectangle {
                objectName: "playheadMarker"
                visible: root.playbackController.totalFrames > 0
                x: root.frameToX(root.playbackController.currentFrame) - 1
                y: 0
                width: 2
                height: timelineTrack.height
                color: "#f3b56f"
                z: 4
            }

            Connections {
                target: root.rangeModel
                function onRangeChanged() { ruler.requestPaint() }
            }
            Connections {
                target: root.playbackController
                function onPlaybackStateChanged() { ruler.requestPaint() }
                function onEditStateChanged() { ruler.requestPaint() }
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
                        root.playbackController.seek_frame(root.frameAtX(mouse.x))
                }
                onPositionChanged: function(mouse) {
                    if (!(mouse.buttons & (Qt.LeftButton | Qt.MiddleButton)))
                        return
                    var dx = mouse.x - lastX
                    lastX = mouse.x
                    if (panning)
                        root.rangeModel.pan(-dx / Math.max(1, width))
                    else
                        root.playbackController.seek_frame(root.frameAtX(mouse.x))
                }
                onWheel: function(wheel) {
                    root.rangeModel.zoom(wheel.angleDelta.y > 0 ? 1.25 : 0.8,
                                         wheel.x / Math.max(1, width))
                }
            }
        }
    }
}
