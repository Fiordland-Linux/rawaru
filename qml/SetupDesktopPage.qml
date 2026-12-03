pragma ComponentBehavior: Bound
import QtQuick

StepPage {
    id: page

    index: 4
    overline: "Desktop"
    title: "Make it yours"
    subtitle: "Fiordland has eleven desktops and thirteen window managers, and you are not locked into the one you picked."

    property string wekaError: ""

    Column {
        anchors.fill: parent
        spacing: 16

        Card {
            width: parent.width
            height: weka.height + 48
            Column {
                id: weka
                x: 24
                y: 24
                width: parent.width - 48
                spacing: 12
                Txt {
                    text: "Switch desktops with Weka"
                    role: Theme.titleL
                }
                Txt {
                    width: parent.width
                    text: "Weka installs the desktop or window manager you choose, sets up its login session and removes what the old one left behind. Your files and apps stay put. When it finishes, log out and pick the new session on the login screen."
                    role: Theme.bodyM
                    color: Theme.inkSurfaceVariant
                    wrapMode: Text.WordWrap
                    lineHeightMode: Text.ProportionalHeight
                    lineHeight: 1.2
                }
                Row {
                    spacing: 12
                    PillButton {
                        size: 48
                        text: "Open Weka"
                        enabled: page.app.backend.hasWeka
                        onClicked: page.wekaError = page.app.backend.openWeka()
                    }
                }
                Txt {
                    width: parent.width
                    visible: text !== ""
                    text: !page.app.backend.hasWeka ? "Weka is not installed. Install the weka package with tawaki, then come back." : page.wekaError
                    role: Theme.bodyM
                    color: Theme.error
                    wrapMode: Text.WordWrap
                }
            }
        }

        Card {
            width: parent.width
            height: look.height + 48
            Column {
                id: look
                x: 24
                y: 24
                width: parent.width - 48
                spacing: 12
                Txt {
                    text: "Looks and theming"
                    role: Theme.titleL
                }
                Txt {
                    width: parent.width
                    text: "Fiordland brings the same fonts, icons and wallpaper to every desktop, so it feels like home after a switch. Colours, wallpaper and icons are yours to change from the settings app of your desktop."
                    role: Theme.bodyM
                    color: Theme.inkSurfaceVariant
                    wrapMode: Text.WordWrap
                    lineHeightMode: Text.ProportionalHeight
                    lineHeight: 1.2
                }
            }
        }
    }
}
