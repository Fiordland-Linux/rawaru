pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as C

StepPage {
    id: page

    index: 3
    overline: "Gaming"
    title: "Gaming and Fortnite"
    subtitle: "Fortnite needs a few things on Linux. This checks your system and tells you how to fix anything that is missing."

    readonly property var eac: app.backend.eac
    readonly property var checks: eac.checks || []
    readonly property bool hasEacKernel: (app.backend.kernelInfo.kernels || []).some(k => k.id === "cachyos-eac")
    readonly property var basics: ["steam", "heroic", "lutris"].map(k => app.backend.apps.find(a => a.key === k)).filter(a => a)

    onActiveChanged: if (active) {
        app.backend.checkEac()
        app.backend.refreshKernels()
        app.backend.refreshInstalled()
    }

    Flickable {
        anchors.fill: parent
        contentWidth: width
        contentHeight: col.height + 8
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        C.ScrollBar.vertical: C.ScrollBar {
            policy: C.ScrollBar.AsNeeded
            contentItem: Rectangle { implicitWidth: 4; radius: 2; color: Theme.outline; opacity: 0.5 }
        }

        Column {
            id: col
            width: parent.width - 14
            spacing: 16

            Notice {
                visible: page.eac.state === "loading"
                width: parent.width
                busy: true
                title: "Checking your system"
            }

            Notice {
                visible: page.eac.state === "missing" || page.eac.state === "error"
                width: parent.width
                danger: page.eac.state === "error"
                title: page.eac.state === "missing" ? "The Fortnite check is not available yet" : "Could not run the Fortnite check"
                body: page.eac.message
                actionText: "Check again"
                onAction: page.app.backend.checkEac()
            }

            Card {
                visible: page.eac.state === "ready"
                width: parent.width
                height: inner.height + 48
                Column {
                    id: inner
                    x: 24
                    y: 24
                    width: parent.width - 48
                    spacing: 16
                    Column {
                        id: head
                        width: parent.width
                        spacing: 2
                        Txt {
                            text: page.eac.ready ? "You are ready for Fortnite" : "A few things need attention"
                            role: Theme.titleL
                            color: page.eac.ready ? Theme.primary : Theme.inkSurface
                        }
                        Txt {
                            width: parent.width
                            text: page.eac.ready ? "Everything Easy Anti-Cheat needs is in place."
                                : "Work through the items marked below, then check again."
                            role: Theme.bodyM
                            color: Theme.inkSurfaceVariant
                        }
                    }
                    Column {
                        id: checkList
                        width: parent.width
                        spacing: 12
                        Repeater {
                            model: page.checks
                            Item {
                                id: row
                                required property var modelData
                                width: checkList.width
                                height: Math.max(28, checkText.implicitHeight)
                                Rectangle {
                                    id: dot
                                    width: 24
                                    height: 24
                                    radius: 12
                                    y: 0
                                    color: row.modelData.ok ? Theme.primary : Theme.errorContainer
                                    Icon {
                                        anchors.centerIn: parent
                                        name: row.modelData.ok ? "check" : "close"
                                        size: 16
                                        weight: 700
                                        color: row.modelData.ok ? Theme.inkPrimary : Theme.inkErrorContainer
                                    }
                                }
                                Column {
                                    id: checkText
                                    anchors.left: dot.right
                                    anchors.leftMargin: 14
                                    anchors.right: parent.right
                                    spacing: 2
                                    Txt {
                                        width: parent.width
                                        text: row.modelData.label
                                        role: Theme.titleS
                                        wrapMode: Text.WordWrap
                                    }
                                    Txt {
                                        width: parent.width
                                        visible: text !== ""
                                        text: row.modelData.detail
                                        role: Theme.bodyS
                                        color: Theme.inkSurfaceVariant
                                        wrapMode: Text.WordWrap
                                    }
                                    Txt {
                                        width: parent.width
                                        visible: !row.modelData.ok && text !== ""
                                        text: row.modelData.fix
                                        role: Theme.bodyM
                                        color: Theme.inkSurface
                                        wrapMode: Text.WordWrap
                                    }
                                }
                            }
                        }
                    }
                    Flow {
                        id: actions
                        width: parent.width
                        spacing: 10
                        PillButton {
                            text: "Re-check"
                            onClicked: page.app.backend.checkEac()
                        }
                        PillButton {
                            visible: page.eac.guide !== ""
                            variant: "outlined"
                            text: "Open the Fortnite guide"
                            onClicked: page.app.backend.openUrl(page.eac.guide)
                        }
                        PillButton {
                            visible: !page.eac.ready
                            variant: "outlined"
                            text: page.hasEacKernel ? "Use the Fortnite kernel" : "Choose a kernel"
                            onClicked: page.app.showKernel(page.hasEacKernel ? "cachyos-eac" : "")
                        }
                    }
                }
            }

            Txt {
                text: "Gaming basics"
                role: Theme.titleL
                topPadding: 8
            }

            Card {
                width: parent.width
                height: page.basics.length * 72 + 16
                Column {
                    anchors.fill: parent
                    anchors.margins: 8
                    Repeater {
                        model: page.basics
                        Item {
                            id: appRow
                            required property var modelData
                            readonly property string key: modelData.source + ":" + modelData.pkg
                            readonly property bool have: page.app.backend.installed[key] === true
                            readonly property string appState: page.app.backend.appStates[key] || ""
                            width: parent.width
                            height: 72
                            AppIcon {
                                id: icon
                                x: 16
                                anchors.verticalCenter: parent.verticalCenter
                                size: 44
                                source: appRow.modelData.icon
                                name: appRow.modelData.name
                            }
                            Column {
                                anchors.left: icon.right
                                anchors.leftMargin: 16
                                anchors.right: act.left
                                anchors.rightMargin: 12
                                anchors.verticalCenter: parent.verticalCenter
                                Txt { width: parent.width; text: appRow.modelData.name; role: Theme.bodyL; elide: Text.ElideRight }
                                Txt { width: parent.width; text: appRow.modelData.desc; role: Theme.bodyM; color: Theme.inkSurfaceVariant; elide: Text.ElideRight }
                            }
                            PillButton {
                                id: act
                                anchors.right: parent.right
                                anchors.rightMargin: 16
                                anchors.verticalCenter: parent.verticalCenter
                                variant: appRow.have || appRow.appState === "running" ? "outlined" : "filled"
                                enabled: !appRow.have && !page.app.backend.installing && !(page.app.backend.netChecked && !page.app.backend.online)
                                text: appRow.have ? "Installed" : appRow.appState === "running" ? "Installing…" : appRow.appState === "failed" ? "Try again" : "Install"
                                onClicked: page.app.backend.installApps([{ source: appRow.modelData.source, pkg: appRow.modelData.pkg, name: appRow.modelData.name }])
                            }
                        }
                    }
                }
            }
        }
    }
}
