pragma ComponentBehavior: Bound
import QtQuick

StepPage {
    id: page

    index: 1
    overline: "Apps"
    title: "Get your apps"
    subtitle: "Tick what you want and install it in one go. Fiordland takes each app from the cleanest source."

    property string lastLine: ""
    property string result: ""
    property bool resultBad: false
    readonly property bool installing: app.backend.installing
    readonly property bool offline: app.backend.netChecked && !app.backend.online
    readonly property int count: app.picks.length

    onActiveChanged: if (active) {
        app.backend.warmAppSearch()
        app.backend.refreshInstalled()
    }

    function setQuery(t) { browser.setQuery(t) }

    Connections {
        target: page.app.backend
        function onInstallLog(line) { page.lastLine = line }
        function onAppsFinished(ok, bad) {
            page.lastLine = ""
            page.resultBad = bad > 0
            page.result = bad === 0 ? (ok === 1 ? "1 app installed" : ok + " apps installed")
                : ok + " installed, " + bad + " failed. Failed apps stay ticked so you can try again."
        }
    }

    AppBrowser {
        id: browser
        anchors.fill: parent
        app: page.app
        installed: page.app.backend.installed
        appStates: page.app.backend.appStates
        offline: page.offline
        bottomInset: 76
    }

    Card {
        id: bar
        anchors.bottom: parent.bottom
        width: parent.width
        height: 64
        radius: 32
        color: Theme.glassHigh

        LoadingIndicator {
            id: spin
            visible: page.installing
            x: 12
            anchors.verticalCenter: parent.verticalCenter
            width: 40
            height: 40
        }

        Column {
            anchors.left: parent.left
            anchors.leftMargin: spin.visible ? 60 : 28
            anchors.right: go.left
            anchors.rightMargin: 16
            anchors.verticalCenter: parent.verticalCenter
            spacing: 0
            Txt {
                width: parent.width
                text: page.installing ? "Installing, you may be asked for your password"
                    : page.count > 0 ? (page.count === 1 ? "1 app ready to install" : page.count + " apps ready to install")
                    : page.result !== "" ? page.result : "Nothing picked yet"
                role: Theme.titleS
                color: !page.installing && page.count === 0 && page.resultBad ? Theme.error : Theme.inkSurface
                elide: Text.ElideRight
            }
            Txt {
                width: parent.width
                visible: text !== ""
                text: page.installing ? page.lastLine
                    : page.offline && page.count > 0 ? "Installing needs internet"
                    : page.count > 0 && page.result !== "" ? page.result : ""
                role: Theme.bodyS
                color: Theme.inkSurfaceVariant
                elide: Text.ElideRight
            }
        }

        PillButton {
            id: go
            anchors.right: parent.right
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            size: 44
            enabled: page.count > 0 && !page.installing && !page.offline
            text: page.installing ? "Installing…" : "Install"
            onClicked: {
                page.result = ""
                page.app.backend.installApps(page.app.picks.map(p => ({ source: p.source, pkg: p.pkg, name: p.name })))
            }
        }
    }
}
