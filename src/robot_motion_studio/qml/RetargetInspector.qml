import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

Rectangle {
    id: root
    objectName: "retargetInspector"
    required property var controller
    color: "#171b22"
    border.color: "#292f39"

    readonly property var service: controller.retargetService
    readonly property var viewportModel: controller.retargetViewport
    readonly property var config: service.config || ({})
    readonly property var solver: config.retargeter || ({})
    readonly property var scaler: config.scaler || ({})
    readonly property var matchTable: solver.ik_match_table || ({})
    readonly property string selectedJoint: viewportModel.selectedHumanJoint || ""
    readonly property var selectedOffset: viewportModel.selectedTransform || []

    function setValue(path, value) {
        controller.set_retarget_config_value(path, value)
    }

    function localFilePath(urlValue) {
        var value = String(urlValue)
        var match = /^file:\/\/(?:localhost)?(\/.*)$/i.exec(value)
        return match ? decodeURIComponent(match[1]) : value
    }

    function setOffsetComponent(group, index, value) {
        if (!root.selectedJoint || root.selectedOffset.length !== 2)
            return
        var translation = root.selectedOffset[0].slice(0)
        var rotation = root.selectedOffset[1].slice(0)
        if (group === 0)
            translation[index] = value
        else
            rotation[index] = value
        setValue("scaler.human_joint_offsets." + root.selectedJoint, [translation, rotation])
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 14
        spacing: 8

        RowLayout {
            Layout.fillWidth: true
            Label { text: "Robot"; color: "#c1cad6" }
            ComboBox {
                objectName: "retargetTargetCombo"
                Layout.fillWidth: true
                model: root.service.targetNames
                currentIndex: Math.max(0, root.service.targetNames.indexOf(root.service.target))
                enabled: root.service.available && !root.service.catalogLoading
                onActivated: root.controller.set_retarget_target(currentText)
            }
            ToolButton {
                objectName: "importRobotPackageButton"
                text: "Import"
                enabled: root.controller.projectName !== "No Project"
                ToolTip.text: "Import a soma-chocolate-style robot subpackage into this project"
                onClicked: packageDialog.open()
            }
            ToolButton {
                objectName: "reloadRetargetTargetsButton"
                text: "↻"
                enabled: root.service.available && !root.service.catalogLoading
                onClicked: root.service.refresh_targets()
            }
            Button {
                objectName: "saveRetargetConfigButton"
                text: "Save Config"
                enabled: root.service.available
                onClicked: configDialog.open()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Label {
                objectName: "retargetStatusLabel"
                Layout.fillWidth: true
                text: root.service.busy
                      ? (root.service.activeOperation === "preview"
                         ? "Loading Clip preview…"
                         : root.service.activeOperation === "retarget_clip"
                           ? "Retargeting selected Clip…"
                           : "Fitting current frame…")
                      : root.service.status
                color: root.service.status === "failed" ? "#ef8b82" : "#929cab"
                elide: Text.ElideRight
            }
            Button {
                objectName: "fitCurrentRetargetButton"
                text: "Fit Now"
                enabled: root.service.available && root.controller.activeMotion.path !== undefined
                onClicked: root.controller.fit_current_frame()
            }
            Button {
                objectName: "retargetClipButton"
                text: "Retarget Clip"
                enabled: root.service.available && root.controller.selectedClipId.length > 0
                onClicked: root.controller.retarget_selected_clip()
            }
        }

        Label {
            objectName: "retargetStalePreviewLabel"
            Layout.fillWidth: true
            visible: root.service.previewStale && !root.service.busy
            text: "Preview is showing frame " + root.service.previewFrame + "; it is stale for the current frame."
            color: "#e9ad72"
            elide: Text.ElideRight
        }

        Label {
            objectName: "retargetUnavailableLabel"
            Layout.fillWidth: true
            visible: !root.service.available
            text: root.service.error || "SOMA retargeting is unavailable."
            color: "#e9ad72"
            wrapMode: Text.WordWrap
        }
        Label {
            objectName: "retargetErrorLabel"
            Layout.fillWidth: true
            visible: root.service.error.length > 0 && root.service.available
            text: root.service.error
            color: "#ef8b82"
            wrapMode: Text.WordWrap
        }
        Label {
            objectName: "retargetCorrespondenceErrorLabel"
            Layout.fillWidth: true
            visible: root.viewportModel.correspondenceError.length > 0
            text: root.viewportModel.correspondenceError
            color: "#ef8b82"
            wrapMode: Text.WordWrap
        }

        TabBar {
            id: inspectorTabs
            objectName: "retargetInspectorTabs"
            Layout.fillWidth: true
            TabButton { text: "Scale & Offset" }
            TabButton { text: "IK Mapping & Parameters" }
        }

        StackLayout {
            objectName: "retargetInspectorPages"
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: inspectorTabs.currentIndex

            ScrollView {
                clip: true
                contentWidth: availableWidth
                ColumnLayout {
                    width: parent.width
                    spacing: 12
                    Label {
                        text: "Human scale ratio"
                        color: "#c1cad6"
                        font.weight: Font.DemiBold
                    }
                    TextField {
                        objectName: "retargetScaleRatioField"
                        Layout.fillWidth: true
                        implicitHeight: 32
                        enabled: root.service.available && root.scaler.human_scale_ratio !== undefined
                        text: root.scaler.human_scale_ratio === undefined ? "" : String(root.scaler.human_scale_ratio)
                        validator: DoubleValidator { bottom: 0.01; top: 100.0 }
                        onEditingFinished: if (acceptableInput)
                            root.setValue("scaler.human_scale_ratio", Number(text))
                    }
                    Label {
                        text: "Selected correspondence"
                        color: "#c1cad6"
                        font.weight: Font.DemiBold
                    }
                    ComboBox {
                        objectName: "retargetCorrespondenceCombo"
                        Layout.fillWidth: true
                        model: (root.viewportModel.correspondences || []).map(function(item) {
                            return item.humanJoint
                        })
                        currentIndex: Math.max(0, model.indexOf(root.selectedJoint))
                        enabled: model.length > 0
                        onActivated: root.viewportModel.select_correspondence(currentText)
                    }
                    Label {
                        visible: root.selectedJoint.length === 0
                        text: "Select a correspondence point in the viewport to edit its local transform."
                        color: "#929cab"
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                    }
                    GridLayout {
                        objectName: "retargetLocalTransformFields"
                        visible: root.selectedJoint.length > 0 && root.selectedOffset.length === 2
                        Layout.fillWidth: true
                        columns: 2
                        rowSpacing: 6
                        columnSpacing: 10
                        Repeater {
                            model: [
                                {label: "Translation X", group: 0, index: 0},
                                {label: "Translation Y", group: 0, index: 1},
                                {label: "Translation Z", group: 0, index: 2},
                                {label: "Rotation X", group: 1, index: 0},
                                {label: "Rotation Y", group: 1, index: 1},
                                {label: "Rotation Z", group: 1, index: 2},
                                {label: "Rotation W", group: 1, index: 3}
                            ]
                            delegate: RowLayout {
                                required property var modelData
                                Layout.fillWidth: true
                                Label {
                                    text: modelData.label
                                    color: "#929cab"
                                    Layout.preferredWidth: 90
                                }
                                TextField {
                                    objectName: "retargetOffset_" + modelData.group + "_" + modelData.index
                                    Layout.fillWidth: true
                                    implicitHeight: 30
                                    enabled: root.service.available && root.selectedOffset.length === 2
                                    text: root.selectedOffset.length === 2
                                          ? String(root.selectedOffset[modelData.group][modelData.index]) : ""
                                    validator: DoubleValidator { bottom: -1000000; top: 1000000 }
                                    onEditingFinished: if (acceptableInput)
                                        root.setOffsetComponent(modelData.group, modelData.index, Number(text))
                                }
                            }
                        }
                    }
                    Label {
                        text: "The root/world alignment is automatic; only this joint-local offset is editable."
                        color: "#929cab"
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                    }
                }
            }

            ScrollView {
                clip: true
                contentWidth: availableWidth
                ColumnLayout {
                    width: parent.width
                    spacing: 10
                    Label {
                        text: "IK mappings"
                        color: "#c1cad6"
                        font.weight: Font.DemiBold
                    }
                    Repeater {
                        model: Object.keys(root.matchTable)
                        delegate: ColumnLayout {
                            required property string modelData
                            Layout.fillWidth: true
                            spacing: 4
                            Label { text: modelData; color: "#73c7ae"; font.weight: Font.DemiBold }
                            RowLayout {
                                Layout.fillWidth: true
                                TextField {
                                    Layout.fillWidth: true
                                    implicitHeight: 30
                                    placeholderText: "Translation body"
                                    enabled: root.service.available
                                    text: root.matchTable[modelData].t_body || ""
                                    onEditingFinished: root.setValue("retargeter.ik_match_table." + modelData + ".t_body", text)
                                }
                                TextField {
                                    Layout.fillWidth: true
                                    implicitHeight: 30
                                    placeholderText: "Rotation body"
                                    enabled: root.service.available
                                    text: root.matchTable[modelData].r_body || ""
                                    onEditingFinished: root.setValue("retargeter.ik_match_table." + modelData + ".r_body", text)
                                }
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                Label { text: "T weight"; color: "#929cab" }
                                TextField {
                                    Layout.fillWidth: true
                                    implicitHeight: 30
                                    text: String(root.matchTable[modelData].t_weight || 0)
                                    validator: DoubleValidator { bottom: 0; top: 1000000 }
                                    enabled: root.service.available
                                    onEditingFinished: if (acceptableInput)
                                        root.setValue("retargeter.ik_match_table." + modelData + ".t_weight", Number(text))
                                }
                                Label { text: "R weight"; color: "#929cab" }
                                TextField {
                                    Layout.fillWidth: true
                                    implicitHeight: 30
                                    text: String(root.matchTable[modelData].r_weight || 0)
                                    validator: DoubleValidator { bottom: 0; top: 1000000 }
                                    enabled: root.service.available
                                    onEditingFinished: if (acceptableInput)
                                        root.setValue("retargeter.ik_match_table." + modelData + ".r_weight", Number(text))
                                }
                            }
                        }
                    }
                    Label {
                        text: "Supported solver parameters"
                        color: "#c1cad6"
                        font.weight: Font.DemiBold
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Label { text: "IK iterations"; color: "#929cab"; Layout.fillWidth: true }
                        SpinBox {
                            objectName: "retargetIterationsSpinBox"
                            from: 1
                            to: 500
                            value: root.solver.ik_iterations || 1
                            enabled: root.service.available && root.solver.ik_iterations !== undefined
                            onValueModified: root.setValue("retargeter.ik_iterations", value)
                        }
                    }
                    Repeater {
                        model: [
                            {key: "joint_limit_weight", label: "Joint-limit weight"},
                            {key: "smooth_joint_filter_weight", label: "Smoothing weight"}
                        ]
                        delegate: RowLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            Label { text: modelData.label; color: "#c1cad6"; Layout.fillWidth: true }
                            TextField {
                                Layout.preferredWidth: 100
                                implicitHeight: 30
                                enabled: root.service.available && root.solver[modelData.key] !== undefined
                                text: root.solver[modelData.key] === undefined ? "" : String(root.solver[modelData.key])
                                validator: DoubleValidator { bottom: 0; top: 1000000 }
                                onEditingFinished: if (acceptableInput)
                                    root.setValue("retargeter." + modelData.key, Number(text))
                            }
                        }
                    }
                }
            }
        }
    }

    FileDialog {
        id: configDialog
        objectName: "retargetConfigFileDialog"
        title: "Save Retarget Config"
        fileMode: FileDialog.SaveFile
        nameFilters: ["JSON config (*.json)"]
        currentFolder: root.controller.datasetRoot.length > 0
                       ? "file://" + root.controller.datasetRoot : ""
        onAccepted: root.controller.save_retarget_config(root.localFilePath(selectedFile))
    }

    FolderDialog {
        id: packageDialog
        objectName: "robotPackageFolderDialog"
        title: "Import Robot Subpackage"
        currentFolder: root.controller.datasetRoot.length > 0
                       ? "file://" + root.controller.datasetRoot : ""
        onAccepted: root.controller.import_robot_package(root.localFilePath(selectedFolder))
    }
}
