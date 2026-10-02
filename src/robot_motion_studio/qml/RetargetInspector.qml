import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: root
    objectName: "retargetInspector"
    required property var controller
    color: "#171b22"
    border.color: "#292f39"

    readonly property var service: controller.retargetService
    readonly property var config: service.config || ({})
    readonly property var solver: config.retargeter || ({})
    readonly property var scaler: config.scaler || ({})
    readonly property var matchTable: solver.ik_match_table || ({})

    function setValue(path, value) {
        controller.set_retarget_config_value(path, value)
    }

    ScrollView {
        anchors.fill: parent
        anchors.margins: 18
        clip: true
        contentWidth: availableWidth

        ColumnLayout {
            width: parent.width
            spacing: 12

            Label {
                text: "SOMA Retargeting"
                color: "#e8edf4"
                font.pixelSize: 17
                font.weight: Font.DemiBold
            }

            Label {
                objectName: "retargetUnavailableLabel"
                Layout.fillWidth: true
                visible: !service.available
                text: service.error
                color: "#e9ad72"
                wrapMode: Text.WordWrap
            }

            RowLayout {
                Layout.fillWidth: true
                Label { text: "Robot"; color: "#c1cad6" }
                ComboBox {
                    objectName: "retargetTargetCombo"
                    Layout.fillWidth: true
                    model: service.targetNames
                    currentIndex: Math.max(0, service.targetNames.indexOf(service.target))
                    enabled: service.available && !service.busy && !service.catalogLoading
                    onActivated: controller.set_retarget_target(currentText)
                }
                ToolButton {
                    objectName: "reloadRetargetTargetsButton"
                    text: "↻"
                    enabled: service.available && !service.catalogLoading
                    onClicked: service.refresh_targets()
                }
            }

            Label {
                visible: service.catalogLoading
                text: "Loading SOMA robot targets…"
                color: "#929cab"
            }

            RowLayout {
                Layout.fillWidth: true
                Label { text: "Viewport"; color: "#c1cad6" }
                ComboBox {
                    objectName: "retargetViewModeCombo"
                    Layout.fillWidth: true
                    model: ["source", "scaled", "robot", "overlay", "side_by_side"]
                    currentIndex: Math.max(0, model.indexOf(controller.viewport.viewMode))
                    onActivated: controller.viewport.set_view_mode(currentText)
                }
            }

            CheckBox {
                objectName: "retargetLiveFitCheckBox"
                text: "Live Fit"
                checked: service.liveFit
                enabled: service.available
                onToggled: service.set_live_fit(checked)
            }

            Label {
                text: "Scaler and solver"
                color: "#929cab"
                font.pixelSize: 11
                font.weight: Font.DemiBold
            }

            RowLayout {
                Layout.fillWidth: true
                Label { text: "Human scale"; color: "#c1cad6"; Layout.fillWidth: true }
                TextField {
                    objectName: "retargetScaleRatioField"
                    implicitHeight: 34
                    Layout.preferredWidth: 100
                    enabled: service.available && !service.busy && scaler.human_scale_ratio !== undefined
                    text: scaler.human_scale_ratio === undefined ? "" : String(scaler.human_scale_ratio)
                    validator: DoubleValidator { bottom: 0.01; top: 100.0 }
                    onEditingFinished: if (acceptableInput) root.setValue("scaler.human_scale_ratio", Number(text))
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Label { text: "IK iterations"; color: "#c1cad6"; Layout.fillWidth: true }
                SpinBox {
                    objectName: "retargetIterationsSpinBox"
                    implicitHeight: 34
                    from: 1
                    to: 500
                    value: solver.ik_iterations || 1
                    enabled: service.available && !service.busy && solver.ik_iterations !== undefined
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
                        implicitHeight: 34
                        Layout.preferredWidth: 100
                        enabled: service.available && !service.busy && solver[modelData.key] !== undefined
                        text: solver[modelData.key] === undefined ? "" : String(solver[modelData.key])
                        validator: DoubleValidator { bottom: 0; top: 1000000 }
                        onEditingFinished: if (acceptableInput)
                            root.setValue("retargeter." + modelData.key, Number(text))
                    }
                }
            }

            Label {
                text: "Body matches and weights"
                color: "#929cab"
                font.pixelSize: 11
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
                            implicitHeight: 34
                            placeholderText: "Translation body"
                            enabled: service.available && !service.busy
                            text: root.matchTable[modelData].t_body || ""
                            onEditingFinished: root.setValue("retargeter.ik_match_table." + modelData + ".t_body", text)
                        }
                        TextField {
                            Layout.fillWidth: true
                            implicitHeight: 34
                            placeholderText: "Rotation body"
                            enabled: service.available && !service.busy
                            text: root.matchTable[modelData].r_body || ""
                            onEditingFinished: root.setValue("retargeter.ik_match_table." + modelData + ".r_body", text)
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Label { text: "T weight"; color: "#929cab" }
                        TextField {
                            Layout.fillWidth: true
                            implicitHeight: 34
                            text: String(root.matchTable[modelData].t_weight || 0)
                            validator: DoubleValidator { bottom: 0; top: 1000000 }
                            enabled: service.available && !service.busy
                            onEditingFinished: if (acceptableInput)
                                root.setValue("retargeter.ik_match_table." + modelData + ".t_weight", Number(text))
                        }
                        Label { text: "R weight"; color: "#929cab" }
                        TextField {
                            Layout.fillWidth: true
                            implicitHeight: 34
                            text: String(root.matchTable[modelData].r_weight || 0)
                            validator: DoubleValidator { bottom: 0; top: 1000000 }
                            enabled: service.available && !service.busy
                            onEditingFinished: if (acceptableInput)
                                root.setValue("retargeter.ik_match_table." + modelData + ".r_weight", Number(text))
                        }
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Button {
                    objectName: "fitCurrentRetargetButton"
                    text: "Fit Current Frame"
                    enabled: service.available && !service.busy && controller.activeMotion.path !== undefined
                    highlighted: true
                    onClicked: controller.fit_current_frame()
                }
                Button {
                    objectName: "retargetClipButton"
                    text: "Retarget Clip"
                    enabled: service.available && !service.busy && controller.selectedClipId.length > 0
                    onClicked: controller.retarget_selected_clip()
                }
            }

            Label {
                objectName: "retargetStatusLabel"
                Layout.fillWidth: true
                text: service.busy ? "Retargeting…" : service.status
                color: service.status === "failed" ? "#ef8b82" : "#929cab"
                wrapMode: Text.WordWrap
            }
            Label {
                objectName: "retargetErrorLabel"
                Layout.fillWidth: true
                visible: service.error.length > 0 && service.available
                text: service.error
                color: "#ef8b82"
                wrapMode: Text.WordWrap
            }
        }
    }
}
