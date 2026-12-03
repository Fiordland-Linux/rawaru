pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as C

StepPage {
    id: page

    index: 2
    overline: "Kernel"
    title: "Choose your kernel"
    subtitle: "The kernel is the heart of Linux. The default is a good choice, but you can switch any time and go back."

    readonly property var info: app.backend.kernelInfo
    readonly property var kernels: info.kernels || []
    property string target: ""
    property string targetName: ""
    property bool finished: false
    property bool failed: false
    property string failure: ""
    readonly property int cols: width >= 600 ? 2 : 1

    onActiveChanged: if (active) app.backend.refreshKernels()

    function ask(k) {
        target = k.id
        targetName = k.name
        finished = false
        failed = false
        logs.clear()
        confirm.open()
    }

    function closeConfirm() { confirm.close() }

    function sourceLabel(s) { return s === "cachyos" ? "CachyOS" : s === "arch" ? "Arch" : "Fiordland" }

    ListModel { id: logs }

    Connections {
        target: page.app.backend
        function onKernelLog(line) {
            logs.append({ line: line })
            if (logs.count > 400) logs.remove(0, 100)
            logView.positionViewAtEnd()
        }
        function onKernelDone(ok, msg) {
            page.finished = ok
            page.failed = !ok
            page.failure = msg
        }
    }

    Notice {
        visible: page.info.state === "loading"
        width: parent.width
        busy: true
        title: "Looking at your kernels"
    }

    Notice {
        visible: page.info.state === "missing" || page.info.state === "error"
        width: parent.width
        danger: page.info.state === "error"
        title: page.info.state === "missing" ? "Kernel choice is not available yet" : "Could not read your kernels"
        body: page.info.message
        actionText: "Try again"
        onAction: page.app.backend.refreshKernels()
    }

    Flickable {
        id: scroll
        visible: page.info.state === "ready"
        anchors.fill: parent
        contentWidth: width
        contentHeight: grid.height + 8
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        C.ScrollBar.vertical: C.ScrollBar {
            policy: C.ScrollBar.AsNeeded
            contentItem: Rectangle { implicitWidth: 4; radius: 2; color: Theme.outline; opacity: 0.5 }
        }

        Flow {
            id: grid
            width: scroll.width - 14
            spacing: 12
            Repeater {
                model: page.kernels
                Card {
                    id: card
                    required property var modelData
                    readonly property bool focusedKernel: page.app.kernelFocus === modelData.id
                    width: (grid.width - grid.spacing * (page.cols - 1)) / page.cols
                    height: 200
                    radius: Theme.lgInc
                    selected: focusedKernel
                    outlined: true

                    Column {
                        anchors.fill: parent
                        anchors.margins: 20
                        spacing: 6
                        Row {
                            spacing: 8
                            Txt {
                                anchors.verticalCenter: parent.verticalCenter
                                text: card.modelData.name
                                role: Theme.titleM
                            }
                            Rectangle {
                                visible: card.modelData.running
                                anchors.verticalCenter: parent.verticalCenter
                                width: runText.implicitWidth + 16
                                height: 22
                                radius: 11
                                color: Theme.primary
                                Txt { id: runText; anchors.centerIn: parent; text: "Running"; role: Theme.labelS; color: Theme.inkPrimary }
                            }
                            Rectangle {
                                visible: card.modelData.default
                                anchors.verticalCenter: parent.verticalCenter
                                width: defText.implicitWidth + 16
                                height: 22
                                radius: 11
                                color: Theme.tertiaryContainer
                                Txt { id: defText; anchors.centerIn: parent; text: "Default"; role: Theme.labelS; color: Theme.inkTertiaryContainer }
                            }
                        }
                        Txt {
                            text: page.sourceLabel(card.modelData.source) + (card.modelData.installed ? "  ·  Installed" : "  ·  Not installed yet")
                            role: Theme.labelM
                            color: Theme.inkSurfaceVariant
                        }
                        Txt {
                            width: parent.width
                            text: card.modelData.desc
                            role: Theme.bodyM
                            color: Theme.inkSurfaceVariant
                            wrapMode: Text.WordWrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                        }
                        Txt {
                            width: parent.width
                            visible: card.modelData.note !== "" || !card.modelData.nvidia_ok
                            text: card.modelData.note !== "" ? card.modelData.note : "Not for NVIDIA graphics cards yet."
                            role: Theme.bodyS
                            color: card.modelData.nvidia_ok ? Theme.inkSurfaceVariant : Theme.error
                            wrapMode: Text.WordWrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                        }
                    }

                    PillButton {
                        anchors.right: parent.right
                        anchors.rightMargin: 16
                        anchors.bottom: parent.bottom
                        anchors.bottomMargin: 14
                        visible: !card.modelData.default
                        variant: card.focusedKernel ? "filled" : "tonal"
                        enabled: !page.app.backend.kernelBusy
                        text: "Use this kernel"
                        onClicked: page.ask(card.modelData)
                    }
                }
            }
        }
    }

    Dialog {
        id: confirm
        title: page.finished ? "Kernel ready" : page.failed ? "That did not work" : page.app.backend.kernelBusy ? "Switching kernel" : "Use " + page.targetName + "?"
        body: page.finished ? "Restart your computer to start using " + page.targetName + "."
            : page.failed ? page.failure
            : page.app.backend.kernelBusy ? "You may be asked for your password. This can take a few minutes."
            : "Fiordland installs it if needed and makes it the default. Your current kernel stays installed, so you can always switch back."
        closePolicy: page.app.backend.kernelBusy ? C.Popup.NoAutoClose : C.Popup.CloseOnEscape

        Rectangle {
            visible: page.app.backend.kernelBusy || logs.count > 0
            width: parent.width
            height: 180
            radius: Theme.md
            color: Theme.surfaceContainerLowest
            clip: true
            ListView {
                id: logView
                anchors.fill: parent
                anchors.margins: 10
                clip: true
                model: logs
                delegate: Txt {
                    required property string line
                    width: logView.width
                    text: line
                    font.family: Theme.mono
                    role: Theme.bodyS
                    color: Theme.inkSurfaceVariant
                    elide: Text.ElideRight
                }
            }
        }

        actions: [
            PillButton {
                visible: !page.app.backend.kernelBusy && !page.finished
                variant: "text"
                text: page.failed ? "Close" : "Cancel"
                onClicked: confirm.close()
            },
            PillButton {
                visible: !page.app.backend.kernelBusy && !page.finished && !page.failed
                text: "Use this kernel"
                onClicked: page.app.backend.useKernel(page.target)
            },
            PillButton {
                visible: page.failed && !page.app.backend.kernelBusy
                text: "Try again"
                onClicked: { page.failed = false; logs.clear(); page.app.backend.useKernel(page.target) }
            },
            PillButton {
                visible: page.finished
                variant: "text"
                text: "Later"
                onClicked: confirm.close()
            },
            PillButton {
                visible: page.finished
                text: "Restart now"
                onClicked: page.app.backend.restart()
            }
        ]
    }
}
