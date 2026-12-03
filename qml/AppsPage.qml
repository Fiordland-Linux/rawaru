import QtQuick

StepPage {
    id: page

    index: 5
    overline: "Step 5 of 6 · Optional"
    title: "Add some apps"
    subtitle: "Pick anything you want ready on first boot, or skip this and use tawaki later."

    property alias section: browser.section

    onActiveChanged: if (active) app.backend.warmAppSearch()

    function setQuery(t) { browser.setQuery(t) }

    AppBrowser {
        id: browser
        anchors.fill: parent
        app: page.app
    }
}
