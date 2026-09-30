import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    property var playbackController
    property var rangeModel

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
            ToolButton { text: "Fit"; enabled: root.rangeModel && root.rangeModel.clipDuration > 0; onClicked: root.rangeModel.fit_clip() }
        }

        Item {
            id: track
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true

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
        }
    }
}
