import QtQuick
import QtQuick.Controls

Item {
    id: root
    property var viewportModel
    property bool showGround: true
    property bool showSkeleton: true
    property bool showJointNames: false
    property bool showAxes: true

    onShowGroundChanged: canvas.requestPaint()
    onShowSkeletonChanged: canvas.requestPaint()
    onShowJointNamesChanged: canvas.requestPaint()
    onShowAxesChanged: canvas.requestPaint()

    function resetCamera() {
        canvas.yaw = -0.65
        canvas.pitch = 0.32
        canvas.zoomFactor = 1.0
        canvas.panX = 0
        canvas.panY = 0
        canvas.requestPaint()
    }

    Canvas {
        id: canvas
        objectName: "skeletonCanvas"
        anchors.fill: parent
        antialiasing: true
        property real yaw: -0.65
        property real pitch: 0.32
        property real zoomFactor: 1.0
        property real panX: 0
        property real panY: 0
        property real cameraFill: 0.82
        property real axisCellCount: 1
        property real rootJointRadius: 2.8
        property real jointRadius: 1.8
        property real rootTetherWidth: 1
        property real rootTetherDashLength: 4
        property int rootTetherBoneIndex: {
            var parents = viewportModel ? viewportModel.jointParents : []
            for (var joint = 1; joint < parents.length; ++joint) {
                if (parents[joint] === 0)
                    return joint
            }
            return -1
        }

        function projected(point, center, scale) {
            var x = point[0] - center[0]
            var y = point[1] - center[1]
            var z = point[2] - center[2]
            var cy = Math.cos(yaw)
            var sy = Math.sin(yaw)
            var cp = Math.cos(pitch)
            var sp = Math.sin(pitch)
            var right = x * cy + z * sy
            var depth = -x * sy + z * cy
            var up = y * cp - depth * sp
            return [width / 2 + panX + right * scale, height / 2 + panY - up * scale]
        }

        onPaint: {
            var ctx = getContext("2d")
            ctx.reset()
            ctx.clearRect(0, 0, width, height)
            ctx.fillStyle = "#0c0f13"
            ctx.fillRect(0, 0, width, height)

            var points = viewportModel ? viewportModel.jointPositions : []
            var parents = viewportModel ? viewportModel.jointParents : []
            var names = viewportModel ? viewportModel.jointNames : []
            var center = [0, 0, 0]
            if (viewportModel && viewportModel.followRoot && points.length > 0)
                center = points[0]

            var span = viewportModel ? viewportModel.sceneSpan : 1
            var scale = Math.min(width, height) * cameraFill / span * zoomFactor
            var gridStep = Math.max(span / 8, 0.1)

            if (root.showGround) {
                var gridRadius = span * 1.6
                ctx.lineWidth = 1
                ctx.strokeStyle = "#202832"
                ctx.beginPath()
                for (var gx = -gridRadius; gx <= gridRadius + gridStep / 2; gx += gridStep) {
                    var gx0 = projected([center[0] + gx, 0, center[2] - gridRadius], center, scale)
                    var gx1 = projected([center[0] + gx, 0, center[2] + gridRadius], center, scale)
                    ctx.moveTo(gx0[0], gx0[1])
                    ctx.lineTo(gx1[0], gx1[1])
                    var gz0 = projected([center[0] - gridRadius, 0, center[2] + gx], center, scale)
                    var gz1 = projected([center[0] + gridRadius, 0, center[2] + gx], center, scale)
                    ctx.moveTo(gz0[0], gz0[1])
                    ctx.lineTo(gz1[0], gz1[1])
                }
                ctx.stroke()
            }

            if (root.showAxes) {
                var axisLength = gridStep * axisCellCount
                var origin = projected([0, 0, 0], center, scale)
                var axisPoints = [
                    [axisLength, 0, 0],
                    [0, axisLength, 0],
                    [0, 0, axisLength]
                ]
                var axisColors = ["#e67669", "#78c99e", "#6d9fe8"]
                var axisNames = ["X", "Y", "Z"]
                for (var a = 0; a < 3; ++a) {
                    var endpoint = projected(axisPoints[a], center, scale)
                    ctx.beginPath()
                    ctx.lineWidth = 2
                    ctx.strokeStyle = axisColors[a]
                    ctx.moveTo(origin[0], origin[1])
                    ctx.lineTo(endpoint[0], endpoint[1])
                    ctx.stroke()
                    ctx.fillStyle = axisColors[a]
                    ctx.font = "11px sans-serif"
                    ctx.fillText(axisNames[a], endpoint[0] + 4, endpoint[1] - 4)
                }
            }

            if (root.showSkeleton && points.length > 0) {
                var tetherIndex = rootTetherBoneIndex
                if (tetherIndex > 0 && tetherIndex < points.length) {
                    var tetherParent = parents[tetherIndex]
                    var tetherStart = projected(points[tetherParent], center, scale)
                    var tetherEnd = projected(points[tetherIndex], center, scale)
                    ctx.beginPath()
                    ctx.lineWidth = rootTetherWidth
                    ctx.strokeStyle = "#687685"
                    ctx.setLineDash([rootTetherDashLength, rootTetherDashLength])
                    ctx.moveTo(tetherStart[0], tetherStart[1])
                    ctx.lineTo(tetherEnd[0], tetherEnd[1])
                    ctx.stroke()
                    ctx.setLineDash([])
                }
            }

            if (root.showSkeleton && points.length > 0) {
                ctx.lineWidth = 2.5
                ctx.strokeStyle = "#73c7ae"
                ctx.beginPath()
                for (var bone = 0; bone < points.length; ++bone) {
                    var parent = parents[bone]
                    if (parent < 0 || bone === rootTetherBoneIndex)
                        continue
                    var from = projected(points[parent], center, scale)
                    var to = projected(points[bone], center, scale)
                    ctx.moveTo(from[0], from[1])
                    ctx.lineTo(to[0], to[1])
                }
                ctx.stroke()

                for (var joint = 0; joint < points.length; ++joint) {
                    var point = projected(points[joint], center, scale)
                    ctx.beginPath()
                    ctx.fillStyle = joint === 0 ? "#f3b56f" : "#d8f4e9"
                    ctx.arc(point[0], point[1], joint === 0 ? rootJointRadius : jointRadius, 0, Math.PI * 2)
                    ctx.fill()
                    if (root.showJointNames && names[joint]) {
                        ctx.fillStyle = "#b6c0cd"
                        ctx.font = "10px sans-serif"
                        ctx.fillText(names[joint], point[0] + 6, point[1] - 5)
                    }
                }
            }
        }

        Connections {
            target: root.viewportModel
            function onFrameChanged() { canvas.requestPaint() }
            function onCameraReset() { root.resetCamera() }
            function onFollowRootChanged() { canvas.requestPaint() }
        }

        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            property real lastX: 0
            property real lastY: 0
            onPressed: function(mouse) {
                lastX = mouse.x
                lastY = mouse.y
            }
            onPositionChanged: function(mouse) {
                if (!(mouse.buttons & (Qt.LeftButton | Qt.RightButton)))
                    return
                var dx = mouse.x - lastX
                var dy = mouse.y - lastY
                lastX = mouse.x
                lastY = mouse.y
                if (mouse.buttons & Qt.RightButton) {
                    canvas.panX += dx
                    canvas.panY += dy
                } else {
                    canvas.yaw += dx * 0.009
                    canvas.pitch = Math.max(-1.25, Math.min(1.25, canvas.pitch + dy * 0.008))
                }
                canvas.requestPaint()
            }
            onWheel: function(wheel) {
                canvas.zoomFactor = Math.max(0.15, Math.min(8.0,
                    canvas.zoomFactor * (wheel.angleDelta.y > 0 ? 1.12 : 0.89)))
                canvas.requestPaint()
            }
        }
    }

    CheckBox {
        id: groundToggle
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.margins: 10
        text: "Ground"
        checked: root.showGround
        onToggled: root.showGround = checked
    }
    CheckBox {
        anchors.left: groundToggle.right
        anchors.top: parent.top
        text: "Skeleton"
        checked: root.showSkeleton
        onToggled: root.showSkeleton = checked
    }
    CheckBox {
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        anchors.leftMargin: 8
        anchors.bottomMargin: 4
        text: "Joint names"
        checked: root.showJointNames
        onToggled: root.showJointNames = checked
    }
    CheckBox {
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        anchors.leftMargin: 145
        anchors.bottomMargin: 4
        text: "World axis"
        checked: root.showAxes
        onToggled: root.showAxes = checked
    }
}
