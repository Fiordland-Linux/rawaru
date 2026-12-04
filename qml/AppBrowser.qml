pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic as C

Item {
    id: page

    required property var app
    property var installed: ({})
    property var appStates: ({})
    property int bottomInset: 0
    property bool offline: false

    property string section: "recommended"
    property string query: ""
    property string shownQuery: ""
    property var results: []
    readonly property bool searching: query.trim().length >= 2
    readonly property bool loading: searching && shownQuery !== query.trim()
    readonly property var featured: app.backend.apps.filter(a => a.featured !== "")
    readonly property var sections: app.backend.appSections.filter(s => s.id !== "featured")
    readonly property var list: searching ? results
        : section === "recommended" ? app.backend.apps.filter(a => a.recommended)
        : app.backend.apps.filter(a => a.section === section && a.featured === "")
    readonly property int cols: width >= 820 ? 3 : 2

    function setQuery(t) { searchField.text = t }

    function sourceLabel(a) {
        if (a.source === "flatpak") return "Flathub"
        if (a.source === "aur") return "AUR"
        if (a.source === "script") return "Install script"
        return a.repo && a.repo !== "Fiordland pick" ? a.repo : "pacman"
    }

    Connections {
        target: page.app.backend
        function onAppResults(q, rows) {
            if (q.trim() !== page.query.trim()) return
            page.results = rows
            page.shownQuery = q.trim()
        }
    }

    Timer {
        id: debounce
        interval: 350
        onTriggered: if (page.searching) page.app.backend.searchApps(page.query.trim())
    }

    component Pill: Item {
        id: pill
        property string text
        property bool on: false
        signal clicked
        implicitWidth: label.implicitWidth + 32
        implicitHeight: 36
        Rectangle {
            anchors.fill: parent
            radius: height / 2
            color: pill.on ? Theme.alpha(Theme.secondaryContainer, 0.95) : pillMouse.containsMouse ? Theme.alpha(Theme.inkSurface, 0.06) : "transparent"
            border.width: pill.on ? 0 : 1
            border.color: Theme.outlineVariant
            Behavior on color {
                enabled: Motion.animate
                ColorAnimation { duration: Motion.durShort }
            }
        }
        Txt {
            id: label
            anchors.centerIn: parent
            text: pill.text
            role: Theme.labelL
            color: pill.on ? Theme.inkSecondaryContainer : Theme.inkSurfaceVariant
        }
        MouseArea {
            id: pillMouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: pill.clicked()
        }
    }

    component Tile: Card {
        id: tile
        required property var modelData
        readonly property string key: modelData.source + ":" + modelData.pkg
        readonly property bool have: page.installed[key] === true
        readonly property string tileState: page.appStates[key] || ""
        readonly property bool on: !have && page.app.picked(modelData)
        radius: Theme.lgInc
        interactive: !have && tileState !== "running" && tileState !== "queued"
        selected: on
        onClicked: page.app.togglePick(modelData)
        AppIcon {
            id: tileIcon
            anchors.left: parent.left
            anchors.leftMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            source: tile.modelData.icon || ""
            name: tile.modelData.name
        }
        Column {
            anchors.left: tileIcon.right
            anchors.leftMargin: 12
            anchors.right: tileSlot.left
            anchors.rightMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            spacing: 2
            Row {
                width: parent.width
                spacing: 8
                Txt {
                    id: tileName
                    width: Math.min(implicitWidth, parent.width - tileTag.width - 8)
                    text: tile.modelData.name
                    role: Theme.titleS
                    elide: Text.ElideRight
                }
                Rectangle {
                    id: tileTag
                    anchors.verticalCenter: tileName.verticalCenter
                    width: tagText.implicitWidth + 12
                    height: 18
                    radius: 9
                    color: tile.modelData.recommended ? Theme.alpha(Theme.primaryContainer, 0.9) : Theme.alpha(Theme.inkSurface, 0.07)
                    Txt {
                        id: tagText
                        anchors.centerIn: parent
                        text: page.sourceLabel(tile.modelData)
                        role: Theme.labelS
                        color: Theme.inkSurfaceVariant
                    }
                }
            }
            Txt {
                width: parent.width
                text: tile.modelData.desc || ""
                role: Theme.bodyS
                color: Theme.inkSurfaceVariant
                elide: Text.ElideRight
                maximumLineCount: 2
                wrapMode: Text.WordWrap
                lineHeight: 16
            }
        }
        Item {
            id: tileSlot
            anchors.right: parent.right
            anchors.rightMargin: 16
            anchors.verticalCenter: parent.verticalCenter
            width: tileStatus.visible ? tileStatus.implicitWidth : 20
            height: 20
            CheckMark {
                anchors.centerIn: parent
                visible: !tileStatus.visible
                checked: tile.on
            }
            Txt {
                id: tileStatus
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                visible: text !== ""
                text: tile.tileState === "running" ? "Installing…" : tile.tileState === "queued" ? "Waiting"
                    : tile.tileState === "failed" ? "Failed" : tile.have || tile.tileState === "done" ? "Installed" : ""
                role: Theme.labelM
                color: tile.tileState === "failed" ? Theme.error : tile.have || tile.tileState === "done" ? Theme.primary : Theme.inkSurfaceVariant
            }
        }
    }

    Item {
        id: topBar
        width: parent.width
        height: 56

        TextField {
            id: searchField
            anchors.left: parent.left
            anchors.right: countBox.left
            anchors.rightMargin: 16
            icon: "search"
            placeholder: page.offline ? "Search needs internet" : "Search pacman, the AUR and Flathub"
            onTextChanged: {
                page.query = text
                if (page.searching) debounce.restart()
            }
        }

        Card {
            id: countBox
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            width: countRow.implicitWidth + 32
            height: 48
            radius: 24
            interactive: page.app.picks.length > 0
            onClicked: page.app.picks = []
            Row {
                id: countRow
                anchors.centerIn: parent
                spacing: 8
                Txt {
                    anchors.verticalCenter: parent.verticalCenter
                    text: page.app.picks.length === 0 ? "Nothing picked" : page.app.picks.length === 1 ? "1 app" : page.app.picks.length + " apps"
                    role: Theme.labelL
                    color: page.app.picks.length ? Theme.inkSurface : Theme.inkSurfaceVariant
                }
                Icon {
                    anchors.verticalCenter: parent.verticalCenter
                    visible: page.app.picks.length > 0
                    name: "close"
                    size: 18
                }
            }
        }
    }

    Row {
        id: heroes
        anchors.top: topBar.bottom
        anchors.topMargin: 16
        width: parent.width
        spacing: 12
        height: page.searching ? 0 : 108
        visible: height > 0
        clip: true
        Repeater {
            model: page.featured
            Card {
                id: hero
                required property var modelData
                readonly property bool on: !have && page.app.picked(modelData)
                width: (heroes.width - heroes.spacing * (page.featured.length - 1)) / Math.max(1, page.featured.length)
                height: 108
                readonly property bool have: page.installed[modelData.source + ":" + modelData.pkg] === true
                interactive: !have
                selected: on
                onClicked: page.app.togglePick(modelData)
                AppIcon {
                    id: heroIcon
                    anchors.left: parent.left
                    anchors.leftMargin: 20
                    anchors.verticalCenter: parent.verticalCenter
                    size: 64
                    source: hero.modelData.icon
                    name: hero.modelData.name
                }
                Column {
                    anchors.left: heroIcon.right
                    anchors.leftMargin: 16
                    anchors.right: heroSlot.left
                    anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 2
                    Txt {
                        text: hero.modelData.featured.toUpperCase()
                        role: Theme.labelS
                        font.letterSpacing: 0.8
                        color: Theme.primary
                    }
                    Txt {
                        width: parent.width
                        elide: Text.ElideRight
                        text: hero.modelData.name + (hero.modelData.by && hero.modelData.by !== "Fiordland" ? "  ·  by " + hero.modelData.by : "")
                        role: Theme.titleM
                    }
                    Txt {
                        width: parent.width
                        text: hero.modelData.desc
                        role: Theme.bodyS
                        color: Theme.inkSurfaceVariant
                        wrapMode: Text.WordWrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                        lineHeight: 16
                    }
                }
                Item {
                    id: heroSlot
                    anchors.right: parent.right
                    anchors.rightMargin: 20
                    anchors.verticalCenter: parent.verticalCenter
                    width: heroHave.visible ? heroHave.implicitWidth : 20
                    height: 20
                    CheckMark {
                        anchors.centerIn: parent
                        visible: !heroHave.visible
                        checked: hero.on
                    }
                    Txt {
                        id: heroHave
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        visible: hero.have
                        text: "Installed"
                        role: Theme.labelM
                        color: Theme.primary
                    }
                }
            }
        }
    }

    ListView {
        id: pills
        anchors.top: heroes.bottom
        anchors.topMargin: page.searching ? 0 : 16
        width: parent.width
        height: page.searching ? 0 : 36
        visible: height > 0
        orientation: ListView.Horizontal
        spacing: 8
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        model: page.sections
        delegate: Pill {
            required property var modelData
            text: modelData.name
            on: page.section === modelData.id
            onClicked: page.section = modelData.id
        }
    }

    Txt {
        id: resultNote
        anchors.top: pills.bottom
        anchors.topMargin: page.searching ? 0 : 0
        height: page.searching ? 24 : 0
        visible: page.searching
        text: page.offline ? "Search needs internet. The picks below still work from this computer."
            : page.loading ? "Searching…" : page.results.length === 0 ? "Nothing found for “" + page.shownQuery + "”"
            : page.results.length + " results. AUR packages are checked by kea before they build."
        role: Theme.bodyM
        color: Theme.inkSurfaceVariant
    }

    Card {
        id: gridCard
        anchors.top: resultNote.bottom
        anchors.topMargin: 12
        anchors.bottom: parent.bottom
        anchors.bottomMargin: page.bottomInset
        width: parent.width

        GridView {
            id: grid
            anchors.fill: parent
            anchors.margins: 8
            clip: true
            cellWidth: Math.floor(width / page.cols)
            cellHeight: 84
            boundsBehavior: Flickable.StopAtBounds
            model: page.list
            opacity: page.loading ? 0.45 : 1
            C.ScrollBar.vertical: C.ScrollBar {
                policy: C.ScrollBar.AsNeeded
                contentItem: Rectangle { implicitWidth: 4; radius: 2; color: Theme.outline; opacity: 0.5 }
            }
            delegate: Item {
                id: cell
                required property var modelData
                width: grid.cellWidth
                height: grid.cellHeight
                Tile {
                    anchors.fill: parent
                    anchors.margins: 4
                    modelData: cell.modelData
                }
            }
        }

        LoadingIndicator {
            anchors.centerIn: parent
            visible: page.loading && page.results.length === 0
        }
    }
}
