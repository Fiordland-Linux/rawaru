import QtQuick

Item {
    id: welcome

    required property var app
    readonly property bool active: app.step === 0
    readonly property bool roomy: width >= 1100 && height >= 760

    opacity: active ? 1 : 0
    visible: opacity > 0.01
    enabled: active

    Behavior on opacity {
        enabled: Motion.animate
        NumberAnimation { duration: Motion.durLong; easing.type: Easing.BezierSpline; easing.bezierCurve: Motion.standard }
    }

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: Theme.alpha(Theme.surface, 0.10) }
            GradientStop { position: 0.45; color: Theme.alpha(Theme.surface, 0.18) }
            GradientStop { position: 1.0; color: Theme.alpha(Theme.surface, 0.92) }
        }
    }

    Row {
        x: 40
        y: 32
        spacing: 12
        Logo {
            size: 36
            anchors.verticalCenter: parent.verticalCenter
        }
        Txt {
            anchors.verticalCenter: parent.verticalCenter
            text: "Fiordland"
            color: "#FFFFFF"
            role: Theme.titleL
            emphasized: true
        }
    }

    PillButton {
        anchors.right: parent.right
        anchors.rightMargin: 32
        y: 30
        variant: "glass"
        trailingIcon: "expand_more"
        text: welcome.app.localeName(welcome.app.sysLocale)
        onClicked: welcome.app.openLanguage()
    }

    Column {
        id: hero
        x: welcome.roomy ? 72 : 48
        anchors.bottom: parent.bottom
        anchors.bottomMargin: welcome.roomy ? 72 : 48
        width: Math.min(620, parent.width - 96)
        spacing: 0
        transform: Translate {
            y: welcome.active ? 0 : 24
            Behavior on y {
                enabled: Motion.animate
                SpringAnimation { spring: Motion.slowSpring; damping: Motion.slowDamping; epsilon: 0.25 }
            }
        }

        Txt {
            text: "Welcome to Fiordland"
            color: "#FFFFFF"
            role: welcome.roomy ? ({ size: 56, line: 64, weight: 500 }) : Theme.displayS
            emphasized: true
        }
        Item { width: 1; height: 14 }
        Txt {
            width: Math.min(parent.width, 500)
            text: "Install it on this computer, or keep trying it live. Nothing on your disks changes until you say so."
            role: Theme.bodyL
            color: "#FFFFFF"
            wrapMode: Text.WordWrap
            lineHeightMode: Text.ProportionalHeight
            lineHeight: 1.3
        }
        Item { width: 1; height: 32 }
        Row {
            spacing: 12
            PillButton {
                size: 56
                text: "Install Fiordland"
                onClicked: welcome.app.begin()
            }
            PillButton {
                size: 56
                variant: "glass"
                text: "Try Fiordland"
                onClicked: welcome.app.backend.quit()
            }
        }
    }

    Txt {
        anchors.right: parent.right
        anchors.rightMargin: 40
        anchors.bottom: parent.bottom
        anchors.bottomMargin: welcome.roomy ? 72 : 48
        horizontalAlignment: Text.AlignRight
        role: Theme.bodyM
        color: "#FFFFFF"
        text: (welcome.app.backend.uefi ? "UEFI" : "BIOS") + "  |  " + welcome.app.backend.graphics
              + (welcome.app.backend.dryRun ? "\nPreview mode, nothing will be changed" : "")
    }
}
