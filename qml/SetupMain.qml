pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as C

C.ApplicationWindow {
    id: win

    required property var backend

    width: Math.min(1100, Screen.desktopAvailableWidth)
    height: Math.min(760, Screen.desktopAvailableHeight)
    minimumWidth: 820
    minimumHeight: 560
    visible: true
    title: "Fiordland Setup"
    color: Theme.surface
    font.family: Theme.font

    readonly property bool softwareGfx: shell.GraphicsInfo.api === GraphicsInfo.Software

    Binding { target: Theme; property: "lowEnd"; value: win.softwareGfx }
    Binding { target: Motion; property: "reduced"; value: win.softwareGfx }
    Binding { target: Theme; property: "dark"; value: win.backend.dark }

    property int step: 0
    property var picks: []
    property string kernelFocus: ""
    readonly property var appsPage: appsLoader.item
    readonly property var kernelPage: kernelLoader.item
    property var seen: [true, false, false, false, false]
    onStepChanged: if (!seen[step]) { const s = seen.slice(); s[step] = true; seen = s }

    readonly property var steps: [
        { label: "Welcome" },
        { label: "Apps" },
        { label: "Kernel" },
        { label: "Gaming" },
        { label: "Desktop" }
    ]

    function go(n) { if (n >= 0 && n < steps.length) step = n }
    function picked(a) { return picks.some(p => p.source === a.source && p.pkg === a.pkg) }
    function togglePick(a) {
        if (picked(a)) picks = picks.filter(p => !(p.source === a.source && p.pkg === a.pkg))
        else picks = picks.concat([{ source: a.source, pkg: a.pkg, name: a.name, icon: a.icon || "" }])
    }
    function showKernel(id) {
        kernelFocus = id
        step = 2
    }

    Connections {
        target: win.backend
        function onAppsFinished() {
            const states = win.backend.appStates
            win.picks = win.picks.filter(p => states[p.source + ":" + p.pkg] === "failed")
        }
    }

    Shortcut { sequence: "Ctrl+Q"; onActivated: win.backend.quit() }
    Shortcut { sequence: "Ctrl+Tab"; onActivated: win.go((win.step + 1) % win.steps.length) }

    Item {
        id: shell
        anchors.fill: parent
        anchors.margins: win.width >= 1000 ? 20 : 12

        readonly property int railWidth: win.width >= 1000 ? 232 : 200

        Elevation {
            anchors.fill: rail
            radius: Theme.xl
            level: 1
        }
        Rectangle {
            id: rail
            width: shell.railWidth
            height: parent.height
            radius: Theme.xl
            color: Theme.glass
            Rectangle {
                x: Theme.xl
                width: parent.width - Theme.xl * 2
                height: 1
                color: Theme.iceStroke
            }

            Row {
                x: 24
                y: 26
                spacing: 10
                Logo {
                    size: 30
                    anchors.verticalCenter: parent.verticalCenter
                }
                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    Txt {
                        text: "Fiordland"
                        role: Theme.titleL
                        emphasized: true
                        font.letterSpacing: -0.4
                    }
                    Txt {
                        text: "Setup " + win.backend.version
                        role: Theme.labelM
                        color: Theme.inkSurfaceVariant
                    }
                }
            }

            Item {
                id: navList
                x: 12
                y: 92
                width: parent.width - 24
                height: win.steps.length * 56

                Rectangle {
                    width: parent.width
                    height: 56
                    radius: 28
                    color: Theme.secondaryContainer
                    y: win.step * 56
                    Behavior on y {
                        enabled: Motion.animate
                        SpringAnimation { spring: Motion.defaultSpring; damping: Motion.defaultDamping; epsilon: 0.5 }
                    }
                }

                Repeater {
                    model: win.steps
                    Item {
                        id: nav
                        required property var modelData
                        required property int index
                        readonly property bool current: win.step === index
                        y: index * 56
                        width: navList.width
                        height: 56
                        activeFocusOnTab: true
                        Keys.onSpacePressed: win.go(index)
                        Keys.onReturnPressed: win.go(index)

                        Rectangle {
                            anchors.fill: parent
                            radius: 28
                            color: Theme.inkSurface
                            opacity: navMouse.containsMouse && !nav.current ? Motion.stateHover : 0
                        }
                        Rectangle {
                            anchors.fill: parent
                            anchors.margins: -2
                            radius: 30
                            color: "transparent"
                            border.width: 2
                            border.color: Theme.primary
                            visible: nav.activeFocus
                        }
                        Item {
                            x: 16
                            width: 28
                            height: parent.height
                            Rectangle {
                                anchors.centerIn: parent
                                width: 26
                                height: 26
                                radius: 13
                                color: nav.current ? Theme.primary : "transparent"
                                border.width: nav.current ? 0 : 1.5
                                border.color: Theme.outline
                                Txt {
                                    anchors.centerIn: parent
                                    text: nav.index + 1
                                    role: Theme.labelM
                                    color: nav.current ? Theme.inkPrimary : Theme.inkSurfaceVariant
                                }
                            }
                        }
                        Txt {
                            x: 58
                            anchors.verticalCenter: parent.verticalCenter
                            text: nav.modelData.label
                            role: Theme.labelL
                            emphasized: nav.current
                            color: nav.current ? Theme.inkSecondaryContainer : Theme.inkSurfaceVariant
                        }
                        MouseArea {
                            id: navMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: win.go(nav.index)
                        }
                    }
                }
            }

            Column {
                x: 20
                width: parent.width - 40
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 20
                spacing: 14

                Flow {
                    width: parent.width
                    spacing: 6
                    Chip { visible: win.backend.dryRun; text: "Preview"; icon: "visibility"; tonal: true }
                    Chip { visible: win.backend.netChecked && !win.backend.online; text: "Offline"; icon: "wifi_off"; tonal: true }
                }

                Rectangle {
                    width: parent.width
                    height: 1
                    color: Theme.outlineVariant
                    opacity: 0.5
                }

                Item {
                    id: loginRow
                    width: parent.width
                    height: 40
                    activeFocusOnTab: true
                    Keys.onSpacePressed: win.backend.setShowAtLogin(!win.backend.showAtLogin)
                    Txt {
                        anchors.left: parent.left
                        anchors.right: loginSwitch.left
                        anchors.rightMargin: 8
                        anchors.verticalCenter: parent.verticalCenter
                        text: "Show this at login"
                        role: Theme.labelL
                        color: Theme.inkSurfaceVariant
                        wrapMode: Text.WordWrap
                    }
                    Switch {
                        id: loginSwitch
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        checked: win.backend.showAtLogin
                        onToggled: (v) => win.backend.setShowAtLogin(v)
                    }
                }
            }
        }

        Elevation {
            anchors.fill: pane
            radius: Theme.xl
            level: 1
        }
        Rectangle {
            id: pane
            anchors.left: rail.right
            anchors.leftMargin: win.width >= 1000 ? 16 : 12
            anchors.right: parent.right
            height: parent.height
            radius: Theme.xl
            color: Theme.glass
            clip: true
            Rectangle {
                x: Theme.xl
                width: parent.width - Theme.xl * 2
                height: 1
                color: Theme.iceStroke
            }

            Item {
                anchors.fill: parent
                anchors.leftMargin: win.width >= 1000 ? 40 : 28
                anchors.rightMargin: win.width >= 1000 ? 40 : 28
                anchors.topMargin: win.height >= 700 ? 36 : 26
                anchors.bottomMargin: 28

                Loader { anchors.fill: parent; active: win.seen[0]; sourceComponent: SetupWelcomePage { app: win } }
                Loader { id: appsLoader; anchors.fill: parent; active: win.seen[1]; sourceComponent: SetupAppsPage { app: win } }
                Loader { id: kernelLoader; anchors.fill: parent; active: win.seen[2]; sourceComponent: SetupKernelPage { app: win } }
                Loader { anchors.fill: parent; active: win.seen[3]; sourceComponent: SetupGamingPage { app: win } }
                Loader { anchors.fill: parent; active: win.seen[4]; sourceComponent: SetupDesktopPage { app: win } }
            }
        }
    }
}
