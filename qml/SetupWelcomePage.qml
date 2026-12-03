pragma ComponentBehavior: Bound
import QtQuick

StepPage {
    id: page

    index: 0
    overline: "Fiordland Setup"
    title: "Hi, welcome to Fiordland"
    subtitle: "This is your first stop. Grab your apps, pick a kernel, get ready for gaming and find your way around. Everything here is optional, so jump to whatever you like."

    readonly property var items: [
        { step: 1, title: "Apps", desc: "Browsers, chat, music and games from pacman, Flathub and the AUR." },
        { step: 2, title: "Kernel", desc: "Switch between Fiordland, Arch and CachyOS kernels with one click." },
        { step: 3, title: "Gaming and Fortnite", desc: "Check your system for Easy Anti-Cheat and install Steam, Heroic or Lutris." },
        { step: 4, title: "Desktop", desc: "Swap desktops and window managers without reinstalling." }
    ]

    Column {
        anchors.fill: parent
        spacing: 20

        Card {
            width: parent.width
            height: page.items.length * 72 + 16

            Column {
                anchors.fill: parent
                anchors.margins: 8
                Repeater {
                    model: page.items
                    ListItem {
                        id: row
                        required property var modelData
                        width: parent.width
                        height: 72
                        headline: modelData.title
                        supporting: modelData.desc
                        supportingLines: 1
                        onClicked: page.app.go(modelData.step)
                        PillButton {
                            variant: "text"
                            text: "Open"
                            onClicked: page.app.go(row.modelData.step)
                        }
                    }
                }
            }
        }

        Txt {
            text: "Need help or want to say hi?"
            role: Theme.titleM
        }

        Flow {
            width: parent.width
            spacing: 12
            PillButton {
                variant: "outlined"
                text: "Read the docs"
                onClicked: page.app.backend.openUrl(page.app.backend.docsUrl)
            }
            PillButton {
                variant: "outlined"
                text: "Join the Discord"
                onClicked: page.app.backend.openUrl(page.app.backend.discordUrl)
            }
            PillButton {
                variant: "outlined"
                text: "fiordlandlinux.org"
                onClicked: page.app.backend.openUrl("https://fiordlandlinux.org")
            }
        }
    }
}
