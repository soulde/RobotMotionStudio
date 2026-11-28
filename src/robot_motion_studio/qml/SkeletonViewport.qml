import QtQuick
import QtQuick.Controls

Item {
    id: root
    signal retargetPointSelected(string humanJoint)
    signal retargetTransformEdited(string humanJoint, var transform)
    property var viewportModel
    property bool showGround: true
    property bool showSkeleton: true
    property bool showJointNames: false
    property bool showAxes: true
    property var visibleLayers: viewportModel && viewportModel.visibleLayers
                               ? viewportModel.visibleLayers : ["source"]
    property bool sideBySide: viewportModel && viewportModel.viewMode === "side_by_side" && visibleLayers.length > 1
    property real overlaySceneSpan: viewportModel && viewportModel.robotLayer
                                   ? Math.max(retargetMode ? 1 : viewportModel.sceneSpan,
                                              viewportModel.robotLayer.sceneSpan,
                                              viewportModel.scaledLayer ? viewportModel.scaledLayer.sceneSpan : 1)
                                   : (viewportModel ? viewportModel.sceneSpan : 1)
    property real cameraYaw: -0.65
    property real cameraPitch: 0.32
    property real cameraZoom: 1.0
    property real cameraPanX: 0
    property real cameraPanY: 0
    readonly property bool retargetMode: viewportModel && viewportModel.viewMode === "retarget"
    readonly property var scaledLayer: viewportModel ? viewportModel.scaledLayer : null
    readonly property int activeFrameIndex: retargetMode
                                            ? viewportModel.timelineFrame
                                            : (viewportModel ? viewportModel.frameIndex : -1)
    readonly property var selectedCorrespondence: {
        if (!viewportModel || !viewportModel.selectedHumanJoint)
            return null
        var points = viewportModel.correspondences || []
        for (var i = 0; i < points.length; ++i) {
            if (points[i].humanJoint === viewportModel.selectedHumanJoint)
                return points[i]
        }
        return null
    }
    property string gizmoDragMode: ""
    property var gizmoTransform: []
    property var gizmoBaseOrientation: []
    property var gizmoBaseOffset: []
    property int gizmoSourceFrame: -1
    property real gizmoLastX: 0
    property real gizmoLastY: 0
    property real gizmoLastAngle: 0

    onShowGroundChanged: requestAllPaint()
    onShowSkeletonChanged: requestAllPaint()
    onShowJointNamesChanged: requestAllPaint()
    onShowAxesChanged: requestAllPaint()
    onVisibleLayersChanged: {
        if (sourceCanvas.item)
            sourceCanvas.item.drawBackdrop = visibleLayers.indexOf("source") === 0
        if (scaledCanvas.item)
            scaledCanvas.item.drawBackdrop = visibleLayers.indexOf("scaled") === 0
        if (robotCanvas.item)
            robotCanvas.item.drawBackdrop = visibleLayers.indexOf("robot") === 0
        requestAllPaint()
    }

    function resetCamera() {
        cameraYaw = -0.65
        cameraPitch = 0.32
        cameraZoom = 1.0
        cameraPanX = 0
        cameraPanY = 0
        requestAllPaint()
    }

    function requestAllPaint() {
        if (sourceCanvas.item) sourceCanvas.item.requestPaint()
        if (scaledCanvas.item) scaledCanvas.item.requestPaint()
        if (robotCanvas.item) robotCanvas.item.requestPaint()
        if (retargetMode) retargetOverlay.requestPaint()
    }

    function rotateVector(vector, quaternion) {
        if (!quaternion || quaternion.length !== 4)
            return vector
        var qv = [quaternion[0], quaternion[1], quaternion[2]]
        var cross = [qv[1] * vector[2] - qv[2] * vector[1],
                     qv[2] * vector[0] - qv[0] * vector[2],
                     qv[0] * vector[1] - qv[1] * vector[0]]
        var twice = [2 * cross[0], 2 * cross[1], 2 * cross[2]]
        var second = [qv[1] * twice[2] - qv[2] * twice[1],
                      qv[2] * twice[0] - qv[0] * twice[2],
                      qv[0] * twice[1] - qv[1] * twice[0]]
        return [vector[0] + quaternion[3] * twice[0] + second[0],
                vector[1] + quaternion[3] * twice[1] + second[1],
                vector[2] + quaternion[3] * twice[2] + second[2]]
    }

    function multiplyQuaternion(a, b) {
        return [a[3] * b[0] + a[0] * b[3] + a[1] * b[2] - a[2] * b[1],
                a[3] * b[1] - a[0] * b[2] + a[1] * b[3] + a[2] * b[0],
                a[3] * b[2] + a[0] * b[1] - a[1] * b[0] + a[2] * b[3],
                a[3] * b[3] - a[0] * b[0] - a[1] * b[1] - a[2] * b[2]]
    }

    function retargetPoint(correspondence) {
        var positions = scaledLayer ? scaledLayer.jointPositions : []
        return positions && correspondence.sourceIndex < positions.length
                ? positions[correspondence.sourceIndex] : null
    }

    function projectRetargetPoint(point) {
        if (!point)
            return [0, 0]
        var cy = Math.cos(cameraYaw)
        var sy = Math.sin(cameraYaw)
        var cp = Math.cos(cameraPitch)
        var sp = Math.sin(cameraPitch)
        var right = point[0] * cy + point[2] * sy
        var depth = -point[0] * sy + point[2] * cy
        var up = point[1] * cp - depth * sp
        var span = Math.max(1, overlaySceneSpan)
        var scale = Math.min(width, height) * 0.82 / span * cameraZoom
        return [width / 2 + cameraPanX + right * scale,
                height / 2 + cameraPanY - up * scale]
    }

    function gizmoWorldAxis(axis) {
        var correspondence = selectedCorrespondence
        if (!correspondence || !scaledLayer)
            return [0, 0, 0]
        var orientations = scaledLayer.jointOrientations || []
        var base = correspondence.sourceIndex < orientations.length
                    ? orientations[correspondence.sourceIndex] : [0, 0, 0, 1]
        if (gizmoTransform.length === 2 && gizmoBaseOrientation.length === 4 &&
                gizmoBaseOffset.length === 4) {
            var inverseBaseOffset = [-gizmoBaseOffset[0], -gizmoBaseOffset[1],
                                     -gizmoBaseOffset[2], gizmoBaseOffset[3]]
            var currentDelta = multiplyQuaternion(inverseBaseOffset, gizmoTransform[1])
            base = multiplyQuaternion(gizmoBaseOrientation, currentDelta)
        }
        var vector = axis === 0 ? [1, 0, 0] : axis === 1 ? [0, 1, 0] : [0, 0, 1]
        // Scaled FK orientations already include the configured local offset rotation.
        return rotateVector(vector, base)
    }

    function gizmoRingPoint(axis, origin, angle, radius) {
        var first = gizmoWorldAxis((axis + 1) % 3)
        var second = gizmoWorldAxis((axis + 2) % 3)
        var cosine = Math.cos(angle) * radius
        var sine = Math.sin(angle) * radius
        return [origin[0] + first[0] * cosine + second[0] * sine,
                origin[1] + first[1] * cosine + second[1] * sine,
                origin[2] + first[2] * cosine + second[2] * sine]
    }

    function closestGizmoRing(x, y, axis, origin, radius) {
        var bestDistance = Number.POSITIVE_INFINITY
        var bestAngle = 0
        for (var step = 0; step < 96; ++step) {
            var angle = step * Math.PI * 2 / 96
            var projected = projectRetargetPoint(gizmoRingPoint(axis, origin, angle, radius))
            var distance = Math.sqrt(Math.pow(x - projected[0], 2) + Math.pow(y - projected[1], 2))
            if (distance < bestDistance) {
                bestDistance = distance
                bestAngle = angle
            }
        }
        return {distance: bestDistance, angle: bestAngle}
    }

    function publishGizmoTransform() {
        if (selectedCorrespondence && gizmoTransform.length === 2)
            retargetTransformEdited(selectedCorrespondence.humanJoint, gizmoTransform)
    }

    Component {
        id: skeletonCanvasComponent
        Canvas {
        id: canvas
        anchors.fill: parent
        antialiasing: true
        property var viewportModel
        property bool drawBackdrop: true
        readonly property bool scaledRetargetLayer:
            root.retargetMode && viewportModel === root.viewportModel.scaledLayer
        readonly property bool robotRetargetLayer:
            root.retargetMode && viewportModel === root.viewportModel.robotLayer
        property color boneColor: scaledRetargetLayer ? "#d99a43"
                                  : robotRetargetLayer ? "#9578bd" : "#73c7ae"
        property color jointColor: scaledRetargetLayer ? "#f3c77e"
                                   : robotRetargetLayer ? "#cab8e4" : "#d8f4e9"
        property color rootJointColor: scaledRetargetLayer ? "#ffd98a"
                                       : robotRetargetLayer ? "#e3d8f2" : "#f3b56f"
        property real cameraFill: 0.82
        property real axisCellCount: 1
        property real rootJointRadius: 2.8
        property real jointRadius: 1.8
        property real rootTetherWidth: 2
        property real rootTetherDashLength: 4
        property var rootTetherStart: [0.0, 0.0, 0.0]
        property var rootTetherEnd: {
            var points = viewportModel ? viewportModel.jointPositions : []
            return points.length > 0 ? points[0] : [0.0, 0.0, 0.0]
        }
        readonly property var solidBoneEdges: {
            var parents = viewportModel ? viewportModel.jointParents : []
            var edges = []
            for (var joint = 1; joint < parents.length; ++joint) {
                if (parents[joint] >= 0)
                    edges.push([parents[joint], joint])
            }
            return edges
        }

        function projected(point, center, scale) {
            var x = point[0] - center[0]
            var y = point[1] - center[1]
            var z = point[2] - center[2]
            var cy = Math.cos(root.cameraYaw)
            var sy = Math.sin(root.cameraYaw)
            var cp = Math.cos(root.cameraPitch)
            var sp = Math.sin(root.cameraPitch)
            var right = x * cy + z * sy
            var depth = -x * sy + z * cy
            var up = y * cp - depth * sp
            return [width / 2 + root.cameraPanX + right * scale, height / 2 + root.cameraPanY - up * scale]
        }

        onPaint: {
            var ctx = getContext("2d")
            ctx.reset()
            ctx.clearRect(0, 0, width, height)
            if (drawBackdrop) {
                ctx.fillStyle = "#0c0f13"
                ctx.fillRect(0, 0, width, height)
            }

            var points = viewportModel ? viewportModel.jointPositions : []
            var parents = viewportModel ? viewportModel.jointParents : []
            var names = viewportModel ? viewportModel.jointNames : []
            var center = [0, 0, 0]
            if (viewportModel && viewportModel.followRoot && points.length > 0)
                center = points[0]

            var span = viewportModel
                       ? (root.viewportModel.viewMode === "overlay" || root.viewportModel.viewMode === "retarget"
                          ? root.overlaySceneSpan : viewportModel.sceneSpan)
                       : 1
            var scale = Math.min(width, height) * cameraFill / span * root.cameraZoom
            var gridStep = Math.max(span / 8, 0.1)

            if (drawBackdrop && root.showGround) {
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

            if (drawBackdrop && root.showAxes) {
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
                var tetherStart = projected(rootTetherStart, center, scale)
                var tetherEnd = projected(rootTetherEnd, center, scale)
                ctx.beginPath()
                ctx.lineWidth = rootTetherWidth
                ctx.strokeStyle = "#687685"
                ctx.setLineDash([rootTetherDashLength, rootTetherDashLength])
                ctx.moveTo(tetherStart[0], tetherStart[1])
                ctx.lineTo(tetherEnd[0], tetherEnd[1])
                ctx.stroke()
                ctx.setLineDash([])
            }

            if (root.showSkeleton && points.length > 0) {
                ctx.lineWidth = 2.5
                ctx.strokeStyle = boneColor
                ctx.beginPath()
                var edges = solidBoneEdges
                for (var edgeIndex = 0; edgeIndex < edges.length; ++edgeIndex) {
                    var edge = edges[edgeIndex]
                    var from = projected(points[edge[0]], center, scale)
                    var to = projected(points[edge[1]], center, scale)
                    ctx.moveTo(from[0], from[1])
                    ctx.lineTo(to[0], to[1])
                }
                ctx.stroke()

                for (var joint = 0; joint < points.length; ++joint) {
                    var point = projected(points[joint], center, scale)
                    ctx.beginPath()
                    ctx.fillStyle = joint === 0 ? rootJointColor : jointColor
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
            target: canvas.viewportModel
            ignoreUnknownSignals: true
            function onFrameChanged() { canvas.requestPaint() }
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
                    root.cameraPanX += dx
                    root.cameraPanY += dy
                } else {
                    root.cameraYaw += dx * 0.009
                    root.cameraPitch = Math.max(-1.25, Math.min(1.25, root.cameraPitch + dy * 0.008))
                }
                root.requestAllPaint()
            }
            onWheel: function(wheel) {
                root.cameraZoom = Math.max(0.15, Math.min(8.0,
                    root.cameraZoom * (wheel.angleDelta.y > 0 ? 1.12 : 0.89)))
                root.requestAllPaint()
            }
        }
    }
    }

    Loader {
        id: sourceCanvas
        objectName: "sourceSkeletonCanvasLoader"
        property var layerModel: root.viewportModel
        active: root.visibleLayers.indexOf("source") >= 0
        x: 0
        y: 0
        width: root.sideBySide ? root.width / 2 : root.width
        height: root.height
        sourceComponent: skeletonCanvasComponent
        onLoaded: {
            item.viewportModel = layerModel
            item.objectName = "skeletonCanvas"
            item.drawBackdrop = root.visibleLayers.indexOf("source") === 0
        }
        onLayerModelChanged: if (item) item.viewportModel = layerModel
    }

    Canvas {
        id: retargetOverlay
        objectName: "retargetManipulatorCanvas"
        anchors.fill: parent
        visible: root.retargetMode
        z: 5
        antialiasing: true
        property color sourceMarkerColor: "#f1b75a"
        property color robotMarkerColor: "#aa8bcf"
        property color selectedSourceMarkerColor: "#fff0c2"
        property color selectedRobotMarkerColor: "#f4eaff"
        onPaint: {
            var ctx = getContext("2d")
            ctx.clearRect(0, 0, width, height)
            if (!root.viewportModel || !root.scaledLayer)
                return
            var correspondences = root.viewportModel.correspondences || []
            var sourcePositions = root.scaledLayer.jointPositions || []
            var robotPositions = root.viewportModel.robotLayer.jointPositions || []
            var selectedName = root.viewportModel.selectedHumanJoint
            for (var i = 0; i < correspondences.length; ++i) {
                var item = correspondences[i]
                var selected = item.humanJoint === selectedName
                var sourcePosition = root.retargetPoint(item)
                if (sourcePosition) {
                    var sourcePoint = root.projectRetargetPoint(sourcePosition)
                    ctx.beginPath()
                    ctx.fillStyle = selected ? selectedSourceMarkerColor : sourceMarkerColor
                    ctx.arc(sourcePoint[0], sourcePoint[1], selected ? 6 : 4, 0, Math.PI * 2)
                    ctx.fill()
                    if (selected) {
                        ctx.strokeStyle = selectedSourceMarkerColor
                        ctx.lineWidth = 1
                        ctx.beginPath()
                        ctx.arc(sourcePoint[0], sourcePoint[1], 11, 0, Math.PI * 2)
                        ctx.stroke()
                    }
                }
                var robotIndices = [item.translationRobotIndex, item.rotationRobotIndex]
                for (var r = 0; r < robotIndices.length; ++r) {
                    var robotIndex = robotIndices[r]
                    if (robotIndex < 0 || robotIndex >= robotPositions.length ||
                            (r === 1 && robotIndex === robotIndices[0]))
                        continue
                    var robotPoint = root.projectRetargetPoint(robotPositions[robotIndex])
                    ctx.beginPath()
                    ctx.fillStyle = selected ? selectedRobotMarkerColor : robotMarkerColor
                    ctx.arc(robotPoint[0], robotPoint[1], selected ? 5 : 3.5, 0, Math.PI * 2)
                    ctx.fill()
                }
            }
            var selected = root.selectedCorrespondence
            var transform = root.gizmoTransform.length === 2
                            ? root.gizmoTransform : root.viewportModel.selectedTransform
            if (!selected || !transform || transform.length !== 2 || sourcePositions.length <= selected.sourceIndex)
                return
            var pivot = root.projectRetargetPoint(sourcePositions[selected.sourceIndex])
            var worldPivot = sourcePositions[selected.sourceIndex]
            var axisColors = ["#e67669", "#78c99e", "#6d9fe8"]
            var axisLength = Math.max(0.15, root.overlaySceneSpan * 0.14)
            for (var axis = 0; axis < 3; ++axis) {
                var direction = root.gizmoWorldAxis(axis)
                var tipWorld = [worldPivot[0] + direction[0] * axisLength,
                                worldPivot[1] + direction[1] * axisLength,
                                worldPivot[2] + direction[2] * axisLength]
                var tip = root.projectRetargetPoint(tipWorld)
                ctx.beginPath()
                ctx.strokeStyle = axisColors[axis]
                ctx.lineWidth = 3
                ctx.moveTo(pivot[0], pivot[1])
                ctx.lineTo(tip[0], tip[1])
                ctx.stroke()
                ctx.beginPath()
                ctx.fillStyle = axisColors[axis]
                ctx.arc(tip[0], tip[1], 4, 0, Math.PI * 2)
                ctx.fill()
            }
            for (var ring = 0; ring < 3; ++ring) {
                var radius = axisLength * (0.42 + ring * 0.13)
                ctx.beginPath()
                ctx.strokeStyle = axisColors[ring]
                ctx.globalAlpha = 0.7
                ctx.lineWidth = 1.5
                for (var step = 0; step <= 96; ++step) {
                    var angle = step * Math.PI * 2 / 96
                    var ringPoint = root.projectRetargetPoint(
                        root.gizmoRingPoint(ring, worldPivot, angle, radius))
                    if (step === 0)
                        ctx.moveTo(ringPoint[0], ringPoint[1])
                    else
                        ctx.lineTo(ringPoint[0], ringPoint[1])
                }
                ctx.stroke()
            }
            ctx.globalAlpha = 1
        }
        Connections {
            target: root.viewportModel
            ignoreUnknownSignals: true
            function onFrameChanged() {
                if (root.gizmoDragMode === "" &&
                        root.gizmoSourceFrame !== root.activeFrameIndex) {
                    root.gizmoTransform = []
                    root.gizmoBaseOrientation = []
                    root.gizmoBaseOffset = []
                    root.gizmoSourceFrame = root.activeFrameIndex
                }
                retargetOverlay.requestPaint()
            }
            function onRetargetResultChanged() {
                if (root.gizmoDragMode === "") {
                    root.gizmoTransform = []
                    root.gizmoBaseOrientation = []
                    root.gizmoBaseOffset = []
                }
                retargetOverlay.requestPaint()
            }
        }
    }

    MouseArea {
        id: retargetMouseArea
        objectName: "retargetManipulatorMouseArea"
        anchors.fill: parent
        z: 6
        enabled: root.retargetMode
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        property bool panning: false

        function distance(a, b) {
            return Math.sqrt(Math.pow(a[0] - b[0], 2) + Math.pow(a[1] - b[1], 2))
        }

        function hitCorrespondence(x, y) {
            var points = root.viewportModel.correspondences || []
            var best = null
            var bestDistance = 14
            for (var i = 0; i < points.length; ++i) {
                var point = root.projectRetargetPoint(root.retargetPoint(points[i]))
                var current = distance([x, y], point)
                if (current < bestDistance) {
                    best = points[i]
                    bestDistance = current
                }
            }
            return best
        }

        onPressed: function(mouse) {
            root.gizmoTransform = root.viewportModel.selectedTransform || []
            var selectedAtPress = root.selectedCorrespondence
            var orientationsAtPress = root.scaledLayer ? root.scaledLayer.jointOrientations : []
            root.gizmoBaseOrientation = selectedAtPress &&
                    selectedAtPress.sourceIndex < orientationsAtPress.length
                    ? orientationsAtPress[selectedAtPress.sourceIndex] : []
            root.gizmoBaseOffset = root.gizmoTransform.length === 2
                    ? root.gizmoTransform[1] : []
            root.gizmoSourceFrame = root.activeFrameIndex
            root.gizmoLastX = mouse.x
            root.gizmoLastY = mouse.y
            if (mouse.button === Qt.RightButton) {
                panning = true
                return
            }
            var selected = root.selectedCorrespondence
            if (selected && root.gizmoTransform.length === 2) {
                var worldPoint = root.retargetPoint(selected)
                var pivot = root.projectRetargetPoint(worldPoint)
                var axisLength = Math.max(0.15, root.overlaySceneSpan * 0.14)
                for (var axis = 0; axis < 3; ++axis) {
                    var direction = root.gizmoWorldAxis(axis)
                    var tip = root.projectRetargetPoint([
                        worldPoint[0] + direction[0] * axisLength,
                        worldPoint[1] + direction[1] * axisLength,
                        worldPoint[2] + direction[2] * axisLength])
                    if (distance([mouse.x, mouse.y], tip) < 12) {
                        root.gizmoDragMode = "translate" + axis
                        return
                    }
                }
                var ringHit = {distance: 9, axis: -1, angle: 0}
                for (var ringAxis = 0; ringAxis < 3; ++ringAxis) {
                    for (var ringIndex = 0; ringIndex < 3; ++ringIndex) {
                        var ringRadius = axisLength * (0.42 + ringIndex * 0.13)
                        var candidate = root.closestGizmoRing(
                            mouse.x, mouse.y, ringAxis, worldPoint, ringRadius)
                        if (candidate.distance < ringHit.distance) {
                            ringHit = {distance: candidate.distance, axis: ringAxis,
                                       angle: candidate.angle}
                        }
                    }
                }
                if (ringHit.axis >= 0) {
                    root.gizmoDragMode = "rotate" + ringHit.axis
                    root.gizmoLastAngle = ringHit.angle
                    return
                }
            }
            var hit = hitCorrespondence(mouse.x, mouse.y)
            if (hit) {
                root.viewportModel.select_correspondence(hit.humanJoint)
                root.retargetPointSelected(hit.humanJoint)
                retargetOverlay.requestPaint()
                return
            }
            root.gizmoDragMode = "camera"
        }

        onPositionChanged: function(mouse) {
            if (!(mouse.buttons & (Qt.LeftButton | Qt.RightButton)))
                return
            var dx = mouse.x - root.gizmoLastX
            var dy = mouse.y - root.gizmoLastY
            if (panning || mouse.buttons & Qt.RightButton) {
                root.cameraPanX += dx
                root.cameraPanY += dy
            } else if (root.gizmoDragMode.indexOf("translate") === 0 && root.gizmoTransform.length === 2) {
                var selected = root.selectedCorrespondence
                var worldPoint = root.retargetPoint(selected)
                var pivot = root.projectRetargetPoint(worldPoint)
                var axis = Number(root.gizmoDragMode.slice(-1))
                var direction = root.gizmoWorldAxis(axis)
                var length = Math.max(0.15, root.overlaySceneSpan * 0.14)
                var tip = root.projectRetargetPoint([
                    worldPoint[0] + direction[0] * length,
                    worldPoint[1] + direction[1] * length,
                    worldPoint[2] + direction[2] * length])
                var sx = tip[0] - pivot[0]
                var sy = tip[1] - pivot[1]
                var denominator = sx * sx + sy * sy
                if (denominator > 0.001) {
                    var amount = (dx * sx + dy * sy) / denominator * length
                    var translation = root.gizmoTransform[0].slice(0)
                    translation[axis] += amount
                    root.gizmoTransform = [translation, root.gizmoTransform[1]]
                    root.publishGizmoTransform()
                }
            } else if (root.gizmoDragMode.indexOf("rotate") === 0 && root.gizmoTransform.length === 2) {
                var axis = Number(root.gizmoDragMode.slice(-1))
                var selected = root.selectedCorrespondence
                var worldPoint = root.retargetPoint(selected)
                var length = Math.max(0.15, root.overlaySceneSpan * 0.14)
                var ringRadius = length * (0.42 + axis * 0.13)
                var ringHit = root.closestGizmoRing(
                    mouse.x, mouse.y, axis, worldPoint, ringRadius)
                var angle = ringHit.angle
                var deltaAngle = angle - root.gizmoLastAngle
                if (deltaAngle > Math.PI) deltaAngle -= Math.PI * 2
                if (deltaAngle < -Math.PI) deltaAngle += Math.PI * 2
                var sine = Math.sin(deltaAngle / 2)
                var axisVector = axis === 0 ? [1, 0, 0] : axis === 1 ? [0, 1, 0] : [0, 0, 1]
                var delta = [axisVector[0] * sine, axisVector[1] * sine,
                             axisVector[2] * sine, Math.cos(deltaAngle / 2)]
                var rotation = root.multiplyQuaternion(root.gizmoTransform[1], delta)
                var norm = Math.sqrt(rotation[0] * rotation[0] + rotation[1] * rotation[1] +
                                     rotation[2] * rotation[2] + rotation[3] * rotation[3])
                root.gizmoTransform = [root.gizmoTransform[0],
                    [rotation[0] / norm, rotation[1] / norm, rotation[2] / norm, rotation[3] / norm]]
                root.gizmoLastAngle = angle
                root.publishGizmoTransform()
            } else if (root.gizmoDragMode === "camera") {
                root.cameraYaw += dx * 0.009
                root.cameraPitch = Math.max(-1.25, Math.min(1.25, root.cameraPitch + dy * 0.008))
            }
            root.gizmoLastX = mouse.x
            root.gizmoLastY = mouse.y
            root.requestAllPaint()
        }

        onReleased: {
            root.gizmoDragMode = ""
            panning = false
        }
        onWheel: function(wheel) {
            root.cameraZoom = Math.max(0.15, Math.min(8.0,
                root.cameraZoom * (wheel.angleDelta.y > 0 ? 1.12 : 0.89)))
            root.requestAllPaint()
        }
    }

    Connections {
        target: root.viewportModel
        ignoreUnknownSignals: true
        function onCameraReset() { root.resetCamera() }
        function onFollowRootChanged() { root.requestAllPaint() }
    }
    Loader {
        id: scaledCanvas
        objectName: "scaledSkeletonCanvasLoader"
        property var layerModel: root.viewportModel ? root.viewportModel.scaledLayer : null
        active: root.visibleLayers.indexOf("scaled") >= 0
        x: 0
        y: 0
        width: root.width
        height: root.height
        sourceComponent: skeletonCanvasComponent
        onLoaded: {
            item.viewportModel = layerModel
            item.objectName = "scaledSkeletonCanvas"
            item.drawBackdrop = root.visibleLayers.indexOf("scaled") === 0
        }
        onLayerModelChanged: if (item) item.viewportModel = layerModel
    }
    Loader {
        id: robotCanvas
        objectName: "robotSkeletonCanvasLoader"
        property var layerModel: root.viewportModel ? root.viewportModel.robotLayer : null
        active: root.visibleLayers.indexOf("robot") >= 0
        x: root.sideBySide ? root.width / 2 : 0
        y: 0
        width: root.sideBySide ? root.width / 2 : root.width
        height: root.height
        sourceComponent: skeletonCanvasComponent
        onLoaded: {
            item.viewportModel = layerModel
            item.objectName = "robotSkeletonCanvas"
            item.drawBackdrop = root.visibleLayers.indexOf("robot") === 0
        }
        onLayerModelChanged: if (item) item.viewportModel = layerModel
    }

    CheckBox {
        id: groundToggle
        visible: !root.retargetMode
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.margins: 10
        text: "Ground"
        checked: root.showGround
        onToggled: root.showGround = checked
    }
    CheckBox {
        visible: !root.retargetMode
        anchors.left: groundToggle.right
        anchors.top: parent.top
        text: "Skeleton"
        checked: root.showSkeleton
        onToggled: root.showSkeleton = checked
    }
    CheckBox {
        visible: !root.retargetMode
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        anchors.leftMargin: 8
        anchors.bottomMargin: 4
        text: "Joint names"
        checked: root.showJointNames
        onToggled: root.showJointNames = checked
    }
    CheckBox {
        visible: !root.retargetMode
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        anchors.leftMargin: 145
        anchors.bottomMargin: 4
        text: "World axis"
        checked: root.showAxes
        onToggled: root.showAxes = checked
    }
}
