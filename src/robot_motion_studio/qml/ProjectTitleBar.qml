import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import QtQuick.Window

Item {
    id: root
    objectName: "projectTitleBar"
    property var controller
    property var hostWindow
    property string pendingAction: ""
    property string pendingTarget: ""
    property string relinkProjectPath: ""
    property bool saveBeforePendingAction: false
    signal closeConfirmed()

    function localFilePath(urlValue) {
        var value = String(urlValue)
        var match = /^file:\/\/(?:localhost)?(\/.*)$/i.exec(value)
        return match ? decodeURIComponent(match[1]) : value
    }

    function requestProjectAction(action, target) {
        pendingAction = action
        pendingTarget = target
        if (controller.projectDirty) {
            unsavedDialog.open()
        } else {
            performPendingAction()
        }
    }

    function performPendingAction() {
        unsavedDialog.close()
        if (pendingAction === "new")
            controller.new_project(pendingTarget)
        else if (pendingAction === "open")
            controller.open_project(pendingTarget)
        else if (pendingAction === "close")
            closeConfirmed()
        pendingAction = ""
        pendingTarget = ""
    }

    function requestClose() {
        requestProjectAction("close", "")
    }

    function savePendingAction() {
        if (!controller.projectPath) {
            saveBeforePendingAction = true
            unsavedDialog.close()
            saveProjectDialog.open()
            return
        }
        if (controller.save_project())
            performPendingAction()
    }

    function toggleMaximized() {
        if (hostWindow.visibility === Window.Maximized)
            hostWindow.showNormal()
        else
            hostWindow.showMaximized()
    }

    Rectangle {
        anchors.fill: parent
        color: "#171b22"
        border.color: "#292f39"
    }

    MouseArea {
        anchors.fill: parent
        z: 0
        acceptedButtons: Qt.LeftButton
        onPressed: function(mouse) {
            if (root.hostWindow.visibility !== Window.Maximized)
                root.hostWindow.startSystemMove()
        }
        onDoubleClicked: root.toggleMaximized()
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 20
        anchors.rightMargin: 8
        spacing: 8
        z: 1

        Label {
            objectName: "studioTitle"
            text: "<font color='#73c7ae'><b>R</b></font>obot "
                  + "<font color='#73c7ae'><b>M</b></font>otion "
                  + "<font color='#73c7ae'><b>S</b></font>tudio"
            textFormat: Text.RichText
            color: "#e8edf4"
            font.pixelSize: 17
            font.weight: Font.Medium
        }

        Rectangle { Layout.preferredWidth: 1; Layout.preferredHeight: 22; color: "#343b46" }

        ToolButton {
            objectName: "newProjectButton"
            text: "New"
            onClicked: newDatasetDialog.open()
        }
        ToolButton {
            objectName: "openProjectButton"
            text: "Open"
            onClicked: openProjectDialog.open()
        }
        ToolButton {
            objectName: "saveProjectButton"
            text: "Save"
            enabled: root.controller.projectName !== "No Project"
            onClicked: {
                if (!root.controller.projectPath)
                    saveProjectDialog.open()
                else
                    root.controller.save_project()
            }
        }
        ToolButton {
            objectName: "saveAsProjectButton"
            text: "Save As"
            enabled: root.controller.projectName !== "No Project"
            onClicked: saveProjectDialog.open()
        }

        Label {
            objectName: "projectNameLabel"
            Layout.leftMargin: 8
            Layout.fillWidth: true
            text: root.controller.projectName + (root.controller.projectDirty ? "  •" : "")
            color: root.controller.projectDirty ? "#f3b56f" : "#929cab"
            font.pixelSize: 11
            elide: Text.ElideMiddle
        }

        ToolButton {
            objectName: "minimizeWindowButton"
            contentItem: Item {
                objectName: "minimizeIcon"
                implicitWidth: 12
                implicitHeight: 14
                Rectangle {
                    objectName: "minimizeStroke"
                    anchors.centerIn: parent
                    width: 12
                    height: 2
                    radius: 1
                    color: "#e8edf4"
                }
            }
            ToolTip.text: "Minimize"
            ToolTip.visible: hovered
            onClicked: root.hostWindow.showMinimized()
        }
        ToolButton {
            objectName: "maximizeWindowButton"
            contentItem: Item {
                implicitWidth: 12
                implicitHeight: 14

                Item {
                    objectName: "maximizeIcon"
                    anchors.fill: parent
                    visible: root.hostWindow.visibility !== Window.Maximized
                    Rectangle {
                        objectName: "maximizeOutline"
                        x: 1
                        y: 2
                        width: 12
                        height: 12
                        color: "transparent"
                        border.color: "#e8edf4"
                        border.width: 1.5
                    }
                }
                Item {
                    objectName: "restoreIcon"
                    anchors.fill: parent
                    visible: root.hostWindow.visibility === Window.Maximized
                    Rectangle {
                        objectName: "restoreBack"
                        x: 1
                        y: 1
                        width: 11
                        height: 10
                        color: "transparent"
                        border.color: "#e8edf4"
                        border.width: 1.5
                    }
                    Rectangle {
                        objectName: "restoreFront"
                        x: 0
                        y: 4
                        width: 11
                        height: 10
                        color: "#171b22"
                        border.color: "#e8edf4"
                        border.width: 1.5
                    }
                }
            }
            ToolTip.text: root.hostWindow.visibility === Window.Maximized ? "Restore" : "Maximize"
            ToolTip.visible: hovered
            onClicked: root.toggleMaximized()
        }
        ToolButton {
            id: closeButtonControl
            objectName: "closeWindowButton"
            contentItem: Item {
                objectName: "closeIcon"
                implicitWidth: 12
                implicitHeight: 14

                Rectangle {
                    objectName: "closeIconSlashA"
                    anchors.centerIn: parent
                    width: 2
                    height: 18
                    radius: 1
                    color: "#e8edf4"
                    rotation: 45
                }
                Rectangle {
                    objectName: "closeIconSlashB"
                    anchors.centerIn: parent
                    width: 2
                    height: 18
                    radius: 1
                    color: "#e8edf4"
                    rotation: -45
                }
            }
            ToolTip.text: "Close"
            ToolTip.visible: hovered
            onClicked: root.requestClose()
        }
    }

    FolderDialog {
        id: newDatasetDialog
        title: "Choose Dataset for New Project"
        onAccepted: root.requestProjectAction("new", root.localFilePath(selectedFolder))
    }

    FolderDialog {
        id: relinkDatasetDialog
        title: "Locate Project Dataset"
        onAccepted: root.controller.open_project(
            root.relinkProjectPath, root.localFilePath(selectedFolder)
        )
    }

    FileDialog {
        id: openProjectDialog
        title: "Open RMS Project"
        fileMode: FileDialog.OpenFile
        nameFilters: ["RMS Project (*.rmsproj)"]
        onAccepted: root.requestProjectAction("open", root.localFilePath(selectedFile))
    }

    FileDialog {
        id: saveProjectDialog
        title: "Save RMS Project"
        fileMode: FileDialog.SaveFile
        nameFilters: ["RMS Project (*.rmsproj)"]
        defaultSuffix: "rmsproj"
        onAccepted: {
            if (root.controller.save_project_as(root.localFilePath(selectedFile))
                    && root.saveBeforePendingAction) {
                root.saveBeforePendingAction = false
                root.performPendingAction()
            }
        }
        onRejected: root.saveBeforePendingAction = false
    }

    FileDialog {
        id: exportClipDialog
        objectName: "exportClipDialog"
        title: "Export Selected Clip"
        fileMode: FileDialog.SaveFile
        nameFilters: ["BVH Motion (*.bvh)"]
        defaultSuffix: "bvh"
        onAccepted: root.controller.export_clip(root.localFilePath(selectedFile))
    }

    Dialog {
        id: unsavedDialog
        objectName: "unsavedProjectDialog"
        anchors.centerIn: Overlay.overlay
        width: 420
        modal: true
        title: "Unsaved Project"
        standardButtons: Dialog.NoButton

        contentItem: ColumnLayout {
            spacing: 14
            Label {
                Layout.fillWidth: true
                text: "Save changes to " + root.controller.projectName + " before continuing?"
                color: "#e8edf4"
                wrapMode: Text.WordWrap
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                Button {
                    text: "Cancel"
                    onClicked: {
                        unsavedDialog.close()
                        root.pendingAction = ""
                        root.pendingTarget = ""
                    }
                }
                Button {
                    text: "Discard"
                    onClicked: root.performPendingAction()
                }
                Button {
                    text: "Save"
                    highlighted: true
                    onClicked: root.savePendingAction()
                }
            }
        }
        background: Rectangle {
            radius: 8
            color: "#202630"
            border.color: "#39424e"
        }
    }

    Connections {
        target: root.controller
        function onProjectRelinkRequired(path) {
            root.relinkProjectPath = path
            relinkDatasetDialog.open()
        }
    }

    function openExportDialog() {
        var defaults = root.controller.export_dialog_defaults()
        exportClipDialog.currentFolder = defaults.folder
        exportClipDialog.selectedFile = defaults.file
        exportClipDialog.open()
    }
}
